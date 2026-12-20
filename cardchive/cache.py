"""Tiny on-disk JSON cache for artist listings and small settings (not audio)."""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, List, Optional

from .archive import Artist, ArchiveClient, Recording


def default_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return Path(base) / "cardchive"


class JsonCache:
    def __init__(self, root: Optional[Path] = None, ttl: float = 7 * 86400):
        self.root = Path(root) if root else default_dir()
        self.ttl = ttl

    def _path(self, key: str) -> Path:
        return self.root / f"{key}.json"

    def get(self, key: str, allow_stale: bool = False) -> Optional[Any]:
        p = self._path(key)
        try:
            if not allow_stale and time.time() - p.stat().st_mtime > self.ttl:
                return None
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return None

    def set(self, key: str, value: Any) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            # Write then rename, so a power cut can't leave half a file.
            fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(value, f)
                os.replace(tmp, self._path(key))
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        except OSError:
            pass  # cache is best-effort


def _records(data: Any) -> Optional[List[Recording]]:
    """Cached data as recordings; None if missing, empty or the wrong shape."""
    try:
        return [Recording(**d) for d in data] or None
    except TypeError:
        return None


def artist_key(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "artist"
    return f"artist-{slug}"


def load_artist(client: ArchiveClient, cache: JsonCache, name: str) -> List[Recording]:
    key = artist_key(name)
    hit = _records(cache.get(key))
    if hit is not None:
        return hit
    try:
        recs = client.search_artist(name)
    except Exception:
        stale = _records(cache.get(key, allow_stale=True))  # offline: any data beats none
        if stale is not None:
            return stale
        raise
    if recs:
        cache.set(key, [asdict(r) for r in recs])
    return recs


def load_popular(client: ArchiveClient, cache: JsonCache) -> List[Artist]:
    """The popular-artists list, cached like an artist listing."""
    def read(allow_stale: bool) -> Optional[List[Artist]]:
        data = cache.get("popular-artists", allow_stale=allow_stale)
        try:
            return [Artist(n, c) for n, c in data] or None
        except (TypeError, ValueError):
            return None
    hit = read(False)
    if hit is not None:
        return hit
    try:
        found = client.popular_artists()
    except Exception:
        stale = read(True)
        if stale is not None:
            return stale
        raise
    if found:
        cache.set("popular-artists", [[a.name, a.count] for a in found])
    return found


# -- saved and recent artists (never expire) -------------------------------
RECENT_MAX = 8


def _names(cache: JsonCache, key: str) -> List[str]:
    data = cache.get(key, allow_stale=True)
    if isinstance(data, list):
        return [n for n in data if isinstance(n, str)]
    return []


def saved_artists(cache: JsonCache) -> List[str]:
    return _names(cache, "saved-artists")


def recent_artists(cache: JsonCache) -> List[str]:
    return _names(cache, "recent-artists")


def toggle_saved(cache: JsonCache, name: str) -> bool:
    """Add or remove ``name`` from the saved list; True if it is now saved."""
    names = saved_artists(cache)
    if name in names:
        names.remove(name)
    else:
        names.append(name)
    cache.set("saved-artists", names)
    return name in names


def add_recent(cache: JsonCache, name: str) -> None:
    names = [n for n in recent_artists(cache) if n != name]
    cache.set("recent-artists", ([name] + names)[:RECENT_MAX])
