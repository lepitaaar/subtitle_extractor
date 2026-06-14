from __future__ import annotations

from typing import Protocol

from app.models import MetadataCandidate, ParsedMedia


class MetadataProvider(Protocol):
    """Interface implemented by release metadata providers."""

    async def resolve(self, media: ParsedMedia) -> list[MetadataCandidate]:
        """Return zero or more title candidates for a parsed media file."""


from .anilist import AniListProvider
from .local_metadata import LocalMetadataProvider
from .media_server import MediaServerProvider

__all__ = [
    "AniListProvider",
    "LocalMetadataProvider",
    "MediaServerProvider",
    "MetadataProvider",
]
