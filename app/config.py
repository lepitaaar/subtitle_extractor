from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class MediaConfig:
    watch_dirs: tuple[Path, ...] = ()
    video_extensions: tuple[str, ...] = (".mkv", ".mp4", ".avi")
    save_subtitle_next_to_video: bool = True
    subtitle_suffix: str = "ko"


@dataclass(frozen=True)
class AnissiaConfig:
    base_url: str = "https://api.anissia.net"
    request_timeout_seconds: float = 10.0
    schedule_cache_ttl_seconds: int = 21600


@dataclass(frozen=True)
class MatchingConfig:
    title_threshold: float = 75.0
    autocorrect_threshold: float = 80.0
    list_threshold: float = 70.0
    metadata_threshold: float = 70.0
    prefer_exact_episode: bool = True
    allow_decimal_episode: bool = True


@dataclass(frozen=True)
class MetadataConfig:
    providers: tuple[str, ...] = ("local_alias", "media_server", "anilist")
    anilist_enabled: bool = True
    media_server_metadata_paths: tuple[str, ...] = (".",)
    title_types: tuple[str, ...] = ("korean", "native", "romaji", "english")
    aliases: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SubtitleConfig:
    allowed_extensions: tuple[str, ...] = (
        ".smi",
        ".srt",
        ".ass",
        ".ssa",
        ".zip",
        ".7z",
    )
    preferred_makers: tuple[str, ...] = ()
    blocked_makers: tuple[str, ...] = ()


@dataclass(frozen=True)
class DownloadConfig:
    retries: int = 3
    user_agent: str = "Mozilla/5.0 AnissiaSubs/0.1"
    rate_limit_seconds: float = 1.0
    max_download_bytes: int = 100 * 1024 * 1024


@dataclass(frozen=True)
class DatabaseConfig:
    path: Path = Path("./data/anissia-subs.db")


@dataclass(frozen=True)
class AppConfig:
    media: MediaConfig = field(default_factory=MediaConfig)
    anissia: AnissiaConfig = field(default_factory=AnissiaConfig)
    matching: MatchingConfig = field(default_factory=MatchingConfig)
    metadata: MetadataConfig = field(default_factory=MetadataConfig)
    subtitle: SubtitleConfig = field(default_factory=SubtitleConfig)
    download: DownloadConfig = field(default_factory=DownloadConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)


def _tuple_extensions(values: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    return tuple(
        value.lower() if value.startswith(".") else f".{value.lower()}"
        for value in (values or ())
    )


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load YAML configuration, or return safe defaults when no path is given."""

    if path is None:
        return AppConfig()
    config_path = Path(path).expanduser()
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ValueError("configuration root must be a mapping")

    media = raw.get("media") or {}
    anissia = raw.get("anissia") or {}
    matching = raw.get("matching") or {}
    metadata = raw.get("metadata") or {}
    subtitle = raw.get("subtitle") or {}
    download = raw.get("download") or {}
    database = raw.get("database") or {}

    return AppConfig(
        media=MediaConfig(
            watch_dirs=tuple(Path(item).expanduser() for item in media.get("watch_dirs", ())),
            video_extensions=_tuple_extensions(
                media.get("video_extensions", MediaConfig.video_extensions)
            ),
            save_subtitle_next_to_video=bool(
                media.get("save_subtitle_next_to_video", True)
            ),
            subtitle_suffix=str(media.get("subtitle_suffix", "ko")),
        ),
        anissia=AnissiaConfig(
            base_url=str(anissia.get("base_url", AnissiaConfig.base_url)).rstrip("/"),
            request_timeout_seconds=float(
                anissia.get("request_timeout_seconds", 10)
            ),
            schedule_cache_ttl_seconds=int(
                anissia.get("schedule_cache_ttl_seconds", 21600)
            ),
        ),
        matching=MatchingConfig(**{
            key: matching.get(key, getattr(MatchingConfig(), key))
            for key in MatchingConfig.__dataclass_fields__
        }),
        metadata=MetadataConfig(
            providers=tuple(metadata.get("providers", MetadataConfig.providers)),
            anilist_enabled=bool(metadata.get("anilist_enabled", True)),
            media_server_metadata_paths=tuple(
                metadata.get("media_server_metadata_paths", (".",))
            ),
            title_types=tuple(metadata.get("title_types", MetadataConfig.title_types)),
            aliases=dict(metadata.get("aliases") or raw.get("aliases") or {}),
        ),
        subtitle=SubtitleConfig(
            allowed_extensions=_tuple_extensions(
                subtitle.get("allowed_extensions", SubtitleConfig.allowed_extensions)
            ),
            preferred_makers=tuple(subtitle.get("preferred_makers", ())),
            blocked_makers=tuple(subtitle.get("blocked_makers", ())),
        ),
        download=DownloadConfig(**{
            key: download.get(key, getattr(DownloadConfig(), key))
            for key in DownloadConfig.__dataclass_fields__
        }),
        database=DatabaseConfig(
            path=Path(database.get("path", "./data/anissia-subs.db")).expanduser()
        ),
    )
