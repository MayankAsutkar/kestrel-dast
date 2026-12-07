import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
for component in ("controller", "discovery", "verification", "product", "warden"):
    sys.path.insert(0, str(ROOT / "components" / component))
