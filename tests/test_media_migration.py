"""Media migration: files from an old host are stored under the media folder and stored URLs are rewritten."""
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import migrate_media  # noqa: E402

from app import config  # noqa: E402
from app.db import AppConfig, Sticker, SessionLocal, init_db  # noqa: E402
from app.media import save_bytes  # noqa: E402
from app.main import app, create_app  # noqa: E402

OLD = "https://old-files.example.test"


def fake_fetch(url, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"data for " + url.encode())
    return "downloaded", target.stat().st_size


def test_migrates_urls_and_serves_media(tmp_path):
    init_db()
    with SessionLocal() as session:
        session.add(Sticker(stickers=f"{OLD}/stk/it's%20one.gif", position=9999))
        session.add(AppConfig(key="promo_json", value=f'{{"img": "{OLD}/cfg/a.png"}}', value_type="json"))
        session.merge(AppConfig(key="data_url_full", value=f"{OLD}/feed.json", value_type="string"))
        session.commit()

    assert migrate_media.run([urlsplit_host(OLD)], dry_run=True)["urls"] == 3
    summary = migrate_media.run([urlsplit_host(OLD)], fetch=fake_fetch, manifest=tmp_path / "m.csv")
    assert summary["ok"] == 2 and summary["failed"] == 0
    assert "old_url,new_path,size,status" in (tmp_path / "m.csv").read_text()

    with SessionLocal() as session:
        sticker = session.scalars(select(Sticker).where(Sticker.position == 9999)).one()
        assert sticker.stickers == f"{config.PUBLIC_BASE_URL}/media/stk/it%27s%20one.gif"
        assert OLD not in session.get(AppConfig, "promo_json").value
        assert session.get(AppConfig, "data_url_full").value == ""
    assert (config.MEDIA_DIR / "stk" / "it's one.gif").exists()

    client = TestClient(app)
    assert client.get("/media/stk/it%27s%20one.gif").status_code == 200
    assert OLD not in client.get("/api/wallstudio/public/feeds/stickers.json").text
    assert OLD not in client.get("/api/wallstudio/public/config").text

    with SessionLocal() as session:
        migrate_media.rebase(session, "http://other-host:9000")
        migrate_media.rebase(session, config.PUBLIC_BASE_URL)
        session.commit()


def test_r2_mode_uploads_local_copy_and_redirects_media(tmp_path, monkeypatch):
    class FakeR2Client:
        def __init__(self):
            self.upload = None

        def upload_file(self, filename, bucket, key, ExtraArgs):
            self.upload = (Path(filename).read_bytes(), bucket, key, ExtraArgs)

    r2 = FakeR2Client()
    monkeypatch.setattr(config, "USE_CLOUDFLARE_R2", True)
    monkeypatch.setattr(config, "R2_BUCKET", "wallpapers-test")
    monkeypatch.setattr(config, "R2_PUBLIC_URL", "https://media.example.test")
    monkeypatch.setattr(config, "MEDIA_DIR", tmp_path / "media")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://api.example.test")
    monkeypatch.setattr("app.media.get_r2_client", lambda: r2)

    url = save_bytes(b'{"ok":true}', "data.json", "uploads")
    assert url.startswith("https://api.example.test/media/uploads/")
    assert r2.upload is not None
    data, bucket, key, extra = r2.upload
    assert data == b'{"ok":true}'
    assert bucket == "wallpapers-test"
    assert key.startswith("uploads/")
    assert extra["ContentType"] == "application/json"
    assert (config.MEDIA_DIR / key).read_bytes() == data

    cloud_app = create_app()
    response = TestClient(cloud_app).get("/media/folder/file%20name.json", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "https://media.example.test/folder/file%20name.json"


def urlsplit_host(url):
    return url.split("//", 1)[1]
