from __future__ import annotations

from html.parser import HTMLParser
from urllib.parse import urlsplit

from .base import SubtitleCandidate, safe_http_url
from .generic import GenericExtractor, _LinkParser


class _MainFrameParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.source: str | None = None

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        if tag.lower() != "iframe":
            return
        values = {key.lower(): value for key, value in attrs if value is not None}
        if values.get("id") == "mainFrame" and values.get("src"):
            self.source = values["src"]


class NaverExtractor(GenericExtractor):
    """Follow Naver Blog's frame page and extract its real attachments."""

    def can_handle(self, url: str) -> bool:
        safe_url = safe_http_url(url)
        if safe_url is None:
            return False
        hostname = (urlsplit(safe_url).hostname or "").lower()
        return hostname == "blog.naver.com"

    async def extract(self, url: str) -> list[SubtitleCandidate]:
        source_page = safe_http_url(url)
        if source_page is None:
            raise ValueError(f"unsafe page URL: {url!r}")

        response = await self._get(source_page)
        response.raise_for_status()
        final_page = safe_http_url(str(getattr(response, "url", source_page)))
        if final_page is None:
            raise ValueError("redirected to an unsafe page URL")

        frame_parser = _MainFrameParser()
        frame_parser.feed(response.text)
        if frame_parser.source:
            frame_url = safe_http_url(frame_parser.source, base_url=final_page)
            if frame_url is None:
                raise ValueError("Naver main frame URL was unsafe")
            response = await self._get(frame_url)
            response.raise_for_status()
            final_page = safe_http_url(str(getattr(response, "url", frame_url)))
            if final_page is None:
                raise ValueError("Naver frame redirected to an unsafe URL")

        parser = _LinkParser()
        parser.feed(response.text)
        candidates: dict[str, SubtitleCandidate] = {}
        for attributes in parser.links:
            candidate = self._candidate_from_attributes(attributes, final_page)
            if candidate is not None:
                candidates.setdefault(candidate.url, candidate)
        return list(candidates.values())
