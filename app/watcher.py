from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

logger = logging.getLogger(__name__)

ProcessCallback = Callable[[Path], Awaitable[object]]
FailureCallback = Callable[[Path, str], None]


def wait_until_stable(
    path: Path,
    *,
    stable_seconds: float = 5.0,
    poll_seconds: float = 1.0,
    timeout_seconds: float = 1800.0,
) -> bool:
    """Wait until a file's size and mtime remain unchanged."""

    deadline = time.monotonic() + timeout_seconds
    unchanged_since: float | None = None
    previous: tuple[int, int] | None = None

    while time.monotonic() < deadline:
        try:
            stat = path.stat()
        except FileNotFoundError:
            return False
        current = (stat.st_size, stat.st_mtime_ns)
        if current == previous and stat.st_size > 0:
            unchanged_since = unchanged_since or time.monotonic()
            if time.monotonic() - unchanged_since >= stable_seconds:
                return True
        else:
            previous = current
            unchanged_since = None
        time.sleep(poll_seconds)
    return False


class MediaEventHandler(FileSystemEventHandler):
    """Bridge watchdog's thread callbacks to an asynchronous processor."""

    def __init__(
        self,
        process: ProcessCallback,
        *,
        video_extensions: Iterable[str],
        failure_callback: FailureCallback | None = None,
        stable_seconds: float = 5.0,
    ) -> None:
        self.process = process
        self.video_extensions = {item.lower() for item in video_extensions}
        self.failure_callback = failure_callback
        self.stable_seconds = stable_seconds
        self._in_progress: set[Path] = set()
        self._lock = threading.Lock()

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._submit(Path(event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and hasattr(event, "dest_path"):
            self._submit(Path(event.dest_path))

    def _submit(self, path: Path) -> None:
        path = path.resolve()
        if path.suffix.lower() not in self.video_extensions:
            return
        with self._lock:
            if path in self._in_progress:
                return
            self._in_progress.add(path)
        threading.Thread(
            target=self._process_path,
            args=(path,),
            name=f"anissia-subs:{path.name}",
            daemon=True,
        ).start()

    def _process_path(self, path: Path) -> None:
        try:
            if not wait_until_stable(path, stable_seconds=self.stable_seconds):
                raise TimeoutError("media file did not become stable")
            asyncio.run(self.process(path))
        except Exception as exc:
            logger.exception("failed to process %s", path)
            if self.failure_callback:
                self.failure_callback(path, str(exc))
        finally:
            with self._lock:
                self._in_progress.discard(path)


def watch_directories(
    directories: Iterable[Path],
    process: ProcessCallback,
    *,
    video_extensions: Iterable[str],
    failure_callback: FailureCallback | None = None,
    stable_seconds: float = 5.0,
) -> None:
    """Watch directories until interrupted."""

    paths = [path.expanduser().resolve() for path in directories]
    if not paths:
        raise ValueError("at least one watch directory is required")
    for path in paths:
        if not path.is_dir():
            raise FileNotFoundError(f"watch directory does not exist: {path}")

    handler = MediaEventHandler(
        process,
        video_extensions=video_extensions,
        failure_callback=failure_callback,
        stable_seconds=stable_seconds,
    )
    observer = Observer()
    for path in paths:
        observer.schedule(handler, str(path), recursive=True)
    observer.start()
    logger.info("watching %s", ", ".join(str(path) for path in paths))
    try:
        while observer.is_alive():
            observer.join(1)
    except KeyboardInterrupt:
        observer.stop()
    finally:
        observer.stop()
        observer.join()
