"""Compare every served feed with the cached live source in seed_data/live/ (run after seeding)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import SessionLocal  # noqa: E402
from app.serialize import build_feed  # noqa: E402
from seed import load_json  # noqa: E402

LIVE = Path(__file__).resolve().parent.parent / "seed_data" / "live"
failed = 0
with SessionLocal() as session:
    for path in sorted(LIVE.glob("*.json")):
        expected = load_json(path.read_text(encoding="utf-8"), path.stem)
        actual = build_feed(session, path.stem)
        if path.stem == "wallpapers":  # numeric diywall_color values are served as strings
            for cat in expected:
                for it in cat["items"]:
                    if isinstance(it.get("diywall_color"), int):
                        it["diywall_color"] = str(it["diywall_color"])
        ok = actual == expected
        failed += not ok
        detail = ""
        if not ok:
            for i, (a, e) in enumerate(zip(actual, expected)):
                if a != e:
                    detail = f" first diff at index {i}: {json.dumps(a)[:200]} vs {json.dumps(e)[:200]}"
                    break
            else:
                detail = f" length {len(actual)} vs {len(expected)}"
        print(f"{'OK  ' if ok else 'DIFF'} {path.stem}: {len(actual)} items{detail}")
sys.exit(1 if failed else 0)
