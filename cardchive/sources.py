"""Group recordings into shows, pick the best source, and plan browsing."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List

from .archive import Recording

# Higher is better. Soundboards first, then matrix mixes, then audience tapes.
KIND_RANK = {"sbd": 3, "matrix": 2, "unknown": 1, "aud": 0}
# Low-quality derivatives we never want as the default pick.
MIN_REVIEWS = 3  # a rating needs this many reviews to count
_BAD = re.compile(r"\b(dts|tuning|outtakes?|alternative|alt)\b", re.I)


@dataclass
class Show:
    date: str
    venue: str
    location: str
    best: Recording
    alternates: List[Recording]

    @property
    def year(self) -> int:
        return int(self.date[:4])

    @property
    def rating(self) -> float:
        """Average rating of the best recording; 0 until it has enough reviews."""
        r = self.best
        return r.avg_rating if r.num_reviews >= MIN_REVIEWS else 0.0

    @property
    def place(self) -> str:
        return self.venue or self.location or "?"


def classify(rec: Recording) -> str:
    ident = rec.identifier.lower()
    src = rec.source.lower()
    # Identifier tokens are the most reliable signal; the free-text
    # source field is messy.
    tokens = set(re.split(r"[^a-z0-9]+", ident))
    if tokens & {"mtx", "matrix"}:
        return "matrix"
    if tokens & {"sbd", "soundboard"}:
        return "sbd"
    if tokens & {"aud", "audience"}:
        return "aud"
    if re.search(r"\b(matrix|mtx)\b", src):
        return "matrix"
    if re.search(r"\b(sbd|soundboard)\b", src):
        return "sbd"
    if re.search(r"\b(aud|audience)\b", src):
        return "aud"
    return "unknown"


def score(rec: Recording):
    """Sort key: higher is better."""
    penalty = 1 if _BAD.search(rec.identifier) else 0
    # Rating only counts with enough reviews to mean something.
    rating = rec.avg_rating if rec.num_reviews >= MIN_REVIEWS else 0.0
    return (-penalty, KIND_RANK[classify(rec)], rating, rec.num_reviews)


def pick_best(recs: List[Recording]) -> Recording:
    return max(recs, key=score)


def group_shows(recs: List[Recording]) -> List[Show]:
    by_date: Dict[str, List[Recording]] = {}
    for r in recs:
        by_date.setdefault(r.date, []).append(r)
    shows = []
    for date in sorted(by_date):
        group = sorted(by_date[date], key=score, reverse=True)
        best = group[0]
        venue = next((r.venue for r in group if r.venue and r.venue != "Various"), best.venue)
        location = next((r.location for r in group if r.location), "")
        shows.append(Show(date, venue, location, best, group[1:]))
    return shows


# -- browse helpers ----------------------------------------------------------
FLAT_MAX = 30         # an artist with this many shows or fewer: one flat list
YEAR_FLAT_MAX = 40    # a year with this many shows or fewer: skip the months


def show_score(show: Show):
    """Sort key for "top rated": rating, then reviews, then downloads."""
    b = show.best
    return (show.rating, b.num_reviews, b.downloads)


def top_rated(shows: List[Show], n: int = 100) -> List[Show]:
    rated = [s for s in shows if s.rating > 0]
    return sorted(rated, key=show_score, reverse=True)[:n]


def on_this_day(shows: List[Show], month: int, day: int) -> List[Show]:
    key = f"{month:02d}-{day:02d}"
    return sorted((s for s in shows if s.date[5:] == key), key=lambda s: s.date)


def by_year(shows: List[Show]) -> Dict[int, List[Show]]:
    out: Dict[int, List[Show]] = {}
    for s in shows:
        out.setdefault(s.year, []).append(s)
    return out


def by_venue(shows: List[Show]) -> List[tuple]:
    """[(venue, [Show, ...])], busiest venue first."""
    out: Dict[str, List[Show]] = {}
    for s in shows:
        out.setdefault(s.place, []).append(s)
    return sorted(out.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))


def filter_shows(shows: List[Show], text: str) -> List[Show]:
    """Shows whose date, venue or place contain every word in ``text``."""
    words = text.casefold().split()
    if not words:
        return list(shows)
    def hay(s: Show) -> str:
        return f"{s.date} {s.venue} {s.location}".casefold()
    return [s for s in shows if all(w in hay(s) for w in words)]


def pick_random(shows: List[Show], rng=None) -> "Show | None":
    """A random show, weighted toward the better-rated half when there is a choice."""
    import random
    rng = rng or random
    if not shows:
        return None
    good = [s for s in shows if s.rating >= 4.0] or shows
    return rng.choice(good)
