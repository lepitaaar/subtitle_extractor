from pathlib import Path

from app.config import load_config


def test_load_defaults() -> None:
    config = load_config()
    assert ".mkv" in config.media.video_extensions
    assert config.anissia.base_url == "https://api.anissia.net"


def test_load_yaml(tmp_path: Path) -> None:
    path = tmp_path / "config.yml"
    path.write_text(
        """
media:
  watch_dirs: [/anime]
  video_extensions: [mkv]
metadata:
  aliases:
    Example: 42
database:
  path: ./custom.db
""",
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.media.watch_dirs == (Path("/anime"),)
    assert config.media.video_extensions == (".mkv",)
    assert config.metadata.aliases == {"Example": 42}
    assert config.database.path == Path("./custom.db")
