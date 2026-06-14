from __future__ import annotations

from typing import Any

import httpx

from app.models import MetadataCandidate, ParsedMedia


ANILIST_ENDPOINT = "https://graphql.anilist.co"
_QUERY = """
query ($search: String) {
  Page(page: 1, perPage: 5) {
    media(search: $search, type: ANIME) {
      id
      season
      seasonYear
      title { romaji english native }
    }
  }
}
"""


class AniListProvider:
    """Resolve release titles through AniList's GraphQL API."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        endpoint: str = ANILIST_ENDPOINT,
        timeout: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.enabled = enabled
        self.endpoint = endpoint
        self.timeout = timeout
        self._client = client

    async def resolve(self, media: ParsedMedia) -> list[MetadataCandidate]:
        if not self.enabled or not media.release_title.strip():
            return []

        try:
            if self._client is not None:
                response = await self._client.post(
                    self.endpoint,
                    json={"query": _QUERY, "variables": {"search": media.release_title}},
                )
            else:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(
                        self.endpoint,
                        json={"query": _QUERY, "variables": {"search": media.release_title}},
                    )
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError, TypeError):
            return []

        return self._parse_payload(payload)

    @staticmethod
    def _parse_payload(payload: Any) -> list[MetadataCandidate]:
        if not isinstance(payload, dict) or payload.get("errors"):
            return []
        try:
            media_items = payload["data"]["Page"]["media"]
        except (KeyError, TypeError):
            return []
        if not isinstance(media_items, list):
            return []

        candidates: list[MetadataCandidate] = []
        seen: set[str] = set()
        for rank, item in enumerate(media_items):
            if not isinstance(item, dict):
                continue
            titles = item.get("title")
            if not isinstance(titles, dict):
                continue
            score = max(70.0, 90.0 - rank * 5)
            for title_type in ("romaji", "english", "native"):
                title = titles.get(title_type)
                key = str(title).casefold().strip() if title else ""
                if not key or key in seen:
                    continue
                seen.add(key)
                candidates.append(
                    MetadataCandidate(
                        title=str(title).strip(),
                        title_type=title_type,
                        source="anilist",
                        score=score,
                        year=_integer(item.get("seasonYear")),
                        season=_string(item.get("season")),
                        external_id=_string(item.get("id")),
                    )
                )
        return candidates


def _integer(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _string(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None
