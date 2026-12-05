"""Keep pytest-created SQLite files inside the writable component workspace."""

import tempfile
from pathlib import Path

temp_root = Path(__file__).resolve().parents[1] / ".tmp"
temp_root.mkdir(exist_ok=True)
tempfile.tempdir = str(temp_root)
