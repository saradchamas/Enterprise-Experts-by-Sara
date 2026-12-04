"""Opt-in local execution history (SQLite, stdlib) used to nudge skill matching.

* Disabled by default; nothing is recorded unless ``history.enabled`` is true.
* Stores only non-sensitive metrics: task category, skill names, durations, retry counts,
  validation outcome, failure category, user-confirmed outcome. Never inputs or outputs.
* Never leaves the machine and never influences security policy.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY,
  ts REAL NOT NULL,
  category TEXT NOT NULL,
  skills TEXT NOT NULL,
  status TEXT NOT NULL,
  duration_s REAL NOT NULL,
  retries INTEGER NOT NULL,
  validation TEXT,
  failure_category TEXT,
  user_outcome TEXT
);
CREATE TABLE IF NOT EXISTS steps (
  run_id TEXT NOT NULL,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  duration_s REAL NOT NULL,
  attempts INTEGER NOT NULL,
  status TEXT NOT NULL
);
"""

MAX_BOOST = 0.2


class History:
    def __init__(self, path: Path, enabled: bool) -> None:
        self.path = path
        self.enabled = enabled

    def _conn(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path)
        conn.executescript(SCHEMA)
        return conn

    def record(self, run: dict[str, Any], category: str, node_names: dict[str, str] | None = None) -> bool:
        """``node_names`` maps node id -> skill or adapter name (what matching and planning rank)."""
        if not self.enabled:
            return False
        names = node_names or {}
        nodes = run.get("nodes", {})
        skills = sorted({names.get(n, n) for n, s in nodes.items() if s.get("mode") in ("deterministic", "claude")})
        retries = sum(max(0, int(s.get("attempts", 0)) - 1) for s in nodes.values())
        failed = [s.get("error", "") for s in nodes.values() if s.get("status") == "failed"]
        failure = _categorise(failed[0]) if failed else None
        val = run.get("validation") or {}
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (run["run_id"], time.time(), category, json.dumps(skills), run["status"],
                       float(run.get("elapsed_s", 0.0)), retries,
                       "passed" if val.get("passed") else ("failed" if val else None), failure, None))
            c.execute("DELETE FROM steps WHERE run_id=?", (run["run_id"],))
            for nid, s in nodes.items():
                if s.get("mode") not in ("deterministic", "adapter") or s.get("status") not in ("completed", "failed"):
                    continue
                dur = max(0.0, float(s.get("ended") or 0) - float(s.get("started") or 0))
                c.execute("INSERT INTO steps VALUES (?,?,?,?,?,?)",
                          (run["run_id"], names.get(nid, nid), s["mode"], dur, int(s.get("attempts", 0)),
                           s["status"]))
        return True

    def step_stats(self) -> dict[str, dict[str, float]]:
        """Per skill/adapter: runs, average seconds, failure rate, average attempts."""
        if not self.enabled or not self.path.is_file():
            return {}
        out: dict[str, dict[str, float]] = {}
        with self._conn() as c:
            for name, n, avg_s, fails, avg_att in c.execute(
                    "SELECT name, COUNT(*), AVG(duration_s), SUM(status='failed'), AVG(attempts) "
                    "FROM steps GROUP BY name"):
                out[name] = {"runs": n, "avg_s": round(avg_s or 0.0, 4), "fail_rate": round((fails or 0) / n, 3),
                             "avg_attempts": round(avg_att or 0.0, 2)}
        return out

    def feedback(self, run_id: str, outcome: str) -> bool:
        if outcome not in ("good", "bad"):
            raise ValueError("outcome must be 'good' or 'bad'")
        if not self.path.is_file():
            return False
        with self._conn() as c:
            cur = c.execute("UPDATE runs SET user_outcome=? WHERE run_id=?", (outcome, run_id))
            return cur.rowcount > 0

    def boosts(self, category: str) -> dict[str, float]:
        """Per-skill adjustment in [-MAX_BOOST, MAX_BOOST] from past runs of this category."""
        if not self.enabled or not self.path.is_file():
            return {}
        stats: dict[str, list[int]] = {}
        with self._conn() as c:
            for skills, status, outcome in c.execute(
                    "SELECT skills, status, user_outcome FROM runs WHERE category=?", (category,)):
                good = (status == "completed" and outcome != "bad") or outcome == "good"
                for s in json.loads(skills):
                    stats.setdefault(s, [0, 0])
                    stats[s][0 if good else 1] += 1
        out = {}
        for s, (g, b) in stats.items():
            n = g + b
            out[s] = round(MAX_BOOST * (g - b) / max(n, 3), 4)
        return out

    def rows(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        with self._conn() as c:
            cur = c.execute("SELECT * FROM runs ORDER BY ts DESC LIMIT ?", (limit,))
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]

    def clear(self) -> bool:
        if self.path.is_file():
            self.path.unlink()
            return True
        return False


def _categorise(err: str) -> str:
    e = err.lower()
    if "timed out" in e:
        return "timeout"
    if "contract" in e or "schema" in e:
        return "contract"
    if "approval" in e:
        return "approval"
    if "not found" in e or "missing" in e:
        return "missing-input"
    return "step-error"


def task_category(goals: list[str]) -> str:
    return "+".join(sorted(goals)) or "unknown"
