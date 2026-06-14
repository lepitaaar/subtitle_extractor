from __future__ import annotations

from urllib.parse import urlsplit

from .base import SubtitleCandidate, allowed_filename, filename_from_url, safe_http_url
from .generic import GenericExtractor, _safe_text_hint


class TistoryExtractor(GenericExtractor):
    _FILENAME_ATTRIBUTES = (
        "download",
        "data-filename",
        "data-file-name",
        "data-origin-name",
    )

    def can_handle(self, url: str) -> bool:
        safe_url = safe_http_url(url)
        if safe_url is None:
            return False
        hostname = (urlsplit(safe_url).hostname or "").lower()
        return hostname == "tistory.com" or hostname.endswith(".tistory.com")

    def _candidate_from_attributes(
        self, attributes: dict[str, str], source_page: str
    ) -> SubtitleCandidate | None:
        target = safe_http_url(attributes["href"], base_url=source_page)
        if target is None:
            return None

        filename = next(
            (
                value.replace("\\", "/").rsplit("/", 1)[-1]
                for key in self._FILENAME_ATTRIBUTES
                if (value := attributes.get(key))
            ),
            None,
        )
        if not allowed_filename(filename, self.allowed_extensions):
            filename = _safe_text_hint(attributes.get("__text"))
        if not allowed_filename(filename, self.allowed_extensions):
            filename = filename_from_url(target)
        if allowed_filename(filename, self.allowed_extensions):
            return SubtitleCandidate(
                url=target,
                filename=filename,
                source_page=source_page,
            )
        return super()._candidate_from_attributes(attributes, source_page)
