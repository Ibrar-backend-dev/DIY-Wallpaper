"""Database engine, session and content models.

Every content model lists FIELDS = [(json_key, attribute)], the exact keys the app parses.
Polymorphic ids (string or number in the feeds) are stored in JSON columns so their type is kept.
"""
from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, create_engine, event, update
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from . import config

engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False} if config.DATABASE_URL.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass


class CacheState(Base):
    __tablename__ = "cache_state"
    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


CACHE_STATE_KEY = "feed_data"


@event.listens_for(Session, "after_flush")
def _bump_feed_cache_version(session, _ctx):
    changed = (*session.new, *session.dirty, *session.deleted)
    if any(not isinstance(obj, CacheState) for obj in changed):
        session.connection().execute(
            update(CacheState)
            .where(CacheState.key == CACHE_STATE_KEY)
            .values(version=CacheState.version + 1)
        )


class ContentMixin:
    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    position: Mapped[int] = mapped_column(Integer, default=0, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    FIELDS: list = []
    URL_FIELDS: list = []


def S(nullable=True):
    return mapped_column(Text, nullable=nullable)


def I():
    return mapped_column(Integer, nullable=True)


def J():
    return mapped_column(JSON, nullable=True)


class WallpaperCategory(ContentMixin, Base):
    __tablename__ = "wallpaper_categories"
    category: Mapped[str] = mapped_column(String(200))
    rank: Mapped[int | None] = I()
    icon: Mapped[str | None] = S()
    items: Mapped[list["Wallpaper"]] = relationship(back_populates="category_ref", cascade="all, delete-orphan")
    FIELDS = [("category", "category"), ("rank", "rank"), ("icon", "icon")]
    URL_FIELDS = ["icon"]

    def __str__(self):
        return self.category


class Wallpaper(ContentMixin, Base):
    __tablename__ = "wallpapers"
    category_id: Mapped[int] = mapped_column(ForeignKey("wallpaper_categories.pk"), index=True)
    category_ref: Mapped[WallpaperCategory] = relationship(back_populates="items")
    ext_id: Mapped[int | None] = I()
    type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    rank: Mapped[int | None] = I()
    thumb: Mapped[str | None] = S()
    data_zip: Mapped[str | None] = S()
    diywall_color: Mapped[str | None] = S()
    diy_data: Mapped[str | None] = S()
    diy_animation: Mapped[str | None] = S()
    content: Mapped[str | None] = S()
    premium: Mapped[bool] = mapped_column(Boolean, default=False)  # admin-only, not part of the feed
    FIELDS = [("id", "ext_id"), ("type", "type"), ("rank", "rank"), ("thumb", "thumb"), ("data_zip", "data_zip"),
              ("diywall_color", "diywall_color"), ("diy_data", "diy_data"), ("diy_animation", "diy_animation"),
              ("content", "content")]
    URL_FIELDS = ["thumb", "data_zip", "diy_data", "diy_animation", "content"]


class Background(ContentMixin, Base):
    __tablename__ = "backgrounds"
    ext_id: Mapped[int | None] = I()
    category_rank: Mapped[int | None] = I()
    name: Mapped[str | None] = S()
    data: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("category_rank", "category_rank"), ("name", "name"), ("data", "data")]
    URL_FIELDS = ["data"]


class Sticker(ContentMixin, Base):
    __tablename__ = "stickers"
    ext_id: Mapped[int | None] = I()
    rank: Mapped[int | None] = I()
    stickers: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("rank", "rank"), ("stickers", "stickers")]
    URL_FIELDS = ["stickers"]


class ThemeCategory(ContentMixin, Base):
    __tablename__ = "theme_categories"
    ext_id: Mapped[object] = J()
    category: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    icon: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("category", "category"), ("rank", "rank"), ("icon", "icon")]
    URL_FIELDS = ["icon"]


class Theme(ContentMixin, Base):
    __tablename__ = "themes"
    name: Mapped[str | None] = S()
    ext_id: Mapped[object] = J()
    thumbs: Mapped[str | None] = S()
    wallpaper_id: Mapped[object] = J()
    icon_set_id: Mapped[object] = J()
    widget_set_id: Mapped[object] = J()
    widget_id: Mapped[object] = J()
    media_type: Mapped[str | None] = S()
    category: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    premium: Mapped[bool] = mapped_column(Boolean, default=False)
    FIELDS = [("name", "name"), ("id", "ext_id"), ("thumbs", "thumbs"), ("wallpaper_id", "wallpaper_id"),
              ("icon_set_id", "icon_set_id"), ("widget_set_id", "widget_set_id"), ("widget_id", "widget_id"),
              ("Type", "media_type"), ("category", "category"), ("rank", "rank")]
    URL_FIELDS = ["thumbs"]


class ThemeWallpaper(ContentMixin, Base):
    __tablename__ = "theme_wallpapers"
    ext_id: Mapped[object] = J()
    thumbs: Mapped[str | None] = S()
    content: Mapped[str | None] = S()
    category: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    media_type: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("thumbs", "thumbs"), ("content", "content"), ("category", "category"),
              ("rank", "rank"), ("Type", "media_type")]
    URL_FIELDS = ["thumbs", "content"]


class IconPack(ContentMixin, Base):
    __tablename__ = "icon_packs"
    icon_set_id: Mapped[object] = J()
    icon_id: Mapped[object] = J()
    thumbs: Mapped[str | None] = S()
    category: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    name: Mapped[str | None] = S()
    FIELDS = [("icon_set_id", "icon_set_id"), ("icon_id", "icon_id"), ("thumbs", "thumbs"),
              ("category", "category"), ("rank", "rank"), ("name", "name")]
    URL_FIELDS = ["thumbs"]


class Icon(ContentMixin, Base):
    __tablename__ = "icons"
    icon_id: Mapped[object] = J()
    package_name: Mapped[str | None] = S()
    content: Mapped[str | None] = S()
    FIELDS = [("icon_id", "icon_id"), ("package_name", "package_name"), ("content", "content")]
    URL_FIELDS = ["content"]


class Widget(ContentMixin, Base):
    __tablename__ = "widgets"
    widget_id: Mapped[object] = J()
    widget_set_id: Mapped[object] = J()
    display_name: Mapped[str | None] = S()
    content_s: Mapped[str | None] = S()
    content_m: Mapped[str | None] = S()
    content_l: Mapped[str | None] = S()
    type: Mapped[str | None] = S()
    category: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    FIELDS = [("widget_id", "widget_id"), ("widget_set_id", "widget_set_id"), ("display_name", "display_name"),
              ("content_s", "content_s"), ("content_m", "content_m"), ("content_l", "content_l"),
              ("type", "type"), ("category", "category"), ("rank", "rank")]
    URL_FIELDS = ["content_s", "content_m", "content_l"]


class LenticularWallpaper(ContentMixin, Base):
    __tablename__ = "lenticular_wallpapers"
    ext_id: Mapped[object] = J()
    rank: Mapped[int | None] = I()
    content_left: Mapped[str | None] = S()
    content_center: Mapped[str | None] = S()
    content_right: Mapped[str | None] = S()
    content_top: Mapped[str | None] = S()
    content_bottom: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("rank", "rank")] + [(f"content_{d}", f"content_{d}") for d in
                                                      ("left", "center", "right", "top", "bottom")]
    URL_FIELDS = [f"content_{d}" for d in ("left", "center", "right", "top", "bottom")]


class TimeWallpaper(ContentMixin, Base):
    __tablename__ = "time_wallpapers"
    ext_id: Mapped[object] = J()
    rank: Mapped[int | None] = I()
    photo_01: Mapped[str | None] = S()
    photo_02: Mapped[str | None] = S()
    photo_03: Mapped[str | None] = S()
    photo_04: Mapped[str | None] = S()
    photo_05: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("rank", "rank")] + [(f"photo_0{i}", f"photo_0{i}") for i in range(1, 6)]
    URL_FIELDS = [f"photo_0{i}" for i in range(1, 6)]


class InteractiveWallpaper(ContentMixin, Base):
    __tablename__ = "interactive_wallpapers"
    ext_id: Mapped[object] = J()
    rank: Mapped[int | None] = I()
    photos: Mapped[object] = J()
    FIELDS = [("id", "ext_id"), ("rank", "rank"), ("photos", "photos")]


class SpatialWallpaper(ContentMixin, Base):
    __tablename__ = "spatial_wallpapers"
    ext_id: Mapped[object] = J()
    thumbs: Mapped[str | None] = S()
    content: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    FIELDS = [("id", "ext_id"), ("thumbs", "thumbs"), ("content", "content"), ("rank", "rank")]
    URL_FIELDS = ["thumbs", "content"]


class ChargingStyle(ContentMixin, Base):
    __tablename__ = "charging_styles"
    ext_id: Mapped[int | None] = I()
    style: Mapped[str | None] = S()
    thumburl: Mapped[str | None] = S()
    animation_url: Mapped[str | None] = S()
    FIELDS = [("id", "ext_id"), ("style", "style"), ("thumburl", "thumburl"), ("animationUrl", "animation_url")]
    URL_FIELDS = ["thumburl", "animation_url"]


class ChargingTemplate(ContentMixin, Base):
    __tablename__ = "charging_templates"
    ext_id: Mapped[int | None] = I()
    charging_thumb: Mapped[str | None] = S()
    charging_content: Mapped[str | None] = S()
    rank: Mapped[int | None] = I()
    FIELDS = [("id", "ext_id"), ("charging_thumb", "charging_thumb"), ("charging_content", "charging_content"),
              ("rank", "rank")]
    URL_FIELDS = ["charging_thumb", "charging_content"]


class TouchWallpaper(ContentMixin, Base):
    __tablename__ = "touch_wallpapers"
    front_image_url: Mapped[str | None] = S()
    back_image_url: Mapped[str | None] = S()
    FIELDS = [("front_image_url", "front_image_url"), ("back_image_url", "back_image_url")]
    URL_FIELDS = ["front_image_url", "back_image_url"]


class AppConfig(Base):
    """One app config value. value is text; value_type is string | bool | long | json."""
    __tablename__ = "app_config"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    value_type: Mapped[str] = mapped_column(String(10), default="string")
    description: Mapped[str | None] = S()


# feed name -> (model, Remote Config key the app uses for it)
FEEDS = {
    "wallpapers": (WallpaperCategory, "data_url_full"),
    "backgrounds": (Background, "data_bgcreate_url"),
    "stickers": (Sticker, "data_stickers_url"),
    "theme_categories": (ThemeCategory, "theme_category_data"),
    "themes": (Theme, "theme_data"),
    "icon_packs": (IconPack, "theme_icon_pack_data"),
    "icons": (Icon, "theme_icon_data"),
    "widgets": (Widget, "widget_data"),
    "theme_wallpapers": (ThemeWallpaper, "theme_wallpaper_data"),
    "lenticular_wallpapers": (LenticularWallpaper, "lenticular_wallpaper"),
    "time_wallpapers": (TimeWallpaper, "time_wallpaper"),
    "interactive_wallpapers": (InteractiveWallpaper, "interactive_wallpaper"),
    "spatial_wallpapers": (SpatialWallpaper, "spatial_wallpaper"),
    "charging_styles": (ChargingStyle, "charging_style"),
    "charging_templates": (ChargingTemplate, "charging_thumb"),
    "touch_wallpapers": (TouchWallpaper, "touch_wallpaper"),
}
URL_FEED_KEYS = {key: name for name, (_m, key) in FEEDS.items()
                 if key not in ("charging_style", "charging_thumb", "touch_wallpaper")}
INLINE_FEED_KEYS = {"charging_style": "charging_styles", "charging_thumb": "charging_templates",
                    "touch_wallpaper": "touch_wallpapers"}


def init_db() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        if session.get(CacheState, CACHE_STATE_KEY) is None:
            session.add(CacheState(key=CACHE_STATE_KEY, version=0))
            session.commit()


def get_session():
    with SessionLocal() as session:
        yield session
