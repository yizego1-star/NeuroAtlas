"""Fixed public marker panel and literature cards."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIBRARY = json.loads((ROOT / "library.json").read_text(encoding="utf-8"))
GROUPS = LIBRARY["groups"]
MARKERS = frozenset(gene for group in GROUPS for gene in group["genes"])
