from app.subtitle_selector import normalize_episode, select_subtitle


def test_selects_exact_episode_before_preferred_maker() -> None:
    captions = [
        {
            "episode": "2",
            "name": "preferred",
            "website": "https://example.com/wrong",
            "updDt": "2026-01-03T00:00:00Z",
        },
        {
            "episode": "01.0",
            "name": "other",
            "website": "https://example.com/exact",
            "updDt": "2026-01-01T00:00:00Z",
        },
    ]

    selected = select_subtitle(
        captions, "1", preferred_makers=["preferred"]
    )

    assert selected == captions[1]


def test_filters_blocked_and_empty_websites_then_uses_latest() -> None:
    captions = [
        {
            "episode": "1",
            "name": "blocked",
            "website": "https://example.com/blocked",
            "updDt": "2026-01-04T00:00:00Z",
        },
        {"episode": "1", "name": "maker", "website": "", "updDt": "2026-01-05"},
        {
            "episode": "1",
            "name": "maker",
            "website": "https://example.com/old",
            "updDt": "2026-01-01T00:00:00Z",
        },
        {
            "episode": "1",
            "name": "maker",
            "website": "https://example.com/new",
            "updDt": "2026-01-02T00:00:00Z",
        },
    ]

    selected = select_subtitle(captions, "1", blocked_makers=["blocked"])

    assert selected == captions[3]
    assert normalize_episode("01.50") == "1.5"


def test_selection_is_deterministic_for_equal_rank() -> None:
    captions = [
        {"episode": "1", "name": "B", "website": "https://b", "updDt": None},
        {"episode": "1", "name": "A", "website": "https://a", "updDt": None},
    ]

    assert select_subtitle(captions, "1") == captions[1]
