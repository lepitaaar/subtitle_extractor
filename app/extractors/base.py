from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import PurePosixPath
import re
from typing import Iterable
from urllib.parse import parse_qs, urlencode, unquote, urljoin, urlsplit, urlunsplit

try:
    from app.models import SubtitleCandidate
except ImportError:
    @dataclass(frozen=True)
    class SubtitleCandidate:
        url: str
        filename: str | None
        source_page: str


DEFAULT_ALLOWED_EXTENSIONS = frozenset(
    {".smi", ".srt", ".ass", ".ssa", ".zip", ".7z"}
)


def normalize_extensions(extensions: Iterable[str]) -> frozenset[str]:
    return frozenset(
        extension.lower() if extension.startswith(".") else f".{extension.lower()}"
        for extension in extensions
    )


def safe_http_url(url: str, *, base_url: str | None = None) -> str | None:
    """Resolve an HTTP(S) URL while rejecting credentials and non-web schemes."""
    value = urljoin(base_url, url) if base_url else url
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except (TypeError, ValueError):
        return None
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or port is not None and not 1 <= port <= 65535
    ):
        return None
    return urlunsplit(
        (parsed.scheme.lower(), parsed.netloc, parsed.path, parsed.query, "")
    )


def filename_from_url(url: str) -> str | None:
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    for key in ("filename", "fileName", "file", "name"):
        values = query.get(key)
        if values:
            filename = _safe_basename(values[-1])
            if filename:
                return filename
    return _safe_basename(unquote(PurePosixPath(parsed.path).name))


def google_drive_download_url(url: str) -> str | None:
    """Convert common public Google Drive file links to download URLs."""

    parsed = urlsplit(url)
    if (parsed.hostname or "").lower() != "drive.google.com":
        return None

    file_id: str | None = None
    match = re.fullmatch(r"/file/d/([A-Za-z0-9_-]+)/?(?:view)?/?", parsed.path)
    if match:
        file_id = match.group(1)
    elif parsed.path.rstrip("/") in {"/open", "/uc"}:
        values = parse_qs(parsed.query).get("id", ())
        if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]+", values[0]):
            file_id = values[0]

    if not file_id:
        return None
    return urlunsplit(
        (
            "https",
            "drive.google.com",
            "/uc",
            urlencode({"export": "download", "id": file_id}),
            "",
        )
    )


def allowed_filename(
    filename: str | None,
    allowed_extensions: Iterable[str] = DEFAULT_ALLOWED_EXTENSIONS,
) -> bool:
    if not filename:
        return False
    return PurePosixPath(filename).suffix.lower() in normalize_extensions(
        allowed_extensions
    )


def _safe_basename(value: str) -> str | None:
    value = unquote(value).replace("\\", "/").rstrip("/")
    filename = PurePosixPath(value).name.strip()
    if not filename or filename in {".", ".."} or "\x00" in filename:
        return None
    return filename


class BaseExtractor(ABC):
    def __init__(
        self,
        *,
        client: object | None = None,
        allowed_extensions: Iterable[str] = DEFAULT_ALLOWED_EXTENSIONS,
    ) -> None:
        self.client = client
        self.allowed_extensions = normalize_extensions(allowed_extensions)

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def extract(self, url: str) -> list[SubtitleCandidate]:
        raise NotImplementedError

    async def _get(self, url: str):
        if self.client is not None:
            return await self.client.get(url, follow_redirects=True)

        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError("httpx is required for network extraction") from exc

        async with httpx.AsyncClient(follow_redirects=True) as client:
            return await client.get(url)
