import asyncio
import io
import zipfile
from pathlib import Path

import pytest

from app.downloader import (
    DownloadError,
    SubtitleDownloader,
    UnsupportedArchiveError,
    filename_from_content_disposition,
)
from app.extractors import SubtitleCandidate


class Response:
    def __init__(self, content: bytes, url: str, headers=None) -> None:
        self.content = content
        self.url = url
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        return None


class Client:
    def __init__(self, response: Response) -> None:
        self.response = response

    async def get(self, url: str, **kwargs):
        return self.response


def candidate(url: str, filename: str | None = None) -> SubtitleCandidate:
    return SubtitleCandidate(url=url, filename=filename, source_page="https://page")


def make_zip(files: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def test_download_uses_content_disposition_and_atomic_destination(tmp_path: Path) -> None:
    video = tmp_path / "Anime - 01.mkv"
    response = Response(
        b"subtitle",
        "https://cdn.example/file",
        {"content-disposition": "attachment; filename*=UTF-8''episode%2001.srt"},
    )

    result = asyncio.run(
        SubtitleDownloader(client=Client(response)).download(
            candidate(
                "https://drive.google.com/uc?export=download&id=abc123",
                filename=None,
            ),
            video,
        )
    )

    assert result == tmp_path / "Anime - 01.ko.srt"
    assert result.read_bytes() == b"subtitle"
    assert list(tmp_path.glob(".*.tmp")) == []
    assert filename_from_content_disposition(
        'attachment; filename="../../unsafe.smi"'
    ) == "unsafe.smi"


def test_zip_rejects_traversal_even_when_subtitle_is_present(tmp_path: Path) -> None:
    response = Response(
        make_zip({"../escape.srt": b"bad", "safe.srt": b"good"}),
        "https://example.com/file.zip",
    )

    with pytest.raises(DownloadError, match="unsafe ZIP"):
        asyncio.run(
            SubtitleDownloader(client=Client(response)).download(
                candidate("https://example.com/file.zip"), tmp_path / "video.mkv"
            )
        )
    assert not (tmp_path.parent / "escape.srt").exists()


def test_zip_selection_is_deterministic(tmp_path: Path) -> None:
    response = Response(
        make_zip({"z.srt": b"z", "b.smi": b"b", "a.smi": b"a"}),
        "https://example.com/file.zip",
    )

    result = asyncio.run(
        SubtitleDownloader(client=Client(response)).download(
            candidate("https://example.com/file.zip"), tmp_path / "video.mkv"
        )
    )

    assert result.name == "video.ko.smi"
    assert result.read_bytes() == b"a"


def test_7z_fails_clearly(tmp_path: Path) -> None:
    response = Response(b"7z payload", "https://example.com/file.7z")

    with pytest.raises(UnsupportedArchiveError, match="7z archives"):
        asyncio.run(
            SubtitleDownloader(client=Client(response)).download(
                candidate("https://example.com/file.7z"), tmp_path / "video.mkv"
            )
        )
