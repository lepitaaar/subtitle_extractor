from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping


def normalize_episode(value: object) -> str:
    text = str(value).strip()
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        return text.casefold()
    if not number.is_finite():
        return text.casefold()
    normalized = format(number.normalize(), "f")
    return normalized.rstrip("0").rstrip(".") if "." in normalized else normalized


def select_subtitle(
    captions: Iterable[Mapping[str, Any]],
    episode: str,
    *,
    preferred_makers: Iterable[str] = (),
    blocked_makers: Iterable[str] = (),
) -> Mapping[str, Any] | None:
    """Select a caption deterministically according to configured maker rules."""
    preferred = {
        maker.strip().casefold(): index
        for index, maker in enumerate(preferred_makers)
        if maker.strip()
    }
    blocked = {
        maker.strip().casefold() for maker in blocked_makers if maker.strip()
    }
    wanted_episode = normalize_episode(episode)
    ranked: list[tuple[tuple[object, ...], Mapping[str, Any]]] = []

    for caption in captions:
        website = str(caption.get("website") or "").strip()
        maker = str(caption.get("name") or "").strip()
        if not website or maker.casefold() in blocked:
            continue

        exact = normalize_episode(caption.get("episode", "")) == wanted_episode
        preferred_rank = preferred.get(maker.casefold())
        rank = (
            0 if exact else 1,
            0 if preferred_rank is not None else 1,
            preferred_rank if preferred_rank is not None else len(preferred),
            -_timestamp(caption.get("updDt")),
            maker.casefold(),
            website,
        )
        ranked.append((rank, caption))

    return min(ranked, key=lambda item: item[0])[1] if ranked else None


def select_caption(
    captions: Iterable[Mapping[str, Any]],
    episode: str,
    *,
    preferred_makers: Iterable[str] = (),
    blocked_makers: Iterable[str] = (),
) -> Mapping[str, Any] | None:
    return select_subtitle(
        captions,
        episode,
        preferred_makers=preferred_makers,
        blocked_makers=blocked_makers,
    )


def _timestamp(value: object) -> float:
    if not value:
        return float("-inf")
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return float("-inf")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()
