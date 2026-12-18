"""Seed the database from the current live feeds.

Usage:
  python seed.py              # seed only when the database is empty
  python seed.py --reseed     # wipe content tables and seed again
  python seed.py --offline    # use cached files in seed_data/live/ only

Feed source URLs are in seed_data/sources.json; downloaded copies are cached in seed_data/live/.
Charging styles, charging templates, touch wallpaper and app config come from
seed_data/remote_config_defaults.json.
"""
import argparse
import json
import sys
from pathlib import Path

import httpx
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.db import FEEDS, AppConfig, Base, SessionLocal, Wallpaper, WallpaperCategory, engine

SEED_DIR = Path(__file__).parent / "seed_data"
LIVE_DIR = SEED_DIR / "live"

# Values the app reads that have no shipped default; app fallbacks are used.
EXTRA_CONFIG = {
    "welcome_back_delay_button": ("3", "long"), "lfo_easy": ("false", "bool"), "hide_detect_view": ("true", "bool"),
    "reward_timeout": ("5", "long"), "app_open_timeout": ("5", "long"), "timeout_page_onb": ("0", "long"),
    "privacy_policy_url": ("", "string"), "terms_of_service_url": ("", "string"),
    "ad_network_priority_order": ("meta", "string"),
    **{k: ("{}", "json") for k in (
        "ad_unit_id_placement_return_user", "ad_enable_placement_return_user", "ad_placement_type",
        "ad_placement_ordered", "ad_unit_load_cooldown_seconds", "ad_cache_ttl_seconds",
        "onboarding_swipe_enable", "ad_show_onclick_enable_placement", "engagement_placement")},
}
INLINE = {"charging_style": "charging_styles", "charging_thumb": "charging_templates",
          "touch_wallpaper": "touch_wallpapers"}


def _row(model, obj: dict, position: int) -> dict:
    row = {"position": position, "active": True}
    for key, attr in model.FIELDS:
        if key in obj:
            row[attr] = obj[key]
    return row


def unknown_keys(model, objs) -> set:
    known = {k for k, _a in model.FIELDS} | ({"items"} if model is WallpaperCategory else set())
    return {k for o in objs if isinstance(o, dict) for k in o} - known


def load_feed(session: Session, name: str, data) -> int:
    model = FEEDS[name][0]
    if isinstance(data, dict):
        data = [data]
    data = [o for o in data if isinstance(o, dict)]
    if model is WallpaperCategory:
        count = 0
        for pos, cat in enumerate(data):
            c = WallpaperCategory(**_row(WallpaperCategory, cat, pos))
            session.add(c)
            session.flush()
            items = [dict(_row(Wallpaper, it, i), category_id=c.pk) for i, it in enumerate(cat.get("items", []))]
            if items:
                session.execute(insert(Wallpaper), items)
            count += len(items)
        return count
    rows = [_row(model, o, i) for i, o in enumerate(data)]
    for start in range(0, len(rows), 5000):
        session.execute(insert(model), rows[start:start + 5000])
    return len(rows)


def _type_of(value: str) -> str:
    v = value.strip()
    if v.lower() in ("true", "false"):
        return "bool"
    if v.lstrip("-").isdigit():
        return "long"
    if v[:1] in "[{":
        return "json"
    return "string"


def load_config(session: Session, defaults: dict) -> None:
    from app.db import URL_FEED_KEYS  # noqa: PLC0415
    for key, value in defaults.items():
        if key in INLINE:
            continue
        if key in URL_FEED_KEYS:  # blank = this backend's own feed URL
            session.merge(AppConfig(key=key, value="", value_type="string",
                                    description="Feed URL; leave blank to use this server's feed"))
            continue
        session.merge(AppConfig(key=key, value=value, value_type=_type_of(value)))
    for key in URL_FEED_KEYS:
        if key not in defaults:
            session.merge(AppConfig(key=key, value="", value_type="string"))
    for key, (value, vtype) in EXTRA_CONFIG.items():
        if session.get(AppConfig, key) is None:
            session.add(AppConfig(key=key, value=value, value_type=vtype))


def load_json(text: str, name: str):
    """Catalogue colours sometimes arrive as bare numbers (e.g. 765E52); keep their literal text,
    which is what the app reads, instead of converting them to floats."""
    return json.loads(text, parse_float=str) if name == "wallpapers" else json.loads(text)


def fetch(name: str, url: str, offline: bool):
    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    cached = LIVE_DIR / f"{name}.json"
    if not cached.exists():
        if not url:
            raise SystemExit(
                f"No source configured for '{name}'. Copy the supplied database (wallstudio.sqlite3 in the project root) "
                "into place instead of seeding, or put the feed JSON files in seed_data/live/ and run with --offline.")
        if offline:
            raise SystemExit(f"Missing {cached} (offline mode)")
        print(f"  downloading {name} ...", flush=True)
        resp = httpx.get(url, timeout=120, follow_redirects=True)
        resp.raise_for_status()
        cached.write_bytes(resp.content)
    return load_json(cached.read_text(encoding="utf-8"), name)


def seed(reseed: bool = False, offline: bool = False) -> None:
    with SessionLocal() as session:
        has_data = session.scalar(select(func.count()).select_from(WallpaperCategory))
        if has_data and not reseed:
            print("Database already has content; use --reseed to replace it.")
            return
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(delete(table))
        sources = json.loads((SEED_DIR / "sources.json").read_text())
        for name, url in sources.items():
            data = fetch(name, url, offline)
            extra = unknown_keys(FEEDS[name][0], data if isinstance(data, list) else [data])
            n = load_feed(session, name, data)
            print(f"  {name}: {n} rows" + (f" (ignored keys: {sorted(extra)})" if extra else ""))
        defaults = json.loads((SEED_DIR / "remote_config_defaults.json").read_text(encoding="utf-8"))
        for key, feed in INLINE.items():
            n = load_feed(session, feed, json.loads(defaults.get(key) or "[]"))
            print(f"  {feed}: {n} rows")
        load_config(session, defaults)
        session.commit()
    print("Seed complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reseed", action="store_true")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    seed(args.reseed, args.offline)
    sys.exit(0)
