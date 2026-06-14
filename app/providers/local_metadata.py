from __future__ import annotations

import asyncio
import json
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from app.models import MetadataCandidate, ParsedMedia


_NFO_NAMES = ("tvshow.nfo", "season.nfo", "movie.nfo")
_JSON_NAMES = ("metadata.json", "info.json", "movie.json", "tvshow.json")
_TITLE_KEYS = {
    "title": "display",
    "name": "display",
    "showtitle": "display",
    "originaltitle": "native",
    "original_title": "native",
    "sorttitle": "sort",
    "english": "english",
    "romaji": "romaji",
    "native": "native",
    "korean": "korean",
}


class LocalMetadataProvider:
    """Read common Kodi/Jellyfin NFO and JSON sidecar metadata."""

    def __init__(self, metadata_paths: Iterable[str | Path] | None = None) -> None:
        self.metadata_paths = tuple(Path(path) for path in (metadata_paths or (".",)))

    async def resolve(self, media: ParsedMedia) -> list[MetadataCandidate]:
        return await asyncio.to_thread(self._resolve_sync, media)

    def _resolve_sync(self, media: ParsedMedia) -> list[MetadataCandidate]:
        candidates: list[MetadataCandidate] = []
        for path in self._candidate_files(media):
            try:
                if path.suffix.casefold() == ".nfo":
                    candidates.extend(self._parse_nfo(path))
                elif path.suffix.casefold() == ".json":
                    candidates.extend(self._parse_json(path))
            except (OSError, UnicodeError, ET.ParseError, json.JSONDecodeError, TypeError):
                continue
        return _deduplicate(candidates)

    def _candidate_files(self, media: ParsedMedia) -> list[Path]:
        media_path = Path(media.path)
        roots: list[Path] = [media_path.parent]
        for configured in self.metadata_paths:
            roots.append(
                configured if configured.is_absolute() else media_path.parent / configured
            )

        paths: list[Path] = [
            media_path.with_suffix(".nfo"),
            media_path.with_suffix(".json"),
        ]
        for root in roots:
            paths.extend(root / name for name in (*_NFO_NAMES, *_JSON_NAMES))

        unique: list[Path] = []
        seen: set[Path] = set()
        for path in paths:
            try:
                key = path.resolve()
            except OSError:
                key = path
            if key not in seen and path.is_file():
                seen.add(key)
                unique.append(path)
        return unique

    @staticmethod
    def _parse_nfo(path: Path) -> list[MetadataCandidate]:
        root = ET.parse(path).getroot()
        year = _integer(root.findtext("year"))
        season = _text(root.findtext("season"))
        external_id = None
        for node in root.findall(".//uniqueid"):
            if _text(node.text):
                external_id = _text(node.text)
                break

        candidates: list[MetadataCandidate] = []
        for tag, title_type in (
            ("title", "display"),
            ("showtitle", "display"),
            ("originaltitle", "native"),
            ("sorttitle", "sort"),
        ):
            title = _text(root.findtext(tag))
            if title:
                candidates.append(
                    MetadataCandidate(
                        title=title,
                        title_type=title_type,
                        source="local_metadata",
                        score=95.0,
                        year=year,
                        season=season,
                        external_id=external_id,
                    )
                )
        return candidates

    @staticmethod
    def _parse_json(path: Path) -> list[MetadataCandidate]:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        year = _find_integer(payload, ("year", "productionYear", "production_year"))
        season = _find_value(payload, ("season", "seasonNumber", "parentIndexNumber"))
        external_id = _find_external_id(payload)
        candidates: list[MetadataCandidate] = []
        for key, value in _walk_items(payload):
            title_type = _TITLE_KEYS.get(key.casefold())
            if title_type and isinstance(value, str) and value.strip():
                candidates.append(
                    MetadataCandidate(
                        title=value.strip(),
                        title_type=title_type,
                        source="local_metadata",
                        score=95.0,
                        year=year,
                        season=str(season) if season is not None else None,
                        external_id=external_id,
                    )
                )
        return candidates


def _walk_items(value: Any) -> Iterable[tuple[str, Any]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            yield str(key), child
            yield from _walk_items(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_items(child)


def _find_value(value: Any, keys: tuple[str, ...]) -> Any:
    wanted = {key.casefold() for key in keys}
    for key, child in _walk_items(value):
        if key.casefold() in wanted and child not in (None, ""):
            return child
    return None


def _find_integer(value: Any, keys: tuple[str, ...]) -> int | None:
    return _integer(_find_value(value, keys))


def _find_external_id(value: Any) -> str | None:
    provider_ids = _find_value(value, ("providerIds", "provider_ids"))
    if isinstance(provider_ids, Mapping):
        for provider in ("AniList", "anilist", "Tvdb", "TMDB", "Imdb"):
            if provider_ids.get(provider):
                return str(provider_ids[provider])
    direct = _find_value(value, ("anilist_id", "anilistId", "tmdb_id", "tvdb_id"))
    return str(direct) if direct is not None else None


def _integer(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text or None


def _deduplicate(candidates: list[MetadataCandidate]) -> list[MetadataCandidate]:
    seen: set[str] = set()
    result: list[MetadataCandidate] = []
    for candidate in candidates:
        key = candidate.title.casefold().strip()
        if key not in seen:
            seen.add(key)
            result.append(candidate)
    return result
