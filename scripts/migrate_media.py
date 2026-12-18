"""Move every externally hosted file referenced by the feeds and app config into WS_MEDIA_DIR.

  python scripts/migrate_media.py --dry-run          # count files, show planned paths, change nothing
  python scripts/migrate_media.py                    # download, rewrite stored URLs, write the manifest
  python scripts/migrate_media.py --rebase http://old-host:8000   # after moving servers: switch media URLs to WS_PUBLIC_BASE_URL

Source hosts come from seed_data/sources.json (add more with --host). Files are stored under
WS_MEDIA_DIR/<original path>; stored values become WS_PUBLIC_BASE_URL/media/<original path>, the same form admin uploads use.
Downloads are resumable: files already present are skipped, so the script can simply be run again.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
from sqlalchemy import JSON, String, Text, bindparam, select, update  # noqa: E402

from app import config  # noqa: E402
from app.db import URL_FEED_KEYS, AppConfig, Base, SessionLocal, init_db  # noqa: E402
from app.media import media_url  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
URL_TAIL = r"[^\s\"\\<>,]+"
USER_AGENT = "Mozilla/5.0 (compatible; media-migration/1.0)"


def source_hosts(extra=()) -> list[str]:
    sources = json.loads((ROOT / "seed_data" / "sources.json").read_text(encoding="utf-8"))
    hosts = {urlsplit(u).hostname for u in sources.values()} | set(extra)
    return sorted(h for h in hosts if h)


def url_pattern(hosts) -> re.Pattern:
    return re.compile(r"https?://(?:%s)/" % "|".join(re.escape(h) for h in hosts) + URL_TAIL)


def map_value(value, fn):
    """Apply fn to every string inside a str / list / dict value."""
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, list):
        return [map_value(v, fn) for v in value]
    if isinstance(value, dict):
        return {k: map_value(v, fn) for k, v in value.items()}
    return value


def text_columns():
    for table in Base.metadata.sorted_tables:
        pk = list(table.primary_key.columns)
        for col in table.columns:
            if isinstance(col.type, (String, Text, JSON)) and col not in pk:
                yield table, pk, col


def iter_values(session):
    for table, pk, col in text_columns():
        for row in session.execute(select(*pk, col)):
            yield table, pk, col, row[:-1], row[-1]


def relative_path(url: str) -> str:
    parts = urlsplit(url)
    rel = unquote(parts.path).lstrip("/")
    segments = [s for s in rel.split("/") if s not in ("", ".", "..")]
    rel = "/".join(segments)
    if parts.query:
        path = Path(rel)
        rel = str(path.with_name(f"{path.stem}_{hashlib.sha1(parts.query.encode()).hexdigest()[:8]}{path.suffix}"))
    return rel


def plan_paths(urls) -> dict[str, str]:
    """url -> relative path; names that differ only by letter case get a short suffix so the tree also works on Windows."""
    taken: dict[str, str] = {}
    out = {}
    for url in sorted(urls):
        rel = relative_path(url)
        if taken.get(rel.lower(), url) != url:
            path = Path(rel)
            rel = str(path.with_name(f"{path.stem}_{hashlib.sha1(url.encode()).hexdigest()[:6]}{path.suffix}"))
        taken[rel.lower()] = url
        out[url] = rel
    return out


def download(client: httpx.Client, url: str, target: Path, retries: int = 4) -> tuple[str, int]:
    if target.exists() and target.stat().st_size > 0:
        return "cached", target.stat().st_size
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    error = ""
    for attempt in range(retries):
        try:
            with client.stream("GET", url) as resp:
                if resp.status_code == 404:
                    return "missing (404)", 0
                resp.raise_for_status()
                expected = int(resp.headers.get("content-length", 0)) if not resp.headers.get("content-encoding") else 0
                size = 0
                with part.open("wb") as fh:
                    for chunk in resp.iter_bytes(65536):
                        fh.write(chunk)
                        size += len(chunk)
            if expected and size != expected:
                raise IOError(f"short read {size}/{expected}")
            part.replace(target)
            return "downloaded", size
        except (httpx.HTTPError, IOError) as exc:
            error = str(exc)[:80] or type(exc).__name__
            time.sleep(1.5 * (attempt + 1))
    part.unlink(missing_ok=True)
    return f"failed ({error})", 0


def fetch_all(urls, paths, workers: int, fetch):
    results = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {u: pool.submit(fetch, u, config.MEDIA_DIR / paths[u]) for u in urls}
        for i, (url, fut) in enumerate(futures.items(), 1):
            results[url] = fut.result()
            if i % 5000 == 0:
                print(f"  {i}/{len(futures)} files", flush=True)
    return results


def blank_feed_urls(session) -> int:
    """Feed-URL config keys now mean 'this server's own feed' (blank value)."""
    rows = session.scalars(select(AppConfig).where(AppConfig.key.in_(list(URL_FEED_KEYS)), AppConfig.value != "")).all()
    for row in rows:
        row.value = ""
    return len(rows)


def rewrite_db(session, mapping: dict[str, str], pattern: re.Pattern) -> int:
    def swap(text: str) -> str:
        return pattern.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)

    changed = 0
    for table, pk, col in text_columns():
        batch = []
        for row in session.execute(select(*pk, col)):
            old = row[-1]
            new = map_value(old, swap)
            if new != old:
                batch.append({**{f"k{i}": v for i, v in enumerate(row[:-1])}, "new": new})
        if batch:
            cond = [c == bindparam(f"k{i}") for i, c in enumerate(pk)]
            session.connection().execute(update(table).where(*cond).values({col.name: bindparam("new")}), batch)
            changed += len(batch)
    return changed


def rebase(session, old_base: str) -> int:
    old = old_base.rstrip("/") + "/media/"
    new = config.PUBLIC_BASE_URL + "/media/"
    if old == new:
        return 0
    pattern = re.compile(re.escape(old) + URL_TAIL)
    mapping = {}
    for *_k, value in iter_values(session):
        map_value(value, lambda s: mapping.update({m: new + m[len(old):] for m in pattern.findall(s)}) or s)
    return rewrite_db(session, mapping, pattern)


def zip_references(path: Path, pattern: re.Pattern) -> int:
    hits = 0
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.filename.lower().endswith((".json", ".xml", ".txt")) and info.file_size < 5_000_000:
                    hits += len(pattern.findall(zf.read(info).decode("utf-8", "ignore")))
    except zipfile.BadZipFile:
        pass
    return hits


def run(hosts, workers=12, dry_run=False, fetch=None, manifest=None, rebase_from=None) -> dict:
    init_db()
    pattern = url_pattern(hosts)
    summary = {"urls": 0, "ok": 0, "failed": 0, "bytes": 0, "rows_rewritten": 0, "nested_urls": 0, "zip_refs": 0}
    with SessionLocal() as session:
        if rebase_from:
            summary["rows_rewritten"] = rebase(session, rebase_from)
            session.commit()
            return summary
        if not dry_run:
            summary["feed_keys_blanked"] = blank_feed_urls(session)
            session.commit()
        urls: set[str] = set()
        for *_k, value in iter_values(session):
            map_value(value, lambda s: urls.update(pattern.findall(s)) or s)
        paths = plan_paths(urls)
        summary["urls"] = len(urls)
        if dry_run:
            for url in sorted(urls)[:10]:
                print(f"  {url} -> {media_url(quote(paths[url]))}")
            return summary
        client = httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT},
                              limits=httpx.Limits(max_connections=workers, max_keepalive_connections=workers))
        fetch = fetch or (lambda u, t: download(client, u, t))
        results = fetch_all(sorted(urls), paths, workers, fetch)
        # JSON files and zips downloaded above may reference more files on the same hosts.
        pending = [u for u in results if paths[u].lower().endswith(".json") and results[u][0] in ("downloaded", "cached")]
        for _round in range(3):
            nested = set()
            for u in pending:
                nested.update(pattern.findall((config.MEDIA_DIR / paths[u]).read_text(encoding="utf-8", errors="ignore")))
            nested -= set(results)
            if not nested:
                break
            paths.update({n: relative_path(n) for n in nested})
            results.update(fetch_all(sorted(nested), paths, workers, fetch))
            pending = [u for u in nested if paths[u].lower().endswith(".json") and results[u][0] in ("downloaded", "cached")]
            summary["nested_urls"] += len(nested)
        # Files the old host answers 404 for are repointed too (they were already broken); the manifest lists them.
        mapping = {u: media_url(quote(paths[u])) for u, (status, _s) in results.items()
                   if status in ("downloaded", "cached") or status.startswith("missing")}
        for u in results:
            if u in mapping and paths[u].lower().endswith(".json"):
                f = config.MEDIA_DIR / paths[u]
                text = f.read_text(encoding="utf-8", errors="ignore")
                new = pattern.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)
                if new != text:
                    f.write_text(new, encoding="utf-8")
            elif u in mapping and paths[u].lower().endswith(".zip"):
                summary["zip_refs"] += zip_references(config.MEDIA_DIR / paths[u], pattern)
        summary["rows_rewritten"] = rewrite_db(session, mapping, pattern)
        session.commit()
    manifest = Path(manifest or config.DATA_DIR / "media_manifest.csv")
    with manifest.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["old_url", "new_path", "size", "status"])
        for u in sorted(results):
            status, size = results[u]
            writer.writerow([u, f"media/{paths[u]}", size, status])
    ok = [r for r in results.values() if r[0] in ("downloaded", "cached")]
    summary.update(ok=len(ok), missing=sum(r[0].startswith("missing") for r in results.values()),
                   failed=sum(r[0].startswith("failed") for r in results.values()), bytes=sum(s for _st, s in ok), manifest=str(manifest))
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="scan and plan only")
    ap.add_argument("--host", action="append", default=[], help="extra source host to migrate")
    ap.add_argument("--workers", type=int, default=12, help="parallel downloads (default 12)")
    ap.add_argument("--manifest", help="manifest CSV path (default WS_DATA_DIR/media_manifest.csv)")
    ap.add_argument("--rebase", metavar="OLD_BASE_URL", help="rewrite media URLs from an old WS_PUBLIC_BASE_URL to the current one")
    args = ap.parse_args(argv)
    summary = run(source_hosts(args.host), args.workers, args.dry_run, manifest=args.manifest, rebase_from=args.rebase)
    print(json.dumps(summary, indent=2))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
