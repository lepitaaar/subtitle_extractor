from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ParsedMedia:
    """Release information parsed from a video filename."""

    path: Path
    release_title: str
    episode: str | None
    season: str | None = None
    release_group: str | None = None
    resolution: str | None = None

    @property
    def title(self) -> str:
        """Compatibility alias for callers that use the shorter name."""

        return self.release_title


@dataclass(frozen=True)
class MetadataCandidate:
    title: str
    title_type: str
    source: str
    score: float | None = None
    year: int | None = None
    season: str | None = None
    external_id: str | None = None


@dataclass(frozen=True)
class AnimeCandidate:
    anime_no: int
    subject: str
    original_subject: str | None
    source: str
    score: float | None = None


@dataclass(frozen=True)
class CaptionInfo:
    episode: str
    website: str
    name: str
    updated_at: str


@dataclass(frozen=True)
class SubtitleCandidate:
    url: str
    filename: str | None
    source_page: str


@dataclass(frozen=True)
class MatchResult:
    media: ParsedMedia
    metadata_candidates: tuple[MetadataCandidate, ...]
    search_candidates: tuple[AnimeCandidate, ...]
    anime: AnimeCandidate
    detail: dict[str, Any]
    caption: dict[str, Any]


@dataclass(frozen=True)
class DownloadResult:
    match: MatchResult
    extracted_candidates: tuple[SubtitleCandidate, ...] = field(default_factory=tuple)
    subtitle_path: Path | None = None
