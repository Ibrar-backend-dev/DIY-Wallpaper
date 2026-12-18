#!/usr/bin/env bash
# Usage: ./run.sh [-Background] [-Reseed] [-BindHost 0.0.0.0] [-Port 8000] [-Workers 1]
set -euo pipefail
cd "$(dirname "$0")"
BG=0; RESEED=0; HOST=127.0.0.1; PORT=8000; WORKERS=1
while [ $# -gt 0 ]; do
  case "$1" in
    -Background) BG=1 ;;
    -Reseed) RESEED=1 ;;
    -BindHost) HOST="$2"; shift ;;
    -Port) PORT="$2"; shift ;;
    -Workers) WORKERS="$2"; shift ;;
    *) echo "Unknown option $1"; exit 1 ;;
  esac
  shift
done
case "$WORKERS" in
  ''|*[!0-9]*) echo "-Workers must be a positive integer"; exit 1 ;;
esac
if [ "$WORKERS" -lt 1 ]; then echo "-Workers must be at least 1"; exit 1; fi
mkdir -p data
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
.venv/bin/python -m alembic upgrade head
if [ "$RESEED" = 1 ]; then .venv/bin/python seed.py --reseed; else .venv/bin/python seed.py; fi
CMD=(.venv/bin/python -m uvicorn app.main:app --host "$HOST" --port "$PORT" --workers "$WORKERS")
if [ "$BG" = 1 ]; then
  nohup "${CMD[@]}" > data/server.log 2>&1 &
  echo $! > data/server.pid
  echo "Running in background (PID $(cat data/server.pid)), log: data/server.log"
else
  exec "${CMD[@]}"
fi
