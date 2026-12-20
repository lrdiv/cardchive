"""archive.org client for live-music (etree) recordings, by artist."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import requests

BASE = "https://archive.org"
COLLECTION = "etree"  # the Live Music Archive
USER_AGENT = "cardchive/0.1 (unofficial archive.org live-music player for CardputerZero; +https://github.com/lrdiv/cardchive)"
FIELDS = ["identifier", "date", "venue", "coverage", "avg_rating",
          "num_reviews", "source", "title", "downloads", "creator"]
TIMEOUT = 20
PAGE_ROWS = 1000
MAX_PAGES = 15  # up to 15,000 recordings per artist (the Dead have ~14,000)

# Abbreviations people search by, mapped to the name archive.org credits.
# Keys are lowercase; matched against the whole search text.
ARTIST_ALIASES = {
    "sts9": "Sound Tribe Sector 9",
    "dso": "Dark Star Orchestra",
    "gd": "Grateful Dead",
    "abb": "Allman Brothers Band",
    "umphreys": "Umphrey's McGee",
    "um": "Umphrey's McGee",
    "bts": "Built to Spill",
}


@dataclass
class Recording:
    identifier: str
    date: str  # YYYY-MM-DD
    venue: str = ""
    location: str = ""
    avg_rating: float = 0.0
    num_reviews: int = 0
    source: str = ""
    downloads: int = 0


@dataclass
class Artist:
    name: str
    count: int  # recordings (not distinct shows)


@dataclass
class Track:
    number: int
    title: str
    length: float  # seconds
    url: str


# Items with a completely unknown date are filed as e.g. "gd1977-00-00..." and
# archive.org normalizes their `date` to January 1st. They can't be placed in
# any month, so listing them would invent a phantom January show. (Items with
# only the day unknown, e.g. "gd1970-07-00...", are kept; see group_shows.)
_PLACEHOLDER_DATE = re.compile(r"\d{2,4}-00-00(?!\d)")


def _first(v: Any) -> Any:
    """archive.org sometimes returns lists for multi-valued fields."""
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _num(v: Any, cast=float, default=0):
    try:
        return cast(_first(v))
    except (TypeError, ValueError):
        return default


def parse_search(payload: Dict[str, Any]) -> List[Recording]:
    out: List[Recording] = []
    for d in payload.get("response", {}).get("docs", []):
        ident = _first(d.get("identifier"))
        date = str(_first(d.get("date")) or "")[:10]
        if not ident or not re.match(r"\d{4}-\d{2}-\d{2}$", date):
            continue
        if _PLACEHOLDER_DATE.search(ident):
            continue
        out.append(Recording(
            identifier=ident,
            date=date,
            venue=str(_first(d.get("venue")) or ""),
            location=str(_first(d.get("coverage")) or ""),
            avg_rating=_num(d.get("avg_rating"), float, 0.0),
            num_reviews=_num(d.get("num_reviews"), int, 0),
            source=str(_first(d.get("source")) or ""),
            downloads=_num(d.get("downloads"), int, 0),
        ))
    return out


def _parse_length(v: Any) -> float:
    s = str(_first(v) or "")
    if ":" in s:
        secs = 0.0
        for part in s.split(":"):
            secs = secs * 60 + _num(part, float, 0.0)
        return secs
    return _num(s, float, 0.0)


# Disc (or set) and track number in names like "gd77-05-08eaton-d1t01.mp3".
_DISC_TRACK = re.compile(r"[ds](\d+)t(\d+)", re.I)


def parse_tracks(payload: Dict[str, Any], identifier: str) -> List[Track]:
    """Build the track list from an item's MP3 derivatives.

    Some items carry two copies of each song (``d1t02.mp3`` and
    ``d1t02_vbr.mp3``), one whose title is escaped (``Franklin\\'s``, ``\\>`` or
    ``&#39;``) and one clean. Titles are unescaped, and copies with the same
    track number and title are collapsed into one.
    """
    files = [f for f in payload.get("files", []) if f.get("format") == "VBR MP3"]
    marks = [_DISC_TRACK.search(f["name"]) for f in files]
    # Only order by disc if every file says which one it is on.
    by_disc = all(marks)
    by_key: Dict[Any, Track] = {}
    for i, (f, mark) in enumerate(zip(files, marks)):
        name = f["name"]
        title = html.unescape(str(_first(f.get("title")) or name))
        title = re.sub(r"\\(.)", r"\1", title).strip()
        disc = int(mark.group(1)) if by_disc else 0
        number = _num(f.get("track"), int, int(mark.group(2)) if mark else i + 1)
        key = (disc, number, title.casefold())
        if key in by_key:
            continue
        by_key[key] = Track(
            number=number,
            title=title,
            length=_parse_length(f.get("length")),
            url=f"{BASE}/download/{identifier}/{requests.utils.quote(name)}",
        )
    tracks = [by_key[k] for k in sorted(by_key, key=lambda k: k[:2])]
    if len({t.number for t in tracks}) < len({k[:2] for k in by_key}):
        for n, track in enumerate(tracks, 1):  # numbering restarted on each disc
            track.number = n
    return tracks


def _lucene(text: str) -> str:
    """Escape the characters that are special in a Lucene query string."""
    return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", text)


class ArchiveClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", USER_AGENT)

    def _get_json(self, url: str, params: Optional[dict] = None) -> Dict[str, Any]:
        r = self.session.get(url, params=params, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    def _search(self, query: str, fields: List[str], sort: str,
                rows: int, page: int) -> Dict[str, Any]:
        params = [("q", query), ("sort[]", sort), ("rows", rows),
                  ("page", page), ("output", "json")]
        params += [("fl[]", f) for f in fields]
        payload = self._get_json(f"{BASE}/advancedsearch.php", params)
        if "response" not in payload:  # an error reply, not an empty result
            raise ValueError("archive.org search failed")
        return payload

    def _creators(self, query: str, rows: int) -> List[Artist]:
        """Count the ``creator`` values of the top-downloaded matches of ``query``.

        archive.org's search API has no facet endpoint, so counts come from a
        sample of recordings and are approximate. Most-recorded first.
        """
        payload = self._search(query, ["creator"], "downloads desc", rows, 1)
        counts: Dict[str, int] = {}
        for d in payload["response"].get("docs", []):
            name = str(_first(d.get("creator")) or "").strip()
            if name:
                counts[name] = counts.get(name, 0) + 1
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].casefold()))
        return [Artist(n, c) for n, c in ranked]

    def search_artists(self, text: str, limit: int = 200) -> List[Artist]:
        """Artists matching ``text``, most-recorded first."""
        text = text.strip()
        if not text:
            return []
        text = ARTIST_ALIASES.get(" ".join(text.split()).casefold(), text)
        terms = " AND ".join(_lucene(t) for t in text.split())
        return self._creators(
            f"collection:{COLLECTION} AND creator:({terms}*)", limit)

    def popular_artists(self, rows: int = 1000) -> List[Artist]:
        """Artists behind the most-downloaded recordings, most-recorded first."""
        return self._creators(f"collection:{COLLECTION}", rows)

    def artists_starting_with(self, letter: str, rows: int = 1000) -> List[Artist]:
        """Artists whose name starts with ``letter`` (A-Z), or a digit for ``#``,
        in alphabetical order."""
        if letter == "#":
            prefixes = " OR ".join(f"{d}*" for d in "0123456789")
        elif len(letter) == 1 and letter.isalpha():
            prefixes = f"{_lucene(letter)}*"
        else:
            return []
        found = self._creators(
            f"collection:{COLLECTION} AND creator:({prefixes})", rows)
        # Lucene matches any word in the name ("The Grateful Dead" for G*);
        # keep names that really begin with the letter.
        def starts(name: str) -> bool:
            c = name[:1]
            return c.isdigit() if letter == "#" else c.casefold() == letter.casefold()
        return sorted((a for a in found if starts(a.name)),
                      key=lambda a: a.name.casefold())

    def search_artist(self, name: str) -> List[Recording]:
        """Every dated recording for one artist (paged, oldest first)."""
        q = f'collection:{COLLECTION} AND creator:"{_lucene(name)}"'
        out: List[Recording] = []
        for page in range(1, MAX_PAGES + 1):
            payload = self._search(q, FIELDS, "date asc", PAGE_ROWS, page)
            docs = payload["response"].get("docs", [])
            # The phrase query also matches "Dead Phish Orchestra" for "Phish";
            # keep only recordings credited to exactly this artist.
            want = name.casefold()
            payload["response"]["docs"] = [
                d for d in docs
                if str(_first(d.get("creator")) or "").strip().casefold() == want]
            out.extend(parse_search(payload))
            if len(docs) < PAGE_ROWS:
                break
        return out

    def tracks(self, identifier: str) -> List[Track]:
        payload = self._get_json(f"{BASE}/metadata/{identifier}")
        return parse_tracks(payload, identifier)
