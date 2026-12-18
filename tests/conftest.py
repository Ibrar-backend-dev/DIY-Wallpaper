import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="ws_test_")
os.environ["WS_DATA_DIR"] = _tmp
os.environ["WS_DATABASE_URL"] = f"sqlite:///{_tmp}/test.sqlite3"
os.environ["WS_ADMIN_USERNAME"] = "admin"
os.environ["WS_ADMIN_PASSWORD"] = "test-pass"
os.environ["WS_PUBLIC_BASE_URL"] = "http://testserver"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
