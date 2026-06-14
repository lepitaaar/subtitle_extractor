from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.config import AppConfig, DatabaseConfig, MetadataConfig
from app.service import SubtitleService


pytestmark = [
    pytest.mark.live_e2e,
    pytest.mark.skipif(
        os.environ.get("ANISSIA_LIVE_E2E") != "1",
        reason="set ANISSIA_LIVE_E2E=1 to run live downloads",
    ),
]


@pytest.mark.parametrize(
    ("release_name", "expected_extension"),
    [
        ("[E2E] 명탐정 프리큐어! - 20.mkv", ".ass"),
        ("[E2E] 고깔모자의 아틀리에 - 11.mkv", ".ass"),
        ("[E2E] 보노보노 - 200.mkv", ".smi"),
        ("[E2E] 지팡이와 검의 위스토리아 2기 - 09.mkv", ".smi"),
    ],
)
@pytest.mark.asyncio
async def test_live_title_to_subtitle_download(
    tmp_path: Path,
    release_name: str,
    expected_extension: str,
) -> None:
    config = AppConfig(
        metadata=MetadataConfig(providers=(), anilist_enabled=False),
        database=DatabaseConfig(tmp_path / "e2e.sqlite"),
    )
    media_path = tmp_path / release_name

    async with SubtitleService(config) as service:
        result = await service.download(media_path)

    assert result.subtitle_path is not None
    assert result.subtitle_path.is_file()
    assert result.subtitle_path.suffix == expected_extension
    assert result.subtitle_path.stat().st_size > 0
