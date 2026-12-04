"""Copy the packaged JSON Schemas to the top-level schemas/ directory."""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "src" / "skillfusion" / "schemas").glob("*.schema.json"):
    shutil.copy2(p, ROOT / "schemas" / p.name)
    print("synced", p.name)
