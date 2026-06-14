from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from app.config import AppConfig, load_config
from app.db import Database
from app.media_parser import parse_media_file
from app.models import AnimeCandidate, MatchResult
from app.service import SubtitleService
from app.watcher import watch_directories


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="anissia-subs",
        description="Anissia 한국어 애니 자막 검색 및 다운로드",
    )
    parser.add_argument("--config", type=Path, help="YAML 설정 파일")
    parser.add_argument("-v", "--verbose", action="count", default=0)
    subparsers = parser.add_subparsers(dest="command", required=True)

    match = subparsers.add_parser("match", help="영상의 자막 게시물 찾기")
    match.add_argument("media", type=Path)

    download = subparsers.add_parser("download", help="영상 자막 다운로드")
    download.add_argument("media", type=Path)

    search = subparsers.add_parser("search", help="Anissia 제목 검색")
    search.add_argument("query")

    refresh = subparsers.add_parser("refresh-cache", help="편성표 캐시 갱신")
    refresh.set_defaults(command="refresh-cache")

    scan = subparsers.add_parser("scan", help="폴더 내 영상 일괄 처리")
    scan.add_argument("directory", type=Path)

    watch = subparsers.add_parser("watch", help="설정된 폴더 감시")
    watch.add_argument("directories", nargs="*", type=Path)
    watch.add_argument("--stable-seconds", type=float, default=5.0)
    return parser


async def run_async(args: argparse.Namespace, config: AppConfig) -> int:
    async with SubtitleService(config) as service:
        if args.command == "match":
            result = await service.match(args.media)
            _print_match(result)
        elif args.command == "download":
            result = await service.download(args.media)
            _print_match(result.match)
            print(f"\nSubtitle: {result.subtitle_path}")
        elif args.command == "search":
            candidates = await service.search(args.query)
            _print_search(candidates)
            return 0 if candidates else 1
        elif args.command == "refresh-cache":
            count = await service.refresh_schedule_cache()
            print(f"Cached anime: {count}")
        elif args.command == "scan":
            results = await service.scan(args.directory)
            for result in results:
                print(result.subtitle_path)
            print(f"Downloaded subtitles: {len(results)}")
        else:
            raise RuntimeError(f"unsupported async command: {args.command}")
    return 0


def run_watch(args: argparse.Namespace, config: AppConfig) -> int:
    directories = tuple(args.directories) or config.media.watch_dirs
    database = Database(config.database.path)
    database.initialize()

    async def process(path: Path) -> None:
        async with SubtitleService(config, database=database) as service:
            if database.was_successful(path):
                return
            result = await service.download(path)
            print(f"Subtitle: {result.subtitle_path}", flush=True)

    def record_failure(path: Path, reason: str) -> None:
        try:
            media = parse_media_file(path)
            database.record_failure(
                path, reason, media.release_title, media.episode
            )
        except Exception:
            database.record_failure(path, reason)

    watch_directories(
        directories,
        process,
        video_extensions=config.media.video_extensions,
        failure_callback=record_failure,
        stable_seconds=args.stable_seconds,
    )
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        config = load_config(args.config)
        code = (
            run_watch(args, config)
            if args.command == "watch"
            else asyncio.run(run_async(args, config))
        )
    except KeyboardInterrupt:
        code = 130
    except Exception as exc:
        logging.getLogger(__name__).debug("command failed", exc_info=True)
        print(f"Error: {exc}", file=sys.stderr)
        code = 1
    raise SystemExit(code)


def _print_match(result: MatchResult) -> None:
    print(f"File: {result.media.path}")
    print(f"Parsed title: {result.media.release_title}")
    print(f"Parsed episode: {result.media.episode}")
    print("\nSearch candidates:")
    for candidate in result.search_candidates:
        score = f"{candidate.score:.1f}" if candidate.score is not None else "-"
        print(
            f"- {candidate.anime_no}: {candidate.subject} "
            f"[{candidate.source}, score={score}]"
        )
    print("\nMatched anime:")
    print(f"- animeNo: {result.anime.anime_no}")
    print(f"- subject: {result.anime.subject}")
    print(f"- originalSubject: {result.anime.original_subject or ''}")
    print(f"- source: {result.anime.source}")
    print(f"- score: {result.anime.score or 0:.1f}")
    print("\nCaption:")
    print(f"- episode: {result.caption.get('episode', '')}")
    print(f"- maker: {result.caption.get('name', '')}")
    print(f"- page: {result.caption.get('website', '')}")


def _print_search(candidates: list[AnimeCandidate]) -> None:
    for candidate in candidates:
        score = f"{candidate.score:.1f}" if candidate.score is not None else "-"
        print(
            f"{candidate.anime_no}\t{candidate.subject}\t"
            f"{candidate.original_subject or ''}\t{candidate.source}\t{score}"
        )


if __name__ == "__main__":
    main()
