from pathlib import Path

import pytest

from app.alias_store import AliasStore, normalize_alias
from app.models import ParsedMedia


ALIASES = {
    "Kusuriya no Hitorigoto S2": {
        "animeNo": 1234,
        "titles": ["약사의 혼잣말 2기", "薬屋のひとりごと 第2期"],
    },
    "Simple Show": "간단한 작품",
}


def test_normalize_alias_ignores_case_width_spacing_and_punctuation() -> None:
    assert normalize_alias("Ｋｕｓｕｒｉｙａ-no Hitorigoto!") == normalize_alias(
        "kusuriya no hitorigoto"
    )


def test_lookup_returns_titles_and_anime_number() -> None:
    store = AliasStore(ALIASES)

    entry = store.lookup("kusuriya-no_hitorigoto s2")

    assert entry is not None
    assert entry.anime_no == 1234
    assert entry.titles == ("약사의 혼잣말 2기", "薬屋のひとりごと 第2期")
    assert store.get_anime_no("Kusuriya no Hitorigoto S2") == 1234


def test_store_accepts_full_metadata_config_mapping() -> None:
    store = AliasStore({"metadata": {"aliases": ALIASES}})

    assert store.get_titles("simple show") == ["간단한 작품"]


@pytest.mark.asyncio
async def test_alias_store_is_a_metadata_provider() -> None:
    store = AliasStore(ALIASES)
    media = ParsedMedia(
        path=Path("episode.mkv"),
        release_title="Kusuriya no Hitorigoto S2",
        episode="1",
    )

    candidates = await store.resolve(media)

    assert [candidate.source for candidate in candidates] == [
        "local_alias",
        "local_alias",
    ]
    assert candidates[0].external_id == "1234"
    assert candidates[0].score == 100.0


def test_invalid_anime_number_degrades_to_title_only_alias() -> None:
    store = AliasStore(
        {"Show": {"animeNo": "not-a-number", "titles": ["작품"]}}
    )

    assert store.get_anime_no("Show") is None
    assert store.candidates("Show")[0].external_id is None
