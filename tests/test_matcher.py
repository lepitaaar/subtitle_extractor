from __future__ import annotations

from dataclasses import dataclass

import pytest

from app.matcher import (
    find_caption_for_episode,
    normalize_episode,
    normalize_title,
    pick_best_candidate,
    score_title,
)


@dataclass(frozen=True)
class Candidate:
    anime_no: int
    subject: str
    original_subject: str | None
    source: str = "test"
    score: float | None = None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Kono_Subarashii!  ", "kono subarashii"),
        ("ＡＢＣ：２期", "abc 2기"),
        ("여친, 빌리겠습니다", "여친 빌리겠습니다"),
    ],
)
def test_normalize_title(raw: str, expected: str) -> None:
    assert normalize_title(raw) == expected


def test_score_title_handles_exact_normalized_match() -> None:
    assert score_title("Title: Season 2", "title season 2") == 100.0
    assert score_title("", "title") == 0.0


def test_pick_best_candidate_scores_subject_and_original_subject() -> None:
    candidates = [
        Candidate(1, "전혀 다른 제목", "Different"),
        Candidate(2, "약사의 혼잣말 2기", "Kusuriya no Hitorigoto Season 2"),
    ]

    selected = pick_best_candidate(
        "Kusuriya no Hitorigoto Season 2",
        candidates,
        threshold=80,
    )

    assert selected is not None
    assert selected.anime_no == 2
    assert selected.score == 100.0


def test_pick_best_candidate_respects_threshold_and_stable_ties() -> None:
    first = Candidate(1, "same", None)
    second = Candidate(2, "same", None)
    assert pick_best_candidate("same", [first, second], 100).anime_no == 1
    assert pick_best_candidate("unrelated", [first], 90) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("01", "1"),
        ("EP 001.50", "1.5"),
        ("Ｅ１２", "12"),
        ("12화", "12"),
        (12.0, "12"),
        ("OVA", "ova"),
    ],
)
def test_normalize_episode(raw, expected: str) -> None:
    assert normalize_episode(raw) == expected


def test_find_caption_for_episode_matches_numeric_variants() -> None:
    captions = [
        {"episode": None, "name": "invalid"},
        {"episode": "01.5", "name": "decimal"},
        {"episode": "2", "name": "second"},
    ]
    assert find_caption_for_episode("EP 1.50", captions) == captions[1]
    assert find_caption_for_episode("3", captions) is None


def test_find_caption_skips_malformed_entries() -> None:
    captions = [{"name": "missing"}, "bad", {"episode": "01"}]
    assert find_caption_for_episode("1", captions) == {"episode": "01"}


def test_invalid_threshold_is_rejected() -> None:
    with pytest.raises(ValueError, match="threshold"):
        pick_best_candidate("title", [], 101)
