from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx


class AnissiaAPIError(RuntimeError):
    """Raised when Anissia returns an unsuccessful or malformed response."""


class AnissiaClient:
    def __init__(
        self,
        *,
        base_url: str = "https://api.anissia.net",
        timeout: float | httpx.Timeout = 10.0,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if client is not None and transport is not None:
            raise ValueError("client and transport are mutually exclusive")

        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=timeout,
            transport=transport,
        )

    async def __aenter__(self) -> AnissiaClient:
        return self

    async def __aexit__(self, *args: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def get_schedule(self, week: int) -> list[dict[str, Any]]:
        if isinstance(week, bool) or not 0 <= week <= 8:
            raise ValueError("week must be an integer from 0 through 8")
        data = await self._get_data(f"/anime/schedule/{week}")
        return self._dict_list(data, "schedule")

    async def get_all_schedules(self) -> list[dict[str, Any]]:
        schedules: list[dict[str, Any]] = []
        for week in range(9):
            schedules.extend(await self.get_schedule(week))
        return schedules

    async def get_captions(self, anime_no: int) -> list[dict[str, Any]]:
        self._validate_anime_no(anime_no)
        data = await self._get_data(f"/anime/caption/animeNo/{anime_no}")
        return self._dict_list(data, "caption")

    async def autocorrect(self, query: str) -> list[tuple[int, str]]:
        query = self._validate_query(query)
        data = await self._get_data("/anime/autocorrect", params={"q": query})
        if not isinstance(data, list):
            raise AnissiaAPIError("autocorrect data must be a list")

        candidates: list[tuple[int, str]] = []
        for index, raw in enumerate(data):
            if not isinstance(raw, str):
                raise AnissiaAPIError(
                    f"autocorrect item {index} must be a string"
                )
            number, separator, title = raw.strip().partition(" ")
            if not separator or not number.isdigit() or not title.strip():
                raise AnissiaAPIError(
                    f"invalid autocorrect item at index {index}: {raw!r}"
                )
            candidates.append((int(number), title.strip()))
        return candidates

    async def search_list(self, query: str, page: int = 0) -> dict[str, Any]:
        query = self._validate_query(query)
        if isinstance(page, bool) or not isinstance(page, int) or page < 0:
            raise ValueError("page must be a non-negative integer")
        data = await self._get_data(
            f"/anime/list/{page}",
            params={"q": query},
        )
        if not isinstance(data, dict):
            raise AnissiaAPIError("list data must be an object")
        content = data.get("content")
        if not isinstance(content, list) or not all(
            isinstance(item, dict) for item in content
        ):
            raise AnissiaAPIError("list data.content must be a list of objects")
        return data

    async def search_all_pages(self, query: str) -> list[dict[str, Any]]:
        first = await self.search_list(query, page=0)
        results = list(first["content"])
        total_pages = self._total_pages(first)

        for page in range(1, total_pages):
            payload = await self.search_list(query, page=page)
            results.extend(payload["content"])
            if payload.get("last") is True:
                break
        return results

    async def get_detail(self, anime_no: int) -> dict[str, Any]:
        self._validate_anime_no(anime_no)
        data = await self._get_data(f"/anime/animeNo/{anime_no}")
        if not isinstance(data, dict):
            raise AnissiaAPIError("detail data must be an object")
        return data

    async def _get_data(
        self,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
    ) -> Any:
        try:
            response = await self._client.get(path, params=params)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise AnissiaAPIError(f"Anissia request failed: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise AnissiaAPIError("Anissia response was not valid JSON") from exc

        if isinstance(payload, dict) and ("code" in payload or "data" in payload):
            if payload.get("code") != "ok":
                code = payload.get("code", "<missing>")
                raise AnissiaAPIError(f"Anissia returned code {code!r}")
            if "data" not in payload:
                raise AnissiaAPIError("Anissia wrapper is missing data")
            return payload["data"]
        return payload

    @staticmethod
    def _dict_list(data: Any, name: str) -> list[dict[str, Any]]:
        if not isinstance(data, list) or not all(
            isinstance(item, dict) for item in data
        ):
            raise AnissiaAPIError(f"{name} data must be a list of objects")
        return data

    @staticmethod
    def _total_pages(payload: dict[str, Any]) -> int:
        raw_total = payload.get("totalPages")
        if raw_total is not None:
            if (
                isinstance(raw_total, bool)
                or not isinstance(raw_total, int)
                or raw_total < 0
            ):
                raise AnissiaAPIError("list totalPages must be a non-negative integer")
            return raw_total
        return 1 if payload.get("last", True) else 2

    @staticmethod
    def _validate_query(query: str) -> str:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        return query.strip()

    @staticmethod
    def _validate_anime_no(anime_no: int) -> None:
        if (
            isinstance(anime_no, bool)
            or not isinstance(anime_no, int)
            or anime_no <= 0
        ):
            raise ValueError("anime_no must be a positive integer")
