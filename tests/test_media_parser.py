from pathlib import Path

import pytest

from app.media_parser import parse_media_file


@pytest.mark.parametrize(
    ("filename", "title", "episode", "season", "group", "resolution"),
    [
        (
            "[SubsPlease] Sousou no Frieren - 01 (1080p).mkv",
            "Sousou no Frieren",
            "1",
            None,
            "SubsPlease",
            "1080p",
        ),
        (
            "[Erai-raws] Title - 12 [1080p].mkv",
            "Title",
            "12",
            None,
            "Erai-raws",
            "1080p",
        ),
        ("Title - 01.mkv", "Title", "1", None, None, None),
        ("Title S01E01.mkv", "Title", "1", "1", None, None),
        ("Title 01.mkv", "Title", "1", None, None, None),
        ("Show S2 - 03.5.mkv", "Show S2", "3.5", "2", None, None),
    ],
)
def test_parse_media_file(
    filename: str,
    title: str,
    episode: str,
    season: str | None,
    group: str | None,
    resolution: str | None,
) -> None:
    parsed = parse_media_file(filename)
    assert parsed.path == Path(filename)
    assert parsed.release_title == title
    assert parsed.title == title
    assert parsed.episode == episode
    assert parsed.season == season
    assert parsed.release_group == group
    assert parsed.resolution == resolution
