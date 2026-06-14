from __future__ import annotations

import inspect
import unicodedata
from collections.abc import Iterable, Mapping
from typing import Any

from app.alias_store import AliasStore
from app.models import MetadataCandidate, ParsedMedia
from app.providers import (
    AniListProvider,
    LocalMetadataProvider,
    MediaServerProvider,
    MetadataProvider,
)


class MetadataResolver:
    """Combine metadata providers into an ordered, deduplicated title list."""

    def __init__(
        self,
        alias_store: AliasStore | Mapping[str, Any] | None = None,
        providers: Iterable[MetadataProvider] | None = None,
        *,
        aliases: Mapping[str, Any] | None = None,
        config: Any | None = None,
        include_filename_fallback: bool = True,
    ) -> None:
        metadata_config = config
        if (
            metadata_config is None
            and alias_store is not None
            and not isinstance(alias_store, (AliasStore, Mapping))
            and hasattr(alias_store, "aliases")
        ):
            metadata_config = alias_store
            alias_store = None
        if metadata_config is not None and aliases is None:
            aliases = getattr(metadata_config, "aliases", None)
        if alias_store is None:
            alias_store = AliasStore(aliases)
        elif not isinstance(alias_store, AliasStore):
            alias_store = AliasStore(alias_store)
        self.alias_store = alias_store
        if providers is None:
            providers = self._providers_from_config(metadata_config)
        self.providers = list(providers)
        self.include_filename_fallback = include_filename_fallback

    @staticmethod
    def _providers_from_config(config: Any | None) -> list[MetadataProvider]:
        if config is None:
            return [LocalMetadataProvider(), AniListProvider()]

        names = tuple(getattr(config, "providers", ("media_server", "anilist")))
        metadata_paths = getattr(config, "media_server_metadata_paths", (".",))
        result: list[MetadataProvider] = []
        for name in names:
            if name == "local_metadata":
                result.append(LocalMetadataProvider(metadata_paths))
            elif name == "media_server":
                result.append(MediaServerProvider(metadata_paths=metadata_paths))
            elif name == "anilist":
                result.append(
                    AniListProvider(enabled=bool(getattr(config, "anilist_enabled", True)))
                )
        return result

    @classmethod
    def from_config(cls, config: Any) -> "MetadataResolver":
        return cls(config=config)

    async def resolve(self, media: ParsedMedia) -> list[MetadataCandidate]:
        candidates = self.alias_store.candidates(media.release_title)
        for provider in self.providers:
            try:
                result = provider.resolve(media)
                provided = await result if inspect.isawaitable(result) else result
            except Exception:
                # A metadata provider is advisory; one outage must not break matching.
                continue
            if provided:
                candidates.extend(provided)

        if self.include_filename_fallback and media.release_title.strip():
            candidates.append(
                MetadataCandidate(
                    title=media.release_title.strip(),
                    title_type="release",
                    source="filename",
                    score=50.0,
                    season=media.season,
                )
            )
        return _deduplicate(candidates)

    async def resolve_titles(self, media: ParsedMedia) -> list[MetadataCandidate]:
        return await self.resolve(media)

    def alias_anime_no(self, release_title: str) -> int | None:
        return self.alias_store.get_anime_no(release_title)


def _deduplicate(candidates: Iterable[MetadataCandidate]) -> list[MetadataCandidate]:
    result: list[MetadataCandidate] = []
    positions: dict[str, int] = {}
    for candidate in candidates:
        if not candidate.title.strip():
            continue
        key = _title_key(candidate.title)
        existing_position = positions.get(key)
        if existing_position is None:
            positions[key] = len(result)
            result.append(candidate)
            continue
        existing = result[existing_position]
        if (candidate.score or 0) > (existing.score or 0):
            result[existing_position] = candidate
    return result


def _title_key(title: str) -> str:
    normalized = unicodedata.normalize("NFKC", title).casefold()
    return "".join(character for character in normalized if character.isalnum())
