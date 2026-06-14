from __future__ import annotations

import os
import re
import stat
import tempfile
import zipfile
from email.message import Message
from pathlib import Path, PurePosixPath
from typing import Iterable
from urllib.parse import unquote

from app.extractors.base import (
    DEFAULT_ALLOWED_EXTENSIONS,
    SubtitleCandidate,
    filename_from_url,
    normalize_extensions,
    safe_http_url,
)


SUBTITLE_EXTENSIONS = frozenset({".smi", ".srt", ".ass", ".ssa"})
ARCHIVE_EXTENSIONS = frozenset({".zip", ".7z"})
_FORMAT_PRIORITY = {".smi": 0, ".srt": 1, ".ass": 2, ".ssa": 3}


class DownloadError(RuntimeError):
    pass


class UnsupportedArchiveError(DownloadError):
    pass


class SubtitleDownloader:
    def __init__(
        self,
        *,
        client: object | None = None,
        allowed_extensions: Iterable[str] = DEFAULT_ALLOWED_EXTENSIONS,
        max_download_bytes: int = 50 * 1024 * 1024,
        max_archive_members: int = 100,
        max_extracted_bytes: int = 100 * 1024 * 1024,
    ) -> None:
        self.client = client
        self.allowed_extensions = normalize_extensions(allowed_extensions)
        self.max_download_bytes = max_download_bytes
        self.max_archive_members = max_archive_members
        self.max_extracted_bytes = max_extracted_bytes

    async def download(
        self,
        candidate: SubtitleCandidate,
        video_path: str | Path,
        *,
        destination_dir: str | Path | None = None,
        language_suffix: str = "ko",
    ) -> Path:
        requested_url = safe_http_url(candidate.url)
        if requested_url is None:
            raise DownloadError(f"unsafe download URL: {candidate.url!r}")

        response = await self._get(requested_url)
        response.raise_for_status()
        final_url = safe_http_url(str(getattr(response, "url", requested_url)))
        if final_url is None:
            raise DownloadError("download redirected to an unsafe URL")

        payload = response.content
        if not payload:
            raise DownloadError("downloaded file is empty")
        if len(payload) > self.max_download_bytes:
            raise DownloadError("download exceeds configured size limit")

        filename = (
            filename_from_content_disposition(
                getattr(response, "headers", {}).get("content-disposition")
            )
            or _safe_candidate_filename(candidate.filename)
            or filename_from_url(final_url)
        )
        if filename is None:
            raise DownloadError("could not determine downloaded filename")
        extension = Path(filename).suffix.lower()
        if extension not in self.allowed_extensions:
            raise DownloadError(f"disallowed downloaded extension: {extension or '<none>'}")

        subtitle_payload, subtitle_extension = self._prepare_payload(
            payload, extension
        )
        video = Path(video_path)
        target_dir = Path(destination_dir) if destination_dir else video.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        destination = target_dir / (
            f"{video.stem}.{language_suffix}{subtitle_extension}"
        )
        _atomic_write(destination, subtitle_payload)
        return destination

    def _prepare_payload(self, payload: bytes, extension: str) -> tuple[bytes, str]:
        if extension in SUBTITLE_EXTENSIONS:
            return payload, extension
        if extension == ".7z":
            raise UnsupportedArchiveError(
                "7z archives are not supported; install and integrate a 7z dependency"
            )
        if extension != ".zip":
            raise DownloadError(f"unsupported file type: {extension}")
        return self._extract_zip(payload)

    def _extract_zip(self, payload: bytes) -> tuple[bytes, str]:
        with tempfile.TemporaryDirectory(prefix="anissia-subs-") as directory:
            archive_path = Path(directory) / "download.zip"
            archive_path.write_bytes(payload)
            try:
                with zipfile.ZipFile(archive_path) as archive:
                    members = archive.infolist()
                    if len(members) > self.max_archive_members:
                        raise DownloadError("ZIP contains too many members")
                    total_size = sum(member.file_size for member in members)
                    if total_size > self.max_extracted_bytes:
                        raise DownloadError("ZIP extracted size exceeds configured limit")

                    subtitles = []
                    for member in members:
                        _validate_zip_member(member)
                        extension = PurePosixPath(
                            member.filename.replace("\\", "/")
                        ).suffix.lower()
                        if not member.is_dir() and extension in SUBTITLE_EXTENSIONS:
                            subtitles.append(member)
                    if not subtitles:
                        raise DownloadError("ZIP contains no supported subtitle files")

                    selected = min(
                        subtitles,
                        key=lambda member: (
                            _FORMAT_PRIORITY[
                                PurePosixPath(member.filename).suffix.lower()
                            ],
                            member.filename.casefold(),
                            member.filename,
                        ),
                    )
                    data = archive.read(selected)
            except zipfile.BadZipFile as exc:
                raise DownloadError("invalid ZIP archive") from exc

        if len(data) > self.max_extracted_bytes:
            raise DownloadError("selected subtitle exceeds configured size limit")
        return data, PurePosixPath(selected.filename).suffix.lower()

    async def _get(self, url: str):
        if self.client is not None:
            return await self.client.get(url, follow_redirects=True)
        try:
            import httpx
        except ImportError as exc:
            raise RuntimeError("httpx is required for network downloads") from exc
        async with httpx.AsyncClient(follow_redirects=True) as client:
            return await client.get(url)


async def download_subtitle(
    candidate: SubtitleCandidate,
    video_path: str | Path,
    **kwargs,
) -> Path:
    downloader_options = {
        key: kwargs.pop(key)
        for key in list(kwargs)
        if key
        in {
            "client",
            "allowed_extensions",
            "max_download_bytes",
            "max_archive_members",
            "max_extracted_bytes",
        }
    }
    return await SubtitleDownloader(**downloader_options).download(
        candidate, video_path, **kwargs
    )


def filename_from_content_disposition(value: str | None) -> str | None:
    if not value:
        return None
    message = Message()
    message["content-disposition"] = value
    filename = message.get_filename()
    if not filename:
        match = re.search(r"filename\*\s*=\s*[^']*''([^;]+)", value, re.I)
        filename = unquote(match.group(1)) if match else None
    return _safe_candidate_filename(filename)


def _safe_candidate_filename(value: str | None) -> str | None:
    if not value or "\x00" in value:
        return None
    filename = value.replace("\\", "/").rsplit("/", 1)[-1].strip()
    return filename if filename not in {"", ".", ".."} else None


def _validate_zip_member(member: zipfile.ZipInfo) -> None:
    normalized = member.filename.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or normalized.startswith("/")
        or any(part == ".." for part in path.parts)
        or re.match(r"^[A-Za-z]:", normalized)
    ):
        raise DownloadError(f"unsafe ZIP member path: {member.filename!r}")
    mode = member.external_attr >> 16
    if stat.S_ISLNK(mode):
        raise DownloadError(f"ZIP symlink is not allowed: {member.filename!r}")


def _atomic_write(destination: Path, payload: bytes) -> None:
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
            delete=False,
        ) as temporary:
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
