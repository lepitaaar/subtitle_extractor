from pathlib import Path

import pytest

from app.config import AppConfig, DatabaseConfig, MetadataConfig
from app.models import MetadataCandidate, ParsedMedia, SubtitleCandidate
from app.service import MatchError, SubtitleService, _subtitle_candidate_rank


class FakeAnissia:
    closed = False

    async def autocorrect(self, query: str):
        return [(3421, "여친, 빌리겠습니다 5기")]

    async def search_all_pages(self, query: str):
        return []

    async def get_detail(self, anime_no: int):
        return {
            "animeNo": anime_no,
            "subject": "여친, 빌리겠습니다 5기",
            "originalSubject": "彼女、お借りします 第5期",
        }

    async def get_captions(self, anime_no: int):
        return [
            {
                "episode": "1",
                "name": "maker",
                "website": "https://example.com/post",
                "updDt": "2026-01-01T00:00:00Z",
            }
        ]

    async def get_all_schedules(self):
        return []

    async def aclose(self):
        self.closed = True


class FakeResolver:
    async def resolve(self, media: ParsedMedia):
        return [
            MetadataCandidate(
                title="여친, 빌리겠습니다 5기",
                title_type="korean",
                source="test",
                score=100,
            )
        ]


class FakeExtractor:
    async def extract(self, url: str):
        return [
            SubtitleCandidate(
                url="https://example.com/subtitle.srt",
                filename="subtitle.srt",
                source_page=url,
            )
        ]


class FakeDownloader:
    async def download(self, candidate, video_path, **kwargs):
        result = Path(video_path).with_suffix(".ko.srt")
        result.write_text("subtitle", encoding="utf-8")
        return result


@pytest.fixture
def config(tmp_path: Path) -> AppConfig:
    return AppConfig(
        metadata=MetadataConfig(providers=(), anilist_enabled=False),
        database=DatabaseConfig(tmp_path / "database.sqlite"),
    )


@pytest.mark.asyncio
async def test_match_complete_flow(config: AppConfig, tmp_path: Path) -> None:
    service = SubtitleService(
        config,
        anissia=FakeAnissia(),
        resolver=FakeResolver(),
    )
    result = await service.match(tmp_path / "[SubsPlease] Kanokari - 01.mkv")
    assert result.anime.anime_no == 3421
    assert result.caption["name"] == "maker"
    assert result.media.episode == "1"


@pytest.mark.asyncio
async def test_download_runs_extractor_and_writes_subtitle(
    config: AppConfig, tmp_path: Path
) -> None:
    video = tmp_path / "[SubsPlease] Kanokari - 01.mkv"
    video.write_bytes(b"video")
    extractor = FakeExtractor()
    service = SubtitleService(
        config,
        anissia=FakeAnissia(),
        resolver=FakeResolver(),
        downloader=FakeDownloader(),
        extractor_factory=lambda *args, **kwargs: extractor,
    )

    result = await service.download(video)

    assert result.subtitle_path == video.with_suffix(".ko.srt")
    assert result.subtitle_path.read_text(encoding="utf-8") == "subtitle"
    assert service.database.was_successful(video)


@pytest.mark.asyncio
async def test_match_rejects_missing_episode(config: AppConfig, tmp_path: Path) -> None:
    service = SubtitleService(
        config,
        anissia=FakeAnissia(),
        resolver=FakeResolver(),
    )
    with pytest.raises(MatchError, match="회차"):
        await service.match(tmp_path / "Kanokari.mkv")


def test_subtitle_candidate_rank_prefers_episode_and_deprioritizes_fonts() -> None:
    candidates = [
        SubtitleCandidate("https://drive/1", "폰트", "https://page"),
        SubtitleCandidate("https://drive/2", "1 ~ 10화", "https://page"),
        SubtitleCandidate("https://drive/3", "11화", "https://page"),
    ]

    ranked = sorted(
        candidates,
        key=lambda candidate: _subtitle_candidate_rank(candidate, "11"),
    )

    assert ranked[0].filename == "11화"
    assert ranked[-1].filename == "폰트"


def test_subtitle_candidate_rank_preserves_page_order_for_ties() -> None:
    candidates = [
        SubtitleCandidate("https://drive/69", "absolute episode 69", "https://page"),
        SubtitleCandidate("https://drive/68", "absolute episode 68", "https://page"),
        SubtitleCandidate("https://drive/67", "absolute episode 67", "https://page"),
    ]

    ranked = sorted(
        candidates,
        key=lambda candidate: _subtitle_candidate_rank(candidate, "9"),
    )

    assert ranked == candidates
