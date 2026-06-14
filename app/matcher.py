from __future__ import annotations

from dataclasses import replace
from decimal import Decimal, InvalidOperation
import re
import unicodedata
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

try:
    from rapidfuzz.fuzz import WRatio as _weighted_ratio
except ImportError:  # pragma: no cover - dependency is declared by the project
    from difflib import SequenceMatcher

    def _weighted_ratio(left: str, right: str) -> float:
        return SequenceMatcher(None, left, right).ratio() * 100

if TYPE_CHECKING:
    from app.models import AnimeCandidate


class _Candidate(Protocol):
    subject: str
    original_subject: str | None
    score: float | None


CandidateT = TypeVar("CandidateT", bound=_Candidate)
_TITLE_SEPARATORS = re.compile(r"[\W_]+", re.UNICODE)
_EPISODE_LABEL = re.compile(
    r"^(?:(?:episode|ep|e)\s*)?([+-]?\d+(?:\.\d+)?)\s*(?:화)?$",
    re.IGNORECASE,
)


def normalize_title(title: str) -> str:
    if not isinstance(title, str):
        raise TypeError("title must be a string")
    normalized = unicodedata.normalize("NFKC", title).casefold()
    normalized = re.sub(r"(?<=\d)期\b", "기", normalized)
    normalized = re.sub(r"\bseason\s*(\d+)\b", r"\1기", normalized)
    return " ".join(_TITLE_SEPARATORS.sub(" ", normalized).split())


def score_title(query: str, candidate: str) -> float:
    normalized_query = normalize_title(query)
    normalized_candidate = normalize_title(candidate)
    if not normalized_query or not normalized_candidate:
        return 0.0
    if normalized_query == normalized_candidate:
        return 100.0
    return float(_weighted_ratio(normalized_query, normalized_candidate))


def pick_best_candidate(
    query: str,
    candidates: list[CandidateT],
    threshold: int,
) -> CandidateT | None:
    if not 0 <= threshold <= 100:
        raise ValueError("threshold must be between 0 and 100")

    best: CandidateT | None = None
    best_score = -1.0
    for candidate in candidates:
        scores = [score_title(query, candidate.subject)]
        if candidate.original_subject:
            scores.append(score_title(query, candidate.original_subject))
        candidate_score = max(scores)
        if candidate_score > best_score:
            best = candidate
            best_score = candidate_score

    if best is None or best_score < threshold:
        return None

    # Shared models are dataclasses in the implementation plan. Preserve custom
    # candidate types if they are not replaceable.
    try:
        return replace(best, score=best_score)
    except (TypeError, ValueError):
        return best


def normalize_episode(value: str | int | float | Decimal) -> str:
    if isinstance(value, bool):
        raise TypeError("episode must be a string or number")
    raw = unicodedata.normalize("NFKC", str(value)).strip()
    match = _EPISODE_LABEL.fullmatch(raw)
    if not match:
        return raw.casefold()

    try:
        number = Decimal(match.group(1))
    except InvalidOperation:
        return raw.casefold()
    if not number.is_finite():
        return raw.casefold()

    normalized = format(number.normalize(), "f")
    return "0" if normalized in {"-0", "+0"} else normalized


def find_caption_for_episode(
    episode: str | int | float | Decimal,
    captions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    target = normalize_episode(episode)
    for caption in captions:
        if not isinstance(caption, dict) or "episode" not in caption:
            continue
        value = caption["episode"]
        if value is None:
            continue
        if normalize_episode(value) == target:
            return caption
    return None
