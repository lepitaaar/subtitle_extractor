from __future__ import annotations

import re
from pathlib import Path

from app.models import ParsedMedia


_GROUP_RE = re.compile(r"^\[(?P<group>[^\]]+)\]\s*")
_RESOLUTION_RE = re.compile(r"(?i)\b(?P<resolution>\d{3,4}p)\b")
_SXXEXX_RE = re.compile(
    r"(?i)^(?P<title>.+?)[ ._-]+S(?P<season>\d{1,2})E(?P<episode>\d+(?:\.\d+)?)\b"
)
_DASH_EPISODE_RE = re.compile(
    r"^(?P<title>.+?)\s+-\s+(?P<episode>\d+(?:\.\d+)?)(?:v\d+)?(?:\s|$)",
    re.IGNORECASE,
)
_TRAILING_EPISODE_RE = re.compile(
    r"^(?P<title>.+?)[ ._-]+(?P<episode>\d+(?:\.\d+)?)(?:v\d+)?(?:\s|$)",
    re.IGNORECASE,
)
_SEASON_SUFFIX_RE = re.compile(
    r"(?i)(?:\s+|[-_.])S(?:eason)?\s*(?P<season>\d{1,2})$"
)


def _normalize_number(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        number = float(value)
    except ValueError:
        return value
    return str(int(number)) if number.is_integer() else f"{number:g}"


def parse_media_file(path: str | Path) -> ParsedMedia:
    """Parse common anime release filename conventions."""

    media_path = Path(path)
    name = media_path.name
    stem = media_path.stem

    group_match = _GROUP_RE.match(stem)
    release_group = group_match.group("group").strip() if group_match else None
    body = _GROUP_RE.sub("", stem, count=1).strip()

    resolution_match = _RESOLUTION_RE.search(body)
    resolution = resolution_match.group("resolution").lower() if resolution_match else None

    season: str | None = None
    episode: str | None = None
    title = body

    match = _SXXEXX_RE.match(body)
    if match:
        title = match.group("title")
        season = _normalize_number(match.group("season"))
        episode = _normalize_number(match.group("episode"))
    else:
        match = _DASH_EPISODE_RE.match(body) or _TRAILING_EPISODE_RE.match(body)
        if match:
            title = match.group("title")
            episode = _normalize_number(match.group("episode"))

    title = re.sub(r"\s+", " ", title).strip(" ._-")
    suffix_match = _SEASON_SUFFIX_RE.search(title)
    if suffix_match and season is None:
        season = _normalize_number(suffix_match.group("season"))

    if not title:
        raise ValueError(f"could not parse a release title from {name!r}")

    return ParsedMedia(
        path=media_path,
        release_title=title,
        episode=episode,
        season=season,
        release_group=release_group,
        resolution=resolution,
    )
