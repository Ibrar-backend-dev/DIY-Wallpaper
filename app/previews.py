"""Image and video previews (natural size) for the admin lists and detail pages."""
import json
from urllib.parse import urlsplit

from markupsafe import Markup, escape

from . import config

VIDEO_EXTENSIONS = (".mp4", ".webm", ".mov", ".m4v")

# Field shown as the preview of each content table (first match of the model's own columns).
PREVIEW_FIELDS = {
    "wallpaper_categories": "icon",
    "wallpapers": "thumb",
    "backgrounds": "data",
    "stickers": "stickers",
    "theme_categories": "icon",
    "themes": "thumbs",
    "theme_wallpapers": "thumbs",
    "icon_packs": "thumbs",
    "icons": "content",
    "widgets": "content_m",
    "lenticular_wallpapers": "content_center",
    "time_wallpapers": "photo_01",
    "interactive_wallpapers": "photos",
    "spatial_wallpapers": "thumbs",
    "charging_styles": "thumburl",
    "charging_templates": "charging_thumb",
    "touch_wallpapers": "front_image_url",
}

_FRAME = "display:inline-block;max-width:100%;padding:4px 0"
_MEDIA = "display:block;width:auto;height:auto;max-width:min(100%,162px);max-height:351px;border-radius:6px;background:#e5e7eb"
_CAPTION = "display:block;margin-top:4px;font-size:12px;color:#6b7280"
_EMPTY = "display:inline-block;padding:10px 16px;border-radius:6px;background:#e5e7eb;color:#6b7280;font-size:12px"
_SHOW_SIZE = (
    "this.closest('.ws-preview').querySelector('.ws-dims').textContent="
    "{w}+' \u00d7 '+{h}+' px'"
)
_FAILED = (
    "this.style.display='none';"
    "this.closest('.ws-preview').querySelector('.ws-dims').textContent='Preview not available'"
)


def first_url(value) -> str:
    """The first URL held by a text column or a JSON list of URLs."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            return ""
    if isinstance(value, (list, tuple)):
        value = next((v for v in value if isinstance(v, str) and v), "")
    return value.strip() if isinstance(value, str) else ""


def browser_src(url: str) -> str:
    """Serve our own media through a relative path so the panel works from any host."""
    base = config.PUBLIC_BASE_URL
    if base and url.startswith(base + "/"):
        return url[len(base):]
    return url


def is_video(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(VIDEO_EXTENSIONS)


def preview_html(value) -> Markup:
    """The item's image or video at its natural size, with its pixel dimensions underneath.

    Capped at a small phone-style box (162 x 351); smaller images are never scaled up."""
    url = first_url(value)
    if not url:
        return Markup('<span class="ws-preview" style="{}">No image</span>').format(_EMPTY)
    src = browser_src(url)
    if is_video(url):
        media = Markup(
            '<video src="{}" style="{}" controls muted preload="metadata" playsinline '
            'onloadedmetadata="{}" onerror="{}"></video>'
        ).format(src, _MEDIA, _SHOW_SIZE.format(w="this.videoWidth", h="this.videoHeight"), _FAILED)
    else:
        media = Markup(
            '<img src="{}" alt="" loading="lazy" style="{}" onload="{}" onerror="{}">'
        ).format(src, _MEDIA, _SHOW_SIZE.format(w="this.naturalWidth", h="this.naturalHeight"), _FAILED)
    return Markup('<span class="ws-preview" style="{}" title="{}">{}<span class="ws-dims" style="{}"></span></span>').format(
        _FRAME, escape(url.rsplit("/", 1)[-1]), media, _CAPTION)


def attach_previews(view_cls) -> None:
    """Give a ModelView an image preview: a row under each list item and a block on the detail page."""
    field = PREVIEW_FIELDS.get(view_cls.model.__tablename__)
    if not field:
        return
    # A plain read-only attribute so the admin can read the column like any other.
    setattr(view_cls.model, "preview", property(lambda obj: getattr(obj, field)))
    view_cls.preview_field = field
    view_cls.column_labels = {**getattr(view_cls, "column_labels", {}), "preview": "Preview"}
    view_cls.column_formatters_detail = {
        **getattr(view_cls, "column_formatters_detail", {}),
        "preview": lambda m, a: preview_html(getattr(m, field)),
    }
    view_cls.preview_row = lambda self, obj: preview_html(getattr(obj, field))
