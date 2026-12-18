"""Optional transition tool: point the app's Firebase Remote Config feed-URL keys at this backend.

Only the feed-URL keys are changed; every other key is left as it is. The update uses the
template ETag (If-Match), so a concurrent change makes it fail instead of overwriting.

  python scripts/switch_remote_config.py --credentials sa.json --project my-project \
      --base https://api.example.com --dry-run
"""
import argparse
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import URL_FEED_KEYS  # noqa: E402

SCOPE = "https://www.googleapis.com/auth/firebase.remoteconfig"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--credentials", required=True, help="Service account JSON file")
    parser.add_argument("--project", required=True, help="Firebase project id")
    parser.add_argument("--base", required=True, help="Public base URL of this backend")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    from google.auth.transport.requests import Request  # noqa: PLC0415
    from google.oauth2 import service_account  # noqa: PLC0415

    creds = service_account.Credentials.from_service_account_file(args.credentials, scopes=[SCOPE])
    creds.refresh(Request())
    url = f"https://firebaseremoteconfig.googleapis.com/v1/projects/{args.project}/remoteConfig"
    headers = {"Authorization": f"Bearer {creds.token}", "Accept-Encoding": "gzip"}
    resp = httpx.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    etag = resp.headers["etag"]
    template = resp.json()
    params = template.setdefault("parameters", {})
    base = args.base.rstrip("/")
    for key, feed in URL_FEED_KEYS.items():
        new_url = f"{base}/api/wallstudio/public/feeds/{feed}.json"
        old = params.get(key, {}).get("defaultValue", {}).get("value")
        print(f"{key}: {old} -> {new_url}")
        params.setdefault(key, {})["defaultValue"] = {"value": new_url}
    if args.dry_run:
        print(f"Dry run: nothing published (etag {etag}).")
        return
    put = httpx.put(url, json=template, timeout=30,
                    headers={**headers, "If-Match": etag, "Content-Type": "application/json; UTF-8"})
    put.raise_for_status()
    print(f"Published, new etag {put.headers.get('etag')}")


if __name__ == "__main__":
    main()
