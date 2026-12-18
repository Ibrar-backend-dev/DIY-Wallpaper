"""Business logic: cached feed bytes, app config values, dashboard counts."""
import gzip
import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .db import (
    CACHE_STATE_KEY,
    CacheState,
    FEEDS,
    INLINE_FEED_KEYS,
    URL_FEED_KEYS,
    AppConfig,
    Wallpaper,
)
from .serialize import build_feed

_cache: dict[str, tuple[int, bytes, bytes, str]] = {}


def _feed_data_version(session: Session) -> int:
    version = session.scalar(select(CacheState.version).where(CacheState.key == CACHE_STATE_KEY))
    if version is None:
        raise RuntimeError("Shared feed cache state is missing; apply the database migrations.")
    return version


def _pack(payload) -> tuple[bytes, bytes, str]:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return body, gzip.compress(body, 6), '"' + hashlib.md5(body).hexdigest() + '"'


def feed_bytes(session: Session, name: str) -> tuple[bytes, bytes, str]:
    """(json, gzipped json, etag) for a feed; rebuilt only after data changed."""
    version = _feed_data_version(session)
    hit = _cache.get(name)
    if hit and hit[0] == version:
        return hit[1], hit[2], hit[3]
    body, gz, etag = _pack(build_feed(session, name))
    _cache[name] = (version, body, gz, etag)
    return body, gz, etag


def _typed(row: AppConfig):
    value = row.value or ""
    if row.value_type == "bool":
        return value.strip().lower() in ("1", "true", "yes", "on")
    if row.value_type == "long":
        try:
            return int(float(value))
        except ValueError:
            return 0
    if row.value_type == "json":
        try:
            return json.loads(value) if value.strip() else None
        except json.JSONDecodeError:
            return None
    return value


def app_config(session: Session) -> dict:
    """All config values the app reads. Blank feed-URL keys point at this backend's feeds;
    charging/touch values come from their tables."""
    out = {row.key: _typed(row) for row in session.scalars(select(AppConfig).order_by(AppConfig.key))}
    for key, feed in URL_FEED_KEYS.items():
        if not out.get(key):
            out[key] = config.feed_url(feed)
    for key, feed in INLINE_FEED_KEYS.items():
        out[key] = build_feed(session, feed)
    return out


def config_bytes(session: Session) -> tuple[bytes, bytes, str]:
    version = _feed_data_version(session)
    hit = _cache.get("__config__")
    if hit and hit[0] == version:
        return hit[1], hit[2], hit[3]
    body, gz, etag = _pack(app_config(session))
    _cache["__config__"] = (version, body, gz, etag)
    return body, gz, etag


def counts(session: Session) -> list[tuple[str, int]]:
    rows = [(name, session.scalar(select(func.count()).select_from(model)) or 0) for name, (model, _k) in FEEDS.items()]
    rows.insert(1, ("wallpaper items", session.scalar(select(func.count()).select_from(Wallpaper)) or 0))
    rows.append(("config values", session.scalar(select(func.count()).select_from(AppConfig)) or 0))
    return rows
