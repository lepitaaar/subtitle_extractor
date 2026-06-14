import json
from pathlib import Path

import httpx
import pytest

from app.alias_store import AliasStore
from app.metadata_resolver import MetadataResolver
from app.models import MetadataCandidate, ParsedMedia
from app.providers.anilist import AniListProvider
from app.providers.local_metadata import LocalMetadataProvider


def media(path: Path, title: str = "Release Title") -> ParsedMedia:
    return ParsedMedia(path=path, release_title=title, episode="1", season="2")


class StaticProvider:
    async def resolve(self, parsed_media: ParsedMedia) -> list[MetadataCandidate]:
        return [
            MetadataCandidate(
                title="Shared Title",
                title_type="english",
                source="static",
                score=80,
            ),
            MetadataCandidate(
                title="Provider Title",
                title_type="native",
                source="static",
                score=90,
            ),
        ]


class FailingProvider:
    async def resolve(self, parsed_media: ParsedMedia) -> list[MetadataCandidate]:
        raise RuntimeError("provider unavailable")


@pytest.mark.asyncio
async def test_resolver_orders_alias_provider_and_filename_fallback(tmp_path: Path) -> None:
    aliases = {
        "Release Title": {
            "animeNo": 42,
            "titles": ["Shared Title", "Alias Title"],
        }
    }
    resolver = MetadataResolver(
        AliasStore(aliases),
        providers=[FailingProvider(), StaticProvider()],
    )

    candidates = await resolver.resolve(media(tmp_path / "episode.mkv"))

    assert [candidate.title for candidate in candidates] == [
        "Shared Title",
        "Alias Title",
        "Provider Title",
        "Release Title",
    ]
    assert candidates[0].source == "local_alias"
    assert resolver.alias_anime_no("release-title") == 42


@pytest.mark.asyncio
async def test_local_metadata_reads_nfo_and_json_sidecars(tmp_path: Path) -> None:
    video = tmp_path / "episode.mkv"
    video.touch()
    video.with_suffix(".nfo").write_text(
        """
        <episodedetails>
          <title>Episode title</title>
          <showtitle>Series title</showtitle>
          <originaltitle>原題</originaltitle>
          <year>2025</year>
          <season>2</season>
          <uniqueid type="anilist">99</uniqueid>
        </episodedetails>
        """,
        encoding="utf-8",
    )
    (tmp_path / "metadata.json").write_text(
        json.dumps(
            {
                "Name": "JSON Series",
                "OriginalTitle": "JSON 原題",
                "ProductionYear": 2024,
                "ProviderIds": {"AniList": "100"},
            }
        ),
        encoding="utf-8",
    )

    candidates = await LocalMetadataProvider().resolve(media(video))

    by_title = {candidate.title: candidate for candidate in candidates}
    assert by_title["Series title"].year == 2025
    assert by_title["Series title"].external_id == "99"
    assert by_title["JSON Series"].year == 2024
    assert by_title["JSON Series"].external_id == "100"


@pytest.mark.asyncio
async def test_local_metadata_ignores_malformed_sidecar(tmp_path: Path) -> None:
    video = tmp_path / "episode.mkv"
    video.touch()
    video.with_suffix(".json").write_text("{broken", encoding="utf-8")

    assert await LocalMetadataProvider().resolve(media(video)) == []


@pytest.mark.asyncio
async def test_anilist_provider_parses_titles_without_real_network(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://graphql.anilist.co")
        return httpx.Response(
            200,
            json={
                "data": {
                    "Page": {
                        "media": [
                            {
                                "id": 99,
                                "season": "SPRING",
                                "seasonYear": 2025,
                                "title": {
                                    "romaji": "Romaji Title",
                                    "english": "English Title",
                                    "native": "原題",
                                },
                            }
                        ]
                    }
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        candidates = await AniListProvider(client=client).resolve(
            media(tmp_path / "episode.mkv")
        )

    assert [candidate.title_type for candidate in candidates] == [
        "romaji",
        "english",
        "native",
    ]
    assert candidates[0].external_id == "99"
    assert candidates[0].year == 2025


@pytest.mark.asyncio
async def test_anilist_provider_degrades_gracefully_on_bad_payload(
    tmp_path: Path,
) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errors": [{"message": "rate limited"}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = AniListProvider(client=client)
        assert await provider.resolve(media(tmp_path / "episode.mkv")) == []
