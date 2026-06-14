from __future__ import annotations

from html.parser import HTMLParser

from .base import (
    BaseExtractor,
    SubtitleCandidate,
    allowed_filename,
    filename_from_url,
    google_drive_download_url,
    safe_http_url,
)


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[dict[str, str]] = []
        self._active_link: dict[str, str] | None = None
        self._anchor_depth = 0

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        values = {key.lower(): value for key, value in attrs if value is not None}
        lowered = tag.lower()
        if lowered == "a" and "href" in values:
            values["__text"] = ""
            self.links.append(values)
            self._active_link = values
            self._anchor_depth = 1
        elif self._active_link is not None:
            self._anchor_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if self._active_link is None:
            return
        self._anchor_depth -= 1
        if tag.lower() == "a" or self._anchor_depth <= 0:
            self._active_link["__text"] = " ".join(
                self._active_link["__text"].split()
            )
            self._active_link = None
            self._anchor_depth = 0

    def handle_data(self, data: str) -> None:
        if self._active_link is not None:
            self._active_link["__text"] += f" {data}"


class GenericExtractor(BaseExtractor):
    def can_handle(self, url: str) -> bool:
        return safe_http_url(url) is not None

    async def extract(self, url: str) -> list[SubtitleCandidate]:
        source_page = safe_http_url(url)
        if source_page is None:
            raise ValueError(f"unsafe page URL: {url!r}")

        response = await self._get(source_page)
        response.raise_for_status()
        final_page = safe_http_url(str(getattr(response, "url", source_page)))
        if final_page is None:
            raise ValueError("redirected to an unsafe page URL")

        parser = _LinkParser()
        parser.feed(response.text)
        candidates: dict[str, SubtitleCandidate] = {}
        for attributes in parser.links:
            candidate = self._candidate_from_attributes(attributes, final_page)
            if candidate is not None:
                candidates.setdefault(candidate.url, candidate)
        return list(candidates.values())

    def _candidate_from_attributes(
        self, attributes: dict[str, str], source_page: str
    ) -> SubtitleCandidate | None:
        target = safe_http_url(attributes["href"], base_url=source_page)
        if target is None:
            return None
        text_hint = _safe_text_hint(attributes.get("__text"))
        drive_target = google_drive_download_url(target)
        if drive_target is not None:
            return SubtitleCandidate(
                url=drive_target,
                filename=text_hint,
                source_page=source_page,
            )

        filename = _attribute_filename(attributes) or filename_from_url(target)
        if not allowed_filename(filename, self.allowed_extensions):
            filename = text_hint
        if not allowed_filename(filename, self.allowed_extensions):
            return None
        return SubtitleCandidate(
            url=target,
            filename=filename,
            source_page=source_page,
        )


def _attribute_filename(attributes: dict[str, str]) -> str | None:
    for key in ("download", "data-filename", "data-file-name", "data-origin-name"):
        value = attributes.get(key)
        if value:
            return value.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return None


def _safe_text_hint(value: str | None) -> str | None:
    if not value or "\x00" in value:
        return None
    normalized = " ".join(value.split()).strip()
    return normalized[:255] or None
