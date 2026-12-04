from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_top_level_schemas_match_packaged():
    for name in ("capability-manifest", "ir"):
        packaged = (ROOT / "src" / "skillfusion" / "schemas" / f"{name}.schema.json").read_text()
        public = (ROOT / "schemas" / f"{name}.schema.json").read_text()
        assert packaged == public, f"schemas/{name}.schema.json is out of sync (run scripts/sync_schemas.py)"
