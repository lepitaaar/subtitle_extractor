from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from pathlib import Path
import re
from typing import Any

from app.alias_store import AliasStore
from app.anissia_client import AnissiaClient
from app.config import AppConfig
from app.db import Database
from app.downloader import SubtitleDownloader
from app.extractors import get_extractor
from app.matcher import normalize_episode, score_title
from app.media_parser import parse_media_file
from app.metadata_resolver import MetadataResolver
from app.models import (
    AnimeCandidate,
    DownloadResult,
    MatchResult,
    MetadataCandidate,
    SubtitleCandidate,
)
from app.subtitle_selector import select_subtitle


class MatchError(RuntimeError):
    """Raised when a media file cannot be matched to an available caption."""


class SubtitleService:
    def __init__(
        self,
        config: AppConfig,
        *,
        anissia: AnissiaClient | None = None,
        resolver: MetadataResolver | None = None,
        database: Database | None = None,
        downloader: SubtitleDownloader | None = None,
        extractor_client: object | None = None,
        extractor_factory: Callable[..., Any] = get_extractor,
    ) -> None:
        self.config = config
        self.alias_store = AliasStore(config.metadata.aliases)
        self.anissia = anissia or AnissiaClient(
            base_url=config.anissia.base_url,
            timeout=config.anissia.request_timeout_seconds,
        )
        self.resolver = resolver or MetadataResolver(
            alias_store=self.alias_store,
            config=config.metadata,
        )
        self.database = database or Database(config.database.path)
        self.database.initialize()
        self.downloader = downloader or SubtitleDownloader(
            allowed_extensions=config.subtitle.allowed_extensions,
            max_download_bytes=config.download.max_download_bytes,
        )
        self.extractor_client = extractor_client
        self.extractor_factory = extractor_factory

    async def aclose(self) -> None:
        await self.anissia.aclose()

    async def __aenter__(self) -> "SubtitleService":
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def match(self, media_path: str | Path) -> MatchResult:
        media = parse_media_file(media_path)
        if media.episode is None:
            raise MatchError("파일명에서 회차를 찾지 못했습니다")

        metadata = await self.resolver.resolve(media)
        if not metadata:
            raise MatchError("검색에 사용할 제목 후보가 없습니다")

        alias_anime_no = self.alias_store.get_anime_no(media.release_title)
        candidates: list[AnimeCandidate] = []
        if alias_anime_no is not None:
            detail = await self._get_detail(alias_anime_no)
            candidates.append(
                self._candidate_from_item(detail, "local_alias", 100.0)
            )
            selected = candidates[0]
        else:
            candidates.extend(await self._search_candidates(metadata))
            if not candidates:
                candidates.extend(await self._schedule_candidates(metadata))
            if not candidates:
                raise MatchError("Anissia에서 일치하는 애니를 찾지 못했습니다")
            selected = None
            detail = {}
            best_rejected_score = 0.0
            for search_candidate in candidates:
                try:
                    candidate_detail = await self._get_detail(
                        search_candidate.anime_no
                    )
                    detail_candidate = self._candidate_from_item(
                        candidate_detail,
                        search_candidate.source,
                        search_candidate.score,
                        fallback_anime_no=search_candidate.anime_no,
                    )
                except Exception:
                    continue
                verification_score = self._best_metadata_score(
                    metadata, detail_candidate
                )
                best_rejected_score = max(best_rejected_score, verification_score)
                if verification_score >= self.config.matching.title_threshold:
                    selected = replace(detail_candidate, score=verification_score)
                    detail = candidate_detail
                    break
            if selected is None:
                raise MatchError(
                    "Anissia 검색 후보의 상세 제목이 기준 점수에 미달했습니다 "
                    f"({best_rejected_score:.1f})"
                )

        captions = await self.anissia.get_captions(selected.anime_no)
        exact_captions = [
            caption
            for caption in captions
            if normalize_episode(caption.get("episode", ""))
            == normalize_episode(media.episode)
        ]
        caption = select_subtitle(
            exact_captions,
            media.episode,
            preferred_makers=self.config.subtitle.preferred_makers,
            blocked_makers=self.config.subtitle.blocked_makers,
        )
        if caption is None:
            raise MatchError(f"{media.episode}화의 사용 가능한 자막 링크가 없습니다")

        return MatchResult(
            media=media,
            metadata_candidates=tuple(metadata),
            search_candidates=tuple(candidates),
            anime=selected,
            detail=detail,
            caption=dict(caption),
        )

    async def download(self, media_path: str | Path) -> DownloadResult:
        match = await self.match(media_path)
        website = str(match.caption.get("website") or "").strip()
        extractor = self.extractor_factory(
            website,
            client=self.extractor_client,
            allowed_extensions=self.config.subtitle.allowed_extensions,
        )
        extracted = await extractor.extract(website)
        if not extracted:
            raise MatchError("자막 게시물에서 다운로드 가능한 파일을 찾지 못했습니다")
        extracted = sorted(
            extracted,
            key=lambda candidate: _subtitle_candidate_rank(
                candidate, match.media.episode
            ),
        )

        errors: list[str] = []
        destination: Path | None = None
        for candidate in extracted:
            for attempt in range(self.config.download.retries):
                try:
                    destination = await self.downloader.download(
                        candidate,
                        match.media.path,
                        language_suffix=self.config.media.subtitle_suffix,
                    )
                    break
                except Exception as exc:
                    errors.append(f"{candidate.url}: {exc}")
                    if attempt + 1 < self.config.download.retries:
                        await asyncio.sleep(self.config.download.rate_limit_seconds)
            if destination is not None:
                break

        if destination is None:
            summary = errors[-1] if errors else "알 수 없는 다운로드 오류"
            raise MatchError(f"자막 파일 다운로드 실패: {summary}")

        self.database.record_success(
            match.media.path,
            destination,
            match.anime.anime_no,
            str(match.caption.get("name") or "") or None,
        )
        return DownloadResult(
            match=match,
            extracted_candidates=tuple(extracted),
            subtitle_path=destination,
        )

    async def scan(self, directory: str | Path) -> list[DownloadResult]:
        root = Path(directory).expanduser()
        if not root.is_dir():
            raise FileNotFoundError(f"스캔 폴더가 없습니다: {root}")
        results: list[DownloadResult] = []
        for path in sorted(root.rglob("*")):
            if (
                not path.is_file()
                or path.suffix.lower() not in self.config.media.video_extensions
                or self.database.was_successful(path)
            ):
                continue
            try:
                results.append(await self.download(path))
            except Exception as exc:
                self.record_failure(path, str(exc))
        return results

    async def search(self, query: str) -> list[AnimeCandidate]:
        metadata = [
            MetadataCandidate(
                title=query,
                title_type="query",
                source="cli",
                score=100.0,
            )
        ]
        return await self._search_candidates(metadata)

    async def refresh_schedule_cache(self) -> int:
        schedules = await self.anissia.get_all_schedules()
        saved = 0
        seen: set[int] = set()
        for item in schedules:
            try:
                candidate = self._candidate_from_item(item, "schedule", None)
            except MatchError:
                continue
            if candidate.anime_no in seen:
                continue
            seen.add(candidate.anime_no)
            self.database.upsert_anime_cache(
                candidate.anime_no,
                candidate.subject,
                candidate.original_subject,
                item,
            )
            saved += 1
        return saved

    def record_failure(self, path: str | Path, reason: str) -> int:
        try:
            media = parse_media_file(path)
            return self.database.record_failure(
                path,
                reason,
                media.release_title,
                media.episode,
            )
        except Exception:
            return self.database.record_failure(path, reason)

    async def _search_candidates(
        self, metadata: Iterable[MetadataCandidate]
    ) -> list[AnimeCandidate]:
        found: dict[int, AnimeCandidate] = {}
        for title in metadata:
            try:
                autocorrect = await self.anissia.autocorrect(title.title)
            except Exception:
                autocorrect = []
            for anime_no, subject in autocorrect:
                score = score_title(title.title, subject)
                if score >= self.config.matching.autocorrect_threshold:
                    self._keep_candidate(
                        found,
                        AnimeCandidate(
                            anime_no=anime_no,
                            subject=subject,
                            original_subject=None,
                            source="autocorrect",
                            score=score,
                        ),
                    )

            try:
                list_items = await self.anissia.search_all_pages(title.title)
            except Exception:
                list_items = []
            for item in list_items:
                try:
                    candidate = self._candidate_from_item(item, "list", None)
                except MatchError:
                    continue
                score = max(
                    score_title(title.title, candidate.subject),
                    score_title(title.title, candidate.original_subject or ""),
                )
                if score >= self.config.matching.list_threshold:
                    self._keep_candidate(found, replace(candidate, score=score))
        return sorted(
            found.values(),
            key=lambda item: (
                -(item.score or 0),
                0 if item.source == "autocorrect" else 1,
                item.anime_no,
            ),
        )

    async def _schedule_candidates(
        self, metadata: Iterable[MetadataCandidate]
    ) -> list[AnimeCandidate]:
        try:
            items = await self.anissia.get_all_schedules()
        except Exception:
            return []
        found: dict[int, AnimeCandidate] = {}
        for item in items:
            try:
                candidate = self._candidate_from_item(item, "schedule", None)
            except MatchError:
                continue
            score = self._best_metadata_score(metadata, candidate)
            if score >= self.config.matching.title_threshold:
                self._keep_candidate(found, replace(candidate, score=score))
        return sorted(
            found.values(),
            key=lambda item: (-(item.score or 0), item.anime_no),
        )

    async def _get_detail(self, anime_no: int) -> dict[str, Any]:
        cached = self.database.get_anime_cache(
            anime_no,
            ttl_seconds=self.config.anissia.schedule_cache_ttl_seconds,
        )
        if cached and isinstance(cached.get("payload"), dict):
            return cached["payload"]
        detail = await self.anissia.get_detail(anime_no)
        candidate = self._candidate_from_item(
            detail, "detail", None, fallback_anime_no=anime_no
        )
        self.database.upsert_anime_cache(
            anime_no,
            candidate.subject,
            candidate.original_subject,
            detail,
        )
        return detail

    @staticmethod
    def _keep_candidate(
        found: dict[int, AnimeCandidate], candidate: AnimeCandidate
    ) -> None:
        existing = found.get(candidate.anime_no)
        if existing is None or (candidate.score or 0) > (existing.score or 0):
            found[candidate.anime_no] = candidate

    @staticmethod
    def _best_metadata_score(
        metadata: Iterable[MetadataCandidate],
        candidate: AnimeCandidate,
    ) -> float:
        scores = [
            max(
                score_title(item.title, candidate.subject),
                score_title(item.title, candidate.original_subject or ""),
            )
            for item in metadata
        ]
        return max(scores, default=0.0)

    @staticmethod
    def _candidate_from_item(
        item: Mapping[str, Any],
        source: str,
        score: float | None,
        *,
        fallback_anime_no: int | None = None,
    ) -> AnimeCandidate:
        raw_number = (
            item.get("animeNo")
            or item.get("anime_no")
            or item.get("id")
            or fallback_anime_no
        )
        try:
            anime_no = int(raw_number)
        except (TypeError, ValueError) as exc:
            raise MatchError("Anissia 후보에 animeNo가 없습니다") from exc
        subject = str(item.get("subject") or item.get("title") or "").strip()
        if not subject:
            raise MatchError("Anissia 후보에 제목이 없습니다")
        original = str(
            item.get("originalSubject") or item.get("original_subject") or ""
        ).strip()
        return AnimeCandidate(
            anime_no=anime_no,
            subject=subject,
            original_subject=original or None,
            source=source,
            score=score,
        )


def _subtitle_candidate_rank(
    candidate: SubtitleCandidate, episode: str | None
) -> tuple[int, int]:
    """Prefer links whose visible filename/text mentions the requested episode."""

    hint = (candidate.filename or "").casefold()
    if episode is None:
        return (1, 1)
    normalized_episode = normalize_episode(episode)
    number_pattern = normalized_episode.replace(".", r"[._]")
    exact = bool(
        re.search(
            rf"(?<!\d)0*{number_pattern}(?:\s*(?:화|회|ep(?:isode)?))?(?!\d)",
            hint,
            re.IGNORECASE,
        )
    )
    font_hint = any(word in hint for word in ("font", "폰트", "글꼴"))
    return (0 if exact else 1, 1 if font_hint else 0)
