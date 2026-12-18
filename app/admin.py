"""SQLAdmin dashboard: one view per content table, URL fields with optional file upload, image previews."""
import secrets
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from fastapi import FastAPI
from sqladmin import Admin, BaseView, ModelView, expose
from sqladmin.authentication import AuthenticationBackend
from sqladmin.filters import AllUniqueStringValuesFilter, ForeignKeyFilter
from sqlalchemy import inspect
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from wtforms import FileField

from . import config, db
from .media import MediaError, save_upload
from .previews import PREVIEW_FIELDS, attach_previews
from .services import counts

TEMPLATES = str(Path(__file__).parent / "templates")
ADMIN_JWT_COOKIE = "ws_admin_token"


class PasswordAuth(AuthenticationBackend):
    def __init__(self) -> None:
        super().__init__(secret_key=config.JWT_SECRET)
        self.middlewares = []

    async def login(self, request: Request) -> Response | bool:
        form = await request.form()
        username = str(form.get("username") or "")
        password = str(form.get("password") or "")
        if secrets.compare_digest(username, config.ADMIN_USERNAME) and secrets.compare_digest(
            password, config.ADMIN_PASSWORD
        ):
            now = datetime.now(timezone.utc)
            token = jwt.encode(
                {
                    "sub": username,
                    "iat": now,
                    "exp": now + timedelta(minutes=config.ADMIN_JWT_EXPIRE_MINUTES),
                },
                config.JWT_SECRET,
                algorithm="HS256",
            )
            response = RedirectResponse(request.url_for("admin:index"), status_code=302)
            response.set_cookie(
                ADMIN_JWT_COOKIE,
                token,
                max_age=config.ADMIN_JWT_EXPIRE_MINUTES * 60,
                httponly=True,
                secure=config.JWT_COOKIE_SECURE,
                samesite="lax",
                path="/admin",
            )
            return response
        return False

    async def logout(self, request: Request) -> Response:
        response = RedirectResponse(request.url_for("admin:login"), status_code=302)
        response.delete_cookie(ADMIN_JWT_COOKIE, path="/admin")
        return response

    async def authenticate(self, request: Request) -> bool:
        token = request.cookies.get(ADMIN_JWT_COOKIE)
        if not token:
            return False
        try:
            claims = jwt.decode(
                token,
                config.JWT_SECRET,
                algorithms=["HS256"],
                options={"require": ["exp", "iat", "sub"]},
            )
        except jwt.InvalidTokenError:
            return False
        return claims.get("sub") == config.ADMIN_USERNAME


class ContentAdmin(ModelView):
    preview_field: str | None = None  # set by attach_previews; drives the image row under each list item
    page_size = 50
    page_size_options = [25, 50, 100, 200]
    can_export = True
    # Empty string is meaningful in some feeds (e.g. data_zip ""), keep it instead of NULL.
    keep_empty: list[str] = []

    async def scaffold_form(self, rules=None):
        form = await super().scaffold_form(rules)
        for field in getattr(self.model, "URL_FIELDS", []):
            setattr(form, f"{field}_upload", FileField(f"Upload {field} (optional, replaces URL)"))
        return form

    async def on_model_change(self, data, model, is_created, request):
        for field in getattr(self.model, "URL_FIELDS", []):
            upload = data.pop(f"{field}_upload", None)
            try:
                url = await save_upload(upload, self.model.__tablename__)
            except MediaError as exc:
                from sqladmin.exceptions import ModelValidationError  # noqa: PLC0415
                raise ModelValidationError(str(exc)) from exc
            if url:
                data[field] = url

    async def after_model_change(self, data, model, is_created, request):
        if not self.keep_empty:
            return
        with db.SessionLocal() as session:
            obj = session.get(self.model, model.pk)
            for attr in self.keep_empty:
                if getattr(obj, attr) is None:
                    setattr(obj, attr, "")
            session.commit()


def _view(model, icon, extra=None):
    text_cols = [c.key for c in model.__table__.columns if c.type.__class__.__name__ in ("Text", "String")]
    list_cols = ["pk"] + [a for _k, a in model.FIELDS][:5] + ["position", "active"]
    attrs = {
        "name": model.__tablename__.replace("_", " ").title().rstrip("s"),
        "name_plural": model.__tablename__.replace("_", " ").title(),
        "icon": icon,
        "column_list": [c for c in list_cols if c in model.__table__.columns or c == "pk"],
        "column_searchable_list": text_cols[:4],
        "column_sortable_list": ["pk", "position"] + [c for c in ("rank", "category") if c in model.__table__.columns],
        "column_default_sort": [("position", False), ("pk", False)],
    }
    if "category" in model.__table__.columns and model is not db.WallpaperCategory:
        attrs["column_filters"] = [AllUniqueStringValuesFilter(model.category)]
    attrs.update(extra or {})
    if model.__tablename__ in PREVIEW_FIELDS:
        attrs["column_details_list"] = ["preview"] + [prop.key for prop in inspect(model).attrs]
    view = types.new_class(f"{model.__name__}Admin", (ContentAdmin,), {"model": model}, lambda ns: ns.update(attrs))
    attach_previews(view)
    return view


class ToolsView(BaseView):
    name = "Feeds & uploads"
    icon = "fa-solid fa-cloud-arrow-up"

    @expose("/tools", methods=["GET", "POST"])
    async def tools(self, request: Request):
        message, url = None, None
        if request.method == "POST":
            form = await request.form()
            try:
                url = await save_upload(form.get("file"), form.get("folder") or "uploads")
                message = "Uploaded" if url else "Choose a file first"
            except MediaError as exc:
                message = str(exc)
        feeds = {name: config.feed_url(name) for name in db.FEEDS}
        return await self.templates.TemplateResponse(
            request, "tools.html",
            {"feeds": feeds, "config_url": f"{config.PUBLIC_BASE_URL}{config.API_PREFIX}/config",
             "message": message, "url": url})


def setup_admin(app: FastAPI) -> Admin:
    admin = Admin(app, db.engine, title="Wallpaper Studio", templates_dir=TEMPLATES,
                  authentication_backend=PasswordAuth())

    def dashboard_counts():
        with db.SessionLocal() as session:
            return counts(session)

    admin.templates.env.globals["ws_counts"] = dashboard_counts
    views = [
        _view(db.WallpaperCategory, "fa-solid fa-layer-group"),
        _view(db.Wallpaper, "fa-solid fa-image", {
            "keep_empty": ["data_zip", "diywall_color"],
            "column_list": ["pk", "category_ref", "ext_id", "type", "rank", "thumb", "premium", "position", "active"],
            "column_filters": [AllUniqueStringValuesFilter(db.Wallpaper.type),
                               ForeignKeyFilter(db.Wallpaper.category_id, db.WallpaperCategory.category)],
            "column_searchable_list": ["thumb", "type"]}),
        _view(db.Background, "fa-solid fa-fill"),
        _view(db.Sticker, "fa-solid fa-note-sticky"),
        _view(db.ThemeCategory, "fa-solid fa-tags"),
        _view(db.Theme, "fa-solid fa-palette"),
        _view(db.ThemeWallpaper, "fa-solid fa-panorama"),
        _view(db.IconPack, "fa-solid fa-icons"),
        _view(db.Icon, "fa-solid fa-icons"),
        _view(db.Widget, "fa-solid fa-table-cells-large"),
        _view(db.LenticularWallpaper, "fa-solid fa-clone"),
        _view(db.TimeWallpaper, "fa-solid fa-clock"),
        _view(db.InteractiveWallpaper, "fa-solid fa-hand-pointer"),
        _view(db.SpatialWallpaper, "fa-solid fa-cube"),
        _view(db.ChargingStyle, "fa-solid fa-bolt", {"keep_empty": ["animation_url"]}),
        _view(db.ChargingTemplate, "fa-solid fa-battery-half"),
        _view(db.TouchWallpaper, "fa-solid fa-fingerprint"),
    ]
    for view in views:
        admin.add_view(view)

    class AppConfigAdmin(ModelView, model=db.AppConfig):
        name = "Config value"
        name_plural = "App config"
        icon = "fa-solid fa-sliders"
        column_list = [db.AppConfig.key, db.AppConfig.value_type, db.AppConfig.value]
        column_searchable_list = [db.AppConfig.key]
        column_sortable_list = [db.AppConfig.key]
        form_include_pk = True
        page_size = 100

    admin.add_view(AppConfigAdmin)
    admin.add_view(ToolsView)
    return admin
