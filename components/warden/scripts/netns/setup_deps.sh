#!/bin/bash
# One-time: install the Warden runtime dependencies for LINUX into a directory outside the repo.
# No root, no Docker. Uses pip's official wheel from PyPI run straight from the zip.
set -euo pipefail
DEPS="${KESTREL_WSL_DEPS:-$HOME/kestrel-warden-deps}"
LOCK="$(dirname "$0")/../../requirements.lock"
mkdir -p "$DEPS"
if [ ! -d "$DEPS/pip_bootstrap" ]; then
  mkdir -p "$DEPS/pip_bootstrap"
  python3 - "$DEPS/pip_bootstrap" <<'PY'
import json, sys, urllib.request
meta = json.load(urllib.request.urlopen("https://pypi.org/pypi/pip/json", timeout=30))
whl = next(u for u in meta["urls"] if u["filename"].endswith("py3-none-any.whl"))
data = urllib.request.urlopen(whl["url"], timeout=60).read()
import hashlib
assert hashlib.sha256(data).hexdigest() == whl["digests"]["sha256"], "pip wheel digest mismatch"
open(f"{sys.argv[1]}/{whl['filename']}", "wb").write(data)
print("fetched", whl["filename"])
PY
fi
# runtime dependencies only (no pytest/ruff/colorama); versions pinned by requirements.lock
grep -Ev '^(pytest|ruff|iniconfig|pluggy|Pygments|colorama|packaging)==' "$LOCK" > "$DEPS/runtime.lock"
WHL=$(ls "$DEPS"/pip_bootstrap/pip-*.whl | head -1)
python3 "$WHL/pip" install --quiet --target "$DEPS/site" -r "$DEPS/runtime.lock"
PYTHONPATH="$DEPS/site" python3 -c "import fastapi, uvicorn, httpx, pydantic; print('deps ok', pydantic.VERSION)"
