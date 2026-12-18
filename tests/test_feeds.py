"""Feed shape tests: seeding the fixtures (copies of the live feeds) must reproduce them exactly."""
import json
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import seed
from app import config
from app.admin import ADMIN_JWT_COOKIE
from app.db import SessionLocal, init_db
from app.main import app

FIX = Path(__file__).parent / "fixtures"
FEED_FIXTURES = sorted(p.stem for p in FIX.glob("*.json") if p.stem != "remote_config_defaults")


def normalize(feed, data):
    # Some live catalogue items carry diywall_color as a number; the app reads it as a string.
    if feed == "wallpapers":
        for cat in data:
            for item in cat["items"]:
                if isinstance(item.get("diywall_color"), int):
                    item["diywall_color"] = str(item["diywall_color"])
    return data


@pytest.fixture(scope="module")
def client():
    init_db()
    with SessionLocal() as session:
        for name in FEED_FIXTURES:
            seed.load_feed(session, name, seed.load_json((FIX / f"{name}.json").read_text(encoding="utf-8"), name))
        defaults = json.loads((FIX / "remote_config_defaults.json").read_text(encoding="utf-8"))
        for key, feed in seed.INLINE.items():
            seed.load_feed(session, feed, json.loads(defaults[key]))
        seed.load_config(session, defaults)
        session.commit()
    return TestClient(app)


@pytest.mark.parametrize("name", FEED_FIXTURES)
def test_feed_matches_live(client, name):
    resp = client.get(f"/api/wallstudio/public/feeds/{name}.json")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    expected = normalize(name, seed.load_json((FIX / f"{name}.json").read_text(encoding="utf-8"), name))
    assert body == expected


def test_wallpaper_items_keep_empty_strings_and_int_ids(client):
    cats = client.get("/api/wallstudio/public/feeds/wallpapers.json").json()
    item = next(i for c in cats for i in c["items"] if i["type"] == "2d")
    assert isinstance(item["id"], int) and item["data_zip"] == "" and "diy_data" not in item


def test_mixed_id_types_preserved(client):
    themes = client.get("/api/wallstudio/public/feeds/theme_categories.json").json()
    assert all(isinstance(t["id"], str) for t in themes)
    inter = client.get("/api/wallstudio/public/feeds/interactive_wallpapers.json").json()
    assert isinstance(inter[0]["id"], int) and isinstance(inter[0]["photos"], list)


def test_inline_feeds_and_config(client):
    styles = client.get("/api/wallstudio/public/feeds/charging_styles.json").json()
    assert styles[0].keys() >= {"id", "style", "thumburl", "animationUrl"}
    cfg = client.get("/api/wallstudio/public/config").json()
    assert cfg["data_url_full"] == "http://testserver/api/wallstudio/public/feeds/wallpapers.json"
    assert cfg["hien_qc"] is True and isinstance(cfg["inter_intervals"], int)
    assert isinstance(cfg["ad_enable_placement"], dict)
    assert cfg["charging_style"] == styles


def test_etag_304(client):
    url = "/api/wallstudio/public/feeds/stickers.json"
    first = client.get(url)
    assert first.headers["cache-control"] == "public, max-age=60"
    second = client.get(url, headers={"If-None-Match": first.headers["etag"]})
    assert second.status_code == 304


def test_unknown_feed_404(client):
    assert client.get("/api/wallstudio/public/feeds/nope.json").status_code == 404


def test_health_checks_database(client, monkeypatch):
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "schema_not_current"}

    from app.main import MIGRATION_HEADS
    from app.db import engine

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
            )
        )
        connection.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
            {"revision": "old-revision"},
        )
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "schema_not_current"}
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE alembic_version SET version_num = :revision"),
            {"revision": next(iter(MIGRATION_HEADS))},
        )
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}

    from sqlalchemy.exc import OperationalError

    def unavailable():
        raise OperationalError("SELECT 1", {}, RuntimeError("database down"))

    monkeypatch.setattr("app.main.engine.connect", unavailable)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


def test_admin_login(client):
    assert client.get("/admin/", follow_redirects=False).status_code in (302, 303, 307)
    bad = client.post("/admin/login", data={"username": "admin", "password": "wrong"}, follow_redirects=False)
    assert bad.status_code == 400
    ok = client.post("/admin/login", data={"username": "admin", "password": "test-pass"}, follow_redirects=False)
    assert ok.status_code == 302
    token = ok.cookies[ADMIN_JWT_COOKIE]
    claims = jwt.decode(token, config.JWT_SECRET, algorithms=["HS256"])
    assert claims["sub"] == "admin"
    assert claims["exp"] - claims["iat"] == config.ADMIN_JWT_EXPIRE_MINUTES * 60
    assert "httponly" in ok.headers["set-cookie"].lower()
    assert "session=" not in ok.headers["set-cookie"].lower()
    page = client.get("/admin/")
    assert page.status_code == 200 and "Wallpaper Studio" in page.text


def test_admin_logout_clears_jwt(client):
    admin = _admin_client(client)
    response = admin.get("/admin/logout", follow_redirects=False)
    assert response.status_code == 302
    assert "ws_admin_token=" in response.headers["set-cookie"]
    assert "max-age=0" in response.headers["set-cookie"].lower()
    assert admin.get("/admin/", follow_redirects=False).status_code in (302, 303, 307)


def test_admin_rejects_expired_jwt(client):
    expired = jwt.encode(
        {"sub": "admin", "iat": 1, "exp": 2},
        config.JWT_SECRET,
        algorithm="HS256",
    )
    client.cookies.set(ADMIN_JWT_COOKIE, expired, path="/admin")
    response = client.get("/admin/", follow_redirects=False)
    assert response.status_code in (302, 303, 307)


def _admin_client(client):
    session = TestClient(app)
    session.post("/admin/login", data={"username": "admin", "password": "test-pass"}, follow_redirects=True)
    return session


def test_admin_lists_show_thumbnails(client):
    admin = _admin_client(client)
    page = admin.get("/admin/wallpaper/list")
    assert page.status_code == 200
    assert "<img" in page.text and 'loading="lazy"' in page.text
    assert 'class="ws-preview-row"' in page.text
    assert page.text.count('<img') >= 1 and "naturalWidth" in page.text
    assert "width:56px" not in page.text and "max-width:min(100%,162px)" in page.text and "max-height:351px" in page.text


def test_admin_detail_shows_larger_preview(client):
    admin = _admin_client(client)
    page = admin.get("/admin/wallpaper/details/1")
    assert page.status_code == 200
    assert "<img" in page.text and "naturalWidth" in page.text and "ws-dims" in page.text


def test_preview_helpers():
    from app import config
    from app.previews import browser_src, preview_html

    assert browser_src(config.PUBLIC_BASE_URL + "/media/a/b.png") == "/media/a/b.png"
    assert browser_src("https://other.example/x.png") == "https://other.example/x.png"
    video = preview_html("/media/clip.mp4")
    assert "<video" in video and "videoWidth" in video
    assert "No image" in preview_html(None)
    image = preview_html('["/media/one.webp", "/media/two.webp"]')
    assert "<img" in image and "one.webp" in image and 'loading="lazy"' in image
    assert "max-width:min(100%,162px)" in image and "max-height:351px" in image and "height:auto" in image  # capped, never enlarged
    assert "<script" not in preview_html('/media/x.png"><script>alert(1)</script>')


def test_list_has_no_preview_column(client):
    admin = _admin_client(client)
    page = admin.get("/admin/wallpaper/list")
    assert ">Preview<" not in page.text


def test_every_admin_list_and_detail_renders(client):
    admin = _admin_client(client)
    from app.previews import PREVIEW_FIELDS
    identities = {"wallpaper_categories": "wallpaper-category", "wallpapers": "wallpaper", "backgrounds": "background",
                  "stickers": "sticker", "theme_categories": "theme-category", "themes": "theme",
                  "theme_wallpapers": "theme-wallpaper", "icon_packs": "icon-pack", "icons": "icon",
                  "widgets": "widget", "lenticular_wallpapers": "lenticular-wallpaper",
                  "time_wallpapers": "time-wallpaper", "interactive_wallpapers": "interactive-wallpaper",
                  "spatial_wallpapers": "spatial-wallpaper", "charging_styles": "charging-style",
                  "charging_templates": "charging-template", "touch_wallpapers": "touch-wallpaper"}
    assert set(identities) == set(PREVIEW_FIELDS)
    for identity in identities.values():
        assert admin.get(f"/admin/{identity}/list").status_code == 200, identity
        assert admin.get(f"/admin/{identity}/details/1").status_code in (200, 404), identity


def test_admin_filters_open_in_popup(client):
    admin = _admin_client(client)
    page = admin.get("/admin/wallpaper/list")
    assert page.status_code == 200
    assert 'id="modal-filters"' in page.text and 'data-bs-target="#modal-filters"' in page.text
    assert 'id="filter-sidebar"' not in page.text
