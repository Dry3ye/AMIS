#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for cmd in node npm; do
  command -v "$cmd" >/dev/null || { echo "Install Node.js 22 with npm first."; exit 1; }
done
node -e 'if (+process.versions.node.split(".")[0] < 20) process.exit(1)' || { echo "Use Node.js 20 or newer."; exit 1; }
py=""
for candidate in "${PYTHON:-python3}" python3.12 python3.11; do
  if "$candidate" -c 'import sys; assert sys.version_info[:2] in [(3,11),(3,12)]' 2>/dev/null; then
    py="$candidate"; break
  fi
done
[[ -n "$py" ]] || { echo "Install Python 3.11 or 3.12 with venv."; exit 1; }
envdir=.venv/amis-release
if [[ ! -x "$envdir/bin/python" ]]; then
  "$py" -m venv "$envdir"
fi
python="$PWD/$envdir/bin/python"
if ! cmp -s backend/requirements.txt "$envdir/requirements.txt"; then
  "$python" -m pip install --require-hashes -r backend/requirements.txt
  "$python" -m pip check
  cp backend/requirements.txt "$envdir/requirements.txt"
fi
if ! cmp -s frontend/package-lock.json "$envdir/lock.json" || [[ ! -x frontend/node_modules/.bin/vite ]]; then
  (cd frontend && npm ci --no-audit --no-fund)
  cp frontend/package-lock.json "$envdir/lock.json"
fi
fingerprint=$("$python" - <<'PY'
from pathlib import Path
import hashlib
h=hashlib.sha256()
for p in sorted([*Path("frontend/src").rglob("*"),*Path("frontend").glob("*.*")]):
    if p.is_file():
        h.update(str(p).encode())
        h.update(p.read_bytes())
print(h.hexdigest())
PY
)
if [[ ! -f frontend/dist/index.html || "$(cat "$envdir/build" 2>/dev/null || true)" != "$fingerprint" ]]; then
  (cd frontend && npm run build)
  echo "$fingerprint" > "$envdir/build"
fi
cd backend
echo "AMIS 1.0   http://127.0.0.1:8000/studio   •   Ctrl+C to stop"
exec "$python" -m uvicorn atos.main:app --host 127.0.0.1 --port 8000 --no-access-log
