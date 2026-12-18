# Wallpaper Studio Backend

FastAPI + SQLAlchemy backend that stores all Wallpaper Studio content and app config and serves them
as JSON feeds in exactly the shapes the Android app parses. It includes an admin dashboard (SQLAdmin),
media uploads to local or CDN-fronted storage, and an importer that seeds the database from today's live feeds.

## Stack
Python 3.12, FastAPI, uvicorn, SQLAlchemy 2, SQLite by default (any SQLAlchemy URL via `WS_DATABASE_URL`),
SQLAdmin (Tabler UI), Jinja2/WTForms, Pillow, pytest.

## Layout
```
app/main.py        FastAPI app, /media (immutable cache), /health, / -> /admin
app/config.py      env vars (+ local.env)
app/db.py          engine, session, models, feed registry
app/serialize.py   exact feed JSON shapes
app/services.py    cached feed bytes (json + gzip + ETag), app config, dashboard counts
app/api.py         public API
app/admin.py       SQLAdmin views, password login, upload fields
app/media.py       uploads with content-hashed file names
app/templates/     dashboard + tools page
migrations/        Alembic schema history
seed.py            importer (live feeds -> DB); seed_data/ holds sources and config defaults
scripts/backup_database.py      consistent SQLite backup command
scripts/verify_feeds.py         compares every served feed with the imported live copy
scripts/switch_remote_config.py optional: point Firebase Remote Config feed URLs at this server
scripts/migrate_media.py        moves externally hosted files into WS_MEDIA_DIR and rewrites URLs
tests/             feed shape tests (fixtures = live feeds), ETag/304, admin login
```

## Deployment guide
See `Wallpaper-Studio-Backend-Developer-Guide.pdf` (delivered with this code) for setup, data loading, the full API
reference, production deployment and a smoke-test checklist.

## Docker deployment

On the server, install Docker Engine and the Docker Compose plugin. Copy `production.env.examples` to `.env`, then
set the real admin username/password, a long random `WS_JWT_SECRET`, and the HTTPS `WS_PUBLIC_BASE_URL`. Leave
`WS_DATABASE_URL` blank for the persistent SQLite database in `docker-data/`, or set it to your external database URL.
Set `WS_WORKERS` to the desired Uvicorn worker count. If enabling R2, provide every `WS_R2_*` value.

For a **new database**, `docker compose up --build -d` creates the database and applies all migrations automatically.
The database and uploaded files persist in `docker-data/` across container rebuilds and restarts.

The container runs as UID 10001 and binds its persistent data folder from `docker-data/`. On a Linux host:

```bash
mkdir -p docker-data/media
sudo chown -R 10001:10001 docker-data
docker compose up --build -d
docker compose ps
curl http://127.0.0.1:8000/health
```

Port 8000 is bound to localhost for a TLS reverse proxy on the server. Point the proxy at `127.0.0.1:8000` and set
`WS_PUBLIC_BASE_URL` to the public HTTPS address. Do not expose the admin over plain HTTP.

For an existing installation, copy `wallstudio.sqlite3` to `docker-data/wallstudio.sqlite3` and local media to
`docker-data/media/` before starting. Back up the database first. If it predates Alembic, adopt its verified original
schema and apply newer migrations before `up`:

```bash
docker compose run --rm --no-deps --entrypoint python wallpaper-api scripts/backup_database.py --output /data/backups/pre-alembic.sqlite3
docker compose run --rm --no-deps --entrypoint python wallpaper-api -m alembic stamp 4a4e6ce6734d
docker compose run --rm --no-deps --entrypoint python wallpaper-api -m alembic upgrade head
docker compose up --build -d
```

The container applies pending migrations automatically at startup. It does not seed wallpaper content: the shipped
feed source file is blank. Restore/copy the existing database or populate content in the admin before expecting
non-empty feeds. Schedule off-host database and media backups; an example SQLite backup command is
`docker compose exec wallpaper-api python scripts/backup_database.py --output /data/backups/wallstudio.sqlite3`.

### Updating the schema after first launch

When a code change alters database models, generate and review a **new** migration using a development database at
the current migration revision:

```bash
python -m alembic revision --autogenerate -m "describe schema change"
python -m alembic upgrade head
python -m pytest -q
```

Commit the reviewed migration with the model changes. Before deploying, take a uniquely named database backup. Then
deploy the updated image:

```bash
docker compose exec wallpaper-api python scripts/backup_database.py --output /data/backups/before-schema-update.sqlite3
docker compose up --build -d
```

The new container runs `alembic upgrade head` against the **same persistent database** before starting Uvicorn, so
only pending migrations are applied. Do not edit the database schema manually, rerun the initial migration, or stamp
a database that already has an Alembic revision. Content-only changes made in the admin do not require a schema
migration.

## Setup and run
```bash
cp local.env.example .env           # set WS_ADMIN_USERNAME, WS_ADMIN_PASSWORD, WS_JWT_SECRET, WS_PUBLIC_BASE_URL
./run.sh                             # creates .venv, installs, seeds if empty, starts on 127.0.0.1:8000
./run.sh -Background -BindHost 0.0.0.0   # background; PID in data/server.pid, log in data/server.log
./run.sh -Workers 4                  # use four Uvicorn workers
./run.sh -Reseed                     # wipe content and import the live feeds again
```
Windows: `.\run.ps1 [-Background] [-Reseed] [-BindHost 0.0.0.0] [-Workers 4]`.

Admin: `http://HOST:8000/admin` (username = `WS_ADMIN_USERNAME`, password = `WS_ADMIN_PASSWORD`). Admin login issues an HttpOnly JWT cookie; configure its signing secret and expiry below.

The run scripts apply `alembic upgrade head` before seeding and starting the app. If invoking `seed.py`
directly, apply migrations first. The web app itself does not create or alter the database schema.

## Environment
| Var | Default | Meaning |
|---|---|---|
| WS_ADMIN_USERNAME | admin | Admin login username |
| WS_ADMIN_PASSWORD | change-me | Admin login password |
| WS_JWT_SECRET | dev value | Admin JWT signing key (set a long random value in production) |
| WS_ADMIN_JWT_EXPIRE_MINUTES | 60 | Admin JWT lifetime in minutes |
| WS_JWT_COOKIE_SECURE | false | Set true when serving the admin over HTTPS |
| WS_DATA_DIR | ./data | Runtime data folder; holds media by default, not the SQLite database |
| WS_DATABASE_URL | project-root `wallstudio.sqlite3` | Optional SQLAlchemy URL override |
| WS_MEDIA_DIR | data/media | Uploaded files |
| WS_PUBLIC_BASE_URL | http://127.0.0.1:8000 | Absolute base for feed and media URLs (CDN/host in production) |
| WS_USE_CLOUDFLARE_R2 | false | Store uploads in R2 and redirect `/media` requests to R2 when enabled |
| WS_R2_ACCOUNT_ID | — | Cloudflare account ID; required when R2 is enabled |
| WS_R2_ACCESS_KEY_ID | — | R2 S3 access key ID |
| WS_R2_SECRET_ACCESS_KEY | — | R2 S3 secret access key |
| WS_R2_BUCKET | — | R2 bucket name |
| WS_R2_PUBLIC_URL | — | Public HTTPS custom domain or public bucket URL |
| WS_MAX_IMAGE_MB | 15 | Max image upload size (ZIP/MP4/JSON: WS_MAX_FILE_MB, 200) |

## Public API (no auth, GET only)
Base: `/api/wallstudio/public`

| Path | Content (app Remote Config key it replaces) |
|---|---|
| /feeds/wallpapers.json | catalogue including custom-wallpaper items (data_url_full) |
| /feeds/backgrounds.json | editor backgrounds (data_bgcreate_url) |
| /feeds/stickers.json | stickers (data_stickers_url) |
| /feeds/theme_categories.json | theme_category_data |
| /feeds/themes.json | theme_data |
| /feeds/icon_packs.json | theme_icon_pack_data |
| /feeds/icons.json | theme_icon_data |
| /feeds/widgets.json | widget_data |
| /feeds/theme_wallpapers.json | theme_wallpaper_data |
| /feeds/lenticular_wallpapers.json | lenticular_wallpaper |
| /feeds/time_wallpapers.json | time_wallpaper |
| /feeds/interactive_wallpapers.json | interactive_wallpaper |
| /feeds/spatial_wallpapers.json | spatial_wallpaper |
| /feeds/charging_styles.json | charging_style (was inline JSON) |
| /feeds/charging_templates.json | charging_thumb (was inline JSON) |
| /feeds/touch_wallpapers.json | touch_wallpaper (was inline JSON; served as an array, which the app accepts) |
| /config | every config value the app reads, typed (bool/long/json/string) |
| /feeds | list of feed URLs |

Every response: `ETag`, `Cache-Control: public, max-age=60`, `304` on matching `If-None-Match`, gzip when accepted.
Feeds are built from the DB and cached in memory until any admin change is committed.
In `/config`, a blank feed-URL value means "this server's own feed URL"; charging/touch values come from their tables.
Only rows with `active` = true are served, ordered by `position`.

## Admin dashboard
- One view per table (categories, wallpapers, backgrounds, stickers, theme categories, themes, theme wallpapers,
  icon packs, icons, widgets, lenticular, time, interactive, spatial, charging styles/templates, touch), with search,
  filters, sorting, `position` (order) and `active` (publish/unpublish). Wallpapers and themes have a `premium`
  flag for internal use (not part of the feed, the app does not read one).
- Every URL field has an optional upload input: the file is stored under a content-hashed name and the field gets
  `WS_PUBLIC_BASE_URL/media/...`.
- Set `WS_USE_CLOUDFLARE_R2=true` to also upload new media to R2 and serve `/media/...` requests through its public URL.
  Keep it `false` to serve files locally from `WS_MEDIA_DIR`. Configure all `WS_R2_*` values and make the bucket public
  through an R2 custom domain before enabling the toggle.
- Upload existing local media to R2 with `python scripts/sync_media_to_r2.py --dry-run`, then run it without `--dry-run`.
  Existing local files are retained so switching back to local mode continues to work.
- "App config" edits all config values. "Feeds & uploads" uploads any file and lists the live feed URLs.
- Id fields that can be text or numbers (themes, icons, widgets, etc.) are JSON fields: type `240` or `"abc"`.

## Data (database and media)
The content database (`wallstudio.sqlite3`) and the media files are delivered separately from this code.
Place the database at `wallstudio.sqlite3` in the project root, extract the media archives into `data/` so files land in
`data/media/...`, set `WS_PUBLIC_BASE_URL`, and run `python scripts/migrate_media.py --rebase http://127.0.0.1:8000`
to point every stored media URL at your host. `seed.py` has no feed sources configured in this package
(`seed_data/sources.json` is blank); with an existing database it does nothing.

## Import and verify
```bash
python -m alembic upgrade head
.venv/bin/python seed.py --reseed          # downloads live feeds into seed_data/live/ (cached) and loads the DB
.venv/bin/python scripts/verify_feeds.py   # every feed must print OK
.venv/bin/python -m pytest -q
```
Verified on 15 Dec 2026: all 13 URL feeds are reproduced exactly (20 backgrounds, 58 stickers, 48 theme categories,
2,016 themes, 2,474 icon packs, 95,568 icons, 7,159 widgets, 2,296 theme wallpapers, 10 lenticular, 7 time,
12 interactive, 20 spatial, 11 categories / 838 catalogue items). One intentional difference: 21 catalogue items carry
`diywall_color` as a bare number in the source (e.g. `333226`, `765E52`); they are served as strings with the same
text, which is how the app reads the field.

## Production notes
- Put a CDN (Cloudflare etc.) in front of the server and set `WS_PUBLIC_BASE_URL` to the public hostname.
  For R2 media, use an R2 custom domain for `WS_R2_PUBLIC_URL`; media names are content hashes, so they are cached forever.
- Use PostgreSQL for multi-instance deployments: `WS_DATABASE_URL=postgresql+psycopg://...` (driver included in `requirements.txt`).
- The icons feed is about 20 MB of JSON (≈0.8 MB gzipped); keep gzip on at the CDN.
- Multiple Uvicorn workers are supported when they share the same database and media storage. Each worker keeps a
  local feed cache but checks the shared database version, which admin commits increment transactionally; other
  workers refresh on their next request. For multiple hosts use a shared database (preferably PostgreSQL) and shared
  media storage such as R2. Keep admin credentials private; the dashboard is intended for the single authorized admin.

## Production database operations

Run these commands from the project root using the same virtual-environment Python as the service
(Windows: `.\.venv\Scripts\python.exe`; Linux: `.venv/bin/python`).

### First deployment and schema updates

For a **new, empty database**, install dependencies and apply the checked-in migrations before starting the server:

```bash
python -m alembic upgrade head
```

For an **existing database that predates Alembic**, stop the app and take a backup first. After confirming that its
schema matches the original schema revision, record that baseline and apply subsequent migrations. This does not
recreate tables or change their content:

```bash
python scripts/backup_database.py
python -m alembic stamp 4a4e6ce6734d
python -m alembic upgrade head
```

If the database already has an `alembic_version` table, do not stamp it; run only `python -m alembic upgrade head`.
Never stamp unless the schema has been verified, and do not use `stamp` for later releases. For each schema change,
add/review a new Alembic revision, back up the database, run `python -m alembic upgrade head` once before starting
workers, then check `/health` and the public feeds. Do not run migration commands concurrently with app startup.

`/health` checks database connectivity and that the database is at the current Alembic migration head. It returns
HTTP 200 only when both checks pass; connection failures or an unapplied/missing schema return HTTP 503. It is a
readiness check, not a substitute for backups or migration execution.

### Backups and restore

- For SQLite, schedule `python scripts/backup_database.py` using the host's scheduler. It uses SQLite's online backup
  API, so it can produce a consistent copy while the app is running. Copy backups off the application host and define
  retention according to your recovery needs. Restore by stopping the app, preserving the failed database, replacing
  it with a verified backup, then running `python -m alembic upgrade head` before restarting. For a pre-Alembic
  backup, use the baseline adoption steps above first.
- For PostgreSQL, enable the provider's automated backups/point-in-time recovery. This repository's backup command is
  SQLite-only; use provider-managed recovery or `pg_dump` with a protected password file for PostgreSQL.
- Test restoration periodically in a separate staging database. If local media is enabled instead of R2, back up
  `WS_MEDIA_DIR` separately as well; database backups do not contain uploaded media.

## Switching the app to this backend
1. Deploy, set `WS_PUBLIC_BASE_URL`, run `seed.py`, check `/api/wallstudio/public/feeds`.
2. Current app builds read feed URLs from Firebase Remote Config. Until the app reads `/config` directly, point those
   keys here (optional transition tool, changes only the feed-URL keys, uses the template ETag):
   `python scripts/switch_remote_config.py --credentials sa.json --project PROJECT_ID --base https://api.example.com --dry-run`
   then run again without `--dry-run`.
3. Open each app screen and confirm images and lists load from the new host.

## Media migration
`scripts/migrate_media.py` moves every file the feeds and config point at (images, thumbnails, videos, zips, JSON data files)
from the external hosts listed in `seed_data/sources.json` (add more with `--host`) into `WS_MEDIA_DIR`, and rewrites the stored values
to `WS_PUBLIC_BASE_URL/media/<original path>` (the same form admin uploads use). Feed-URL config keys are blanked so the app uses this server's feeds.
```bash
.venv/bin/python scripts/migrate_media.py --dry-run     # count and preview, change nothing
.venv/bin/python scripts/migrate_media.py --workers 16  # download, rewrite, write data/media_manifest.csv
```
- Resumable: finished files are skipped, so after an interruption just run it again. Each file is retried 4 times.
- The manifest (`old_url,new_path,size,status`) lists every file; the exit code is 1 if any file failed (those URLs stay unchanged).
- Moving to a new server: copy the DB and `media/` folder, set `WS_PUBLIC_BASE_URL`, then run
  `python scripts/migrate_media.py --rebase http://old-base-url` to switch the stored media URLs to the new base.
- `seed.py` still reads the original hosts; use it only for the first import, not after migrating.
