"""Wallpaper Studio backend: FastAPI app with public feeds, media and the admin dashboard."""
from urllib.parse import quote

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from . import config
from .admin import setup_admin
from .api import router
from .db import CACHE_STATE_KEY, engine

_migration_config = AlembicConfig(str(config.ROOT / "alembic.ini"))
MIGRATION_HEADS = set(ScriptDirectory.from_config(_migration_config).get_heads())


class ImmutableStatic(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def create_app() -> FastAPI:
    app = FastAPI(title="Wallpaper Studio API", docs_url="/docs", redoc_url=None)
    app.include_router(router)
    if config.USE_CLOUDFLARE_R2:
        @app.get("/media/{path:path}", include_in_schema=False)
        def cloudflare_media(path: str):
            target = f"{config.R2_PUBLIC_URL}/{quote(path, safe='/')}"
            return RedirectResponse(
                target,
                status_code=307,
                headers={"Cache-Control": "public, max-age=31536000, immutable"},
            )
    else:
        app.mount("/media", ImmutableStatic(directory=str(config.MEDIA_DIR)), name="media")

    @app.get("/health")
    def health():
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
                if not inspect(connection).has_table("alembic_version"):
                    return JSONResponse(
                        status_code=503,
                        content={"status": "error", "database": "schema_not_current"},
                    )
                revisions = set(
                    connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
                )
                cache_version = connection.execute(
                    text("SELECT version FROM cache_state WHERE key = :key"),
                    {"key": CACHE_STATE_KEY},
                ).scalar_one_or_none()
        except SQLAlchemyError:
            return JSONResponse(
                status_code=503,
                content={"status": "error", "database": "unavailable"},
            )
        if revisions != MIGRATION_HEADS or cache_version is None:
            return JSONResponse(
                status_code=503,
                content={"status": "error", "database": "schema_not_current"},
            )
        return {"status": "ok", "database": "ok"}

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/admin")

    setup_admin(app)
    return app


app = create_app()
