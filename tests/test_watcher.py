from pathlib import Path

from app.watcher import MediaEventHandler, wait_until_stable


def test_wait_until_stable(tmp_path: Path) -> None:
    media = tmp_path / "episode.mkv"
    media.write_bytes(b"video")
    assert wait_until_stable(
        media,
        stable_seconds=0.01,
        poll_seconds=0.01,
        timeout_seconds=1,
    )


def test_handler_filters_extensions() -> None:
    async def process(path: Path) -> None:
        raise AssertionError("should not run")

    handler = MediaEventHandler(process, video_extensions={".mkv"})
    handler._submit(Path("/tmp/notes.txt"))
    assert not handler._in_progress
