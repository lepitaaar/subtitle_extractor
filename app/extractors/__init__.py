from __future__ import annotations

from collections.abc import Iterable

from .base import (
    DEFAULT_ALLOWED_EXTENSIONS,
    BaseExtractor,
    SubtitleCandidate,
    safe_http_url,
)
from .generic import GenericExtractor
from .naver import NaverExtractor
from .tistory import TistoryExtractor


def get_extractor(
    url: str,
    *,
    client: object | None = None,
    allowed_extensions: Iterable[str] = DEFAULT_ALLOWED_EXTENSIONS,
) -> BaseExtractor:
    naver = NaverExtractor(client=client, allowed_extensions=allowed_extensions)
    if naver.can_handle(url):
        return naver
    tistory = TistoryExtractor(
        client=client, allowed_extensions=allowed_extensions
    )
    if tistory.can_handle(url):
        return tistory
    generic = GenericExtractor(client=client, allowed_extensions=allowed_extensions)
    if generic.can_handle(url):
        return generic
    raise ValueError(f"no extractor supports URL: {url!r}")


__all__ = [
    "BaseExtractor",
    "DEFAULT_ALLOWED_EXTENSIONS",
    "GenericExtractor",
    "NaverExtractor",
    "SubtitleCandidate",
    "TistoryExtractor",
    "get_extractor",
    "safe_http_url",
]
