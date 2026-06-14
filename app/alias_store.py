from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from app.models import MetadataCandidate, ParsedMedia


def normalize_alias(value: str) -> str:
    """Normalize release titles for punctuation-insensitive exact matching."""

    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


@dataclass(frozen=True)
class AliasEntry:
    release_title: str
    anime_no: int | None
    titles: tuple[str, ...]


class AliasStore:
    """In-memory view of aliases from the metadata configuration."""

    def __init__(self, aliases: Mapping[str, Any] | Any | None = None) -> None:
        if aliases is not None and not isinstance(aliases, Mapping):
            aliases = getattr(aliases, "aliases", {})
        if aliases and "metadata" in aliases:
            metadata = aliases.get("metadata")
            aliases = metadata.get("aliases", {}) if isinstance(metadata, Mapping) else {}
        elif aliases and "aliases" in aliases and isinstance(aliases.get("aliases"), Mapping):
            aliases = aliases["aliases"]

        self._entries: dict[str, AliasEntry] = {}
        for release_title, raw_entry in (aliases or {}).items():
            entry = self._parse_entry(str(release_title), raw_entry)
            self._entries[normalize_alias(entry.release_title)] = entry

    @staticmethod
    def _parse_entry(release_title: str, raw_entry: Any) -> AliasEntry:
        if isinstance(raw_entry, str):
            return AliasEntry(release_title, None, (raw_entry,))
        if isinstance(raw_entry, Sequence) and not isinstance(raw_entry, (str, bytes)):
            return AliasEntry(
                release_title,
                None,
                tuple(str(title) for title in raw_entry if str(title).strip()),
            )
        if not isinstance(raw_entry, Mapping):
            return AliasEntry(release_title, None, ())

        raw_number = raw_entry.get("animeNo", raw_entry.get("anime_no"))
        try:
            anime_no = int(raw_number) if raw_number is not None else None
        except (TypeError, ValueError):
            anime_no = None

        raw_titles = raw_entry.get("titles") or ()
        if isinstance(raw_titles, str):
            raw_titles = (raw_titles,)
        titles = tuple(
            str(title).strip()
            for title in raw_titles
            if str(title).strip()
        )
        return AliasEntry(release_title, anime_no, titles)

    def lookup(self, release_title: str) -> AliasEntry | None:
        return self._entries.get(normalize_alias(release_title))

    find = lookup

    def get_anime_no(self, release_title: str) -> int | None:
        entry = self.lookup(release_title)
        return entry.anime_no if entry else None

    def get_titles(self, release_title: str) -> list[str]:
        entry = self.lookup(release_title)
        return list(entry.titles) if entry else []

    def candidates(self, release_title: str) -> list[MetadataCandidate]:
        entry = self.lookup(release_title)
        if entry is None:
            return []
        external_id = str(entry.anime_no) if entry.anime_no is not None else None
        return [
            MetadataCandidate(
                title=title,
                title_type="alias",
                source="local_alias",
                score=100.0,
                external_id=external_id,
            )
            for title in entry.titles
        ]

    async def resolve(self, media: ParsedMedia) -> list[MetadataCandidate]:
        return self.candidates(media.release_title)

    def __contains__(self, release_title: object) -> bool:
        return isinstance(release_title, str) and self.lookup(release_title) is not None

    def __len__(self) -> int:
        return len(self._entries)
