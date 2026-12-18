"""Builds every feed in the exact JSON shape the app parses."""
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .db import FEEDS, Wallpaper, WallpaperCategory


def row_dict(obj) -> dict:
    """Keys whose value is None are omitted; empty strings are kept as ""."""
    out = {}
    for key, attr in obj.FIELDS:
        value = getattr(obj, attr)
        if value is not None:
            out[key] = value
    return out


def _ordered(model):
    return select(model).where(model.active.is_(True)).order_by(model.position, model.pk)


def build_feed(session: Session, name: str) -> list:
    if name not in FEEDS:
        raise KeyError(name)
    model = FEEDS[name][0]
    if model is WallpaperCategory:
        cats = session.scalars(_ordered(WallpaperCategory).options(selectinload(WallpaperCategory.items))).all()
        result = []
        for cat in cats:
            entry = row_dict(cat)
            items = sorted((w for w in cat.items if w.active), key=lambda w: (w.position, w.pk))
            entry["items"] = [row_dict(w) for w in items]
            result.append(entry)
        return result
    if model is Wallpaper:  # never a feed on its own
        raise KeyError(name)
    # Plain lists: stream column values without building full ORM objects for large feeds.
    cols = [getattr(model, attr) for _k, attr in model.FIELDS]
    keys = [k for k, _a in model.FIELDS]
    stmt = select(*cols).where(model.active.is_(True)).order_by(model.position, model.pk)
    return [{k: v for k, v in zip(keys, row) if v is not None} for row in session.execute(stmt)]
