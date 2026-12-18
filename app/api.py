"""Public read-only API used by the app."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from . import config
from .db import FEEDS, get_session
from .services import config_bytes, feed_bytes

router = APIRouter(prefix=config.API_PREFIX)

CACHE_CONTROL = "public, max-age=60"


def cached_response(request: Request, body: bytes, gz: bytes, etag: str) -> Response:
    headers = {"ETag": etag, "Cache-Control": CACHE_CONTROL, "Vary": "Accept-Encoding"}
    if etag in [t.strip() for t in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers["Content-Encoding"] = "gzip"
        return Response(gz, media_type="application/json", headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.get("/feeds")
def list_feeds():
    return {name: config.feed_url(name) for name in FEEDS}


@router.get("/feeds/{name}.json")
def get_feed(name: str, request: Request, session: Session = Depends(get_session)):
    if name not in FEEDS:
        raise HTTPException(404, detail="not_found")
    return cached_response(request, *feed_bytes(session, name))


@router.get("/config")
def get_config(request: Request, session: Session = Depends(get_session)):
    return cached_response(request, *config_bytes(session))
