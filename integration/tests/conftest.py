import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for component in ("controller", "discovery", "verification", "product", "warden"):
    sys.path.insert(0, str(ROOT / "components" / component))
# Resolve the repository's benchmark tools before Product's separate fixture package.
sys.path.insert(0, str(ROOT))
