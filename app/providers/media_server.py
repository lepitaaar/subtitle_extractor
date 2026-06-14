from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable

import httpx

from app.models import MetadataCandidate, ParsedMedia
from app.providers.local_metadata import LocalMetadataProvider


class MediaServerProvider:
    """Query the Jellyfin/Emby-compatible item search API when configured."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        *,
        user_id: str | None = None,
        metadata_paths: Iterable[str | Path] | None = None,
        timeout: float = 5.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") if base_url else None
        self.api_key = api_key
        self.user_id = user_id
        self.timeout = timeout
        self._client = client
        self._local_provider = LocalMetadataProvider(metadata_paths)

    async def resolve(self, media: ParsedMedia) -> list[MetadataCandidate]:
        if not self.base_url:
            local_candidates = await self._local_provider.resolve(media)
            return [
                replace(candidate, source="media_server")
                for candidate in local_candidates
            ]
        if not media.release_title.strip():
            return []
        endpoint = (
            f"{self.base_url}/Users/{self.user_id}/Items"
            if self.user_id
            else f"{self.base_url}/Items"
        )
        params = {
            "searchTerm": media.release_title,
            "recursive": "true",
            "includeItemTypes": "Series,Season,Movie",
            "fields": "OriginalTitle,ProductionYear,ProviderIds",
            "limit": "5",
        }
        headers = {"X-Emby-Token": self.api_key} if self.api_key else {}
        try:
            if self._client is not None:
                response = await self._client.get(endpoint, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.get(endpoint, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError, TypeError):
            return []
        return self._parse_payload(payload)

    @staticmethod
    def _parse_payload(payload: Any) -> list[MetadataCandidate]:
        items = payload.get("Items", payload) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            return []
        candidates: list[MetadataCandidate] = []
        seen: set[str] = set()
        for rank, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            provider_ids = item.get("ProviderIds")
            external_id = None
            if isinstance(provider_ids, dict):
                for name in ("AniList", "Tvdb", "Tmdb", "Imdb"):
                    if provider_ids.get(name):
                        external_id = str(provider_ids[name])
                        break
            for key, title_type in (("Name", "display"), ("OriginalTitle", "native")):
                title = item.get(key)
                normalized = str(title).casefold().strip() if title else ""
                if not normalized or normalized in seen:
                    continue
                seen.add(normalized)
                candidates.append(
                    MetadataCandidate(
                        title=str(title).strip(),
                        title_type=title_type,
                        source="media_server",
                        score=max(70.0, 92.0 - rank * 5),
                        year=_integer(item.get("ProductionYear")),
                        external_id=external_id,
                    )
                )
        return candidates


def _integer(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
