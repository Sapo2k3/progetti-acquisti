"""Persistenza SQLite: progetti, componenti, candidati, cache ricerche, impostazioni."""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from .config import DEFAULT_SETTINGS

STATUSES = ("da_cercare", "trovato", "nel_carrello", "acquistato")

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    budget REAL,
    notes TEXT DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'best',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS components (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    query TEXT NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'da_cercare',
    excluded INTEGER NOT NULL DEFAULT 0,
    locked_candidate_id INTEGER,
    selected_candidate_id INTEGER,
    last_error TEXT,
    searched_at TEXT,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id INTEGER NOT NULL REFERENCES components(id) ON DELETE CASCADE,
    asin TEXT NOT NULL,
    title TEXT NOT NULL,
    price REAL,
    currency TEXT DEFAULT 'EUR',
    rating REAL,
    review_count INTEGER,
    available INTEGER,
    availability_text TEXT,
    delivery_days INTEGER,
    is_prime INTEGER NOT NULL DEFAULT 0,
    url TEXT,
    image_url TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0,
    score REAL,
    explanation TEXT,
    fetched_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS search_cache (
    provider TEXT NOT NULL,
    query TEXT NOT NULL,
    results_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (provider, query)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Piccolo wrapper thread-safe attorno a sqlite3."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- helper ----------
    def _exec(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            self.conn.commit()
            return cur

    def _all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def _one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        rows = self._all(sql, params)
        return rows[0] if rows else None

    # ---------- progetti ----------
    def list_projects(self) -> list[dict]:
        return self._all(
            """SELECT p.*, (SELECT COUNT(*) FROM components c WHERE c.project_id = p.id) AS component_count
               FROM projects p ORDER BY p.updated_at DESC"""
        )

    def get_project(self, project_id: int) -> dict | None:
        return self._one("SELECT * FROM projects WHERE id = ?", (project_id,))

    def create_project(self, name: str, description: str = "", budget: float | None = None,
                       notes: str = "", mode: str = "best") -> dict:
        ts = now_iso()
        cur = self._exec(
            "INSERT INTO projects (name, description, budget, notes, mode, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (name, description, budget, notes, mode, ts, ts),
        )
        return self.get_project(cur.lastrowid)  # type: ignore[return-value]

    def update_project(self, project_id: int, **fields: Any) -> dict | None:
        allowed = {"name", "description", "budget", "notes", "mode"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if sets:
            cols = ", ".join(f"{k} = ?" for k in sets)
            self._exec(f"UPDATE projects SET {cols}, updated_at = ? WHERE id = ?",
                       (*sets.values(), now_iso(), project_id))
        return self.get_project(project_id)

    def touch_project(self, project_id: int) -> None:
        self._exec("UPDATE projects SET updated_at = ? WHERE id = ?", (now_iso(), project_id))

    def delete_project(self, project_id: int) -> None:
        self._exec("DELETE FROM projects WHERE id = ?", (project_id,))

    # ---------- componenti ----------
    def list_components(self, project_id: int) -> list[dict]:
        return self._all("SELECT * FROM components WHERE project_id = ? ORDER BY position, id", (project_id,))

    def get_component(self, component_id: int) -> dict | None:
        return self._one("SELECT * FROM components WHERE id = ?", (component_id,))

    def add_component(self, project_id: int, query: str, quantity: int = 1) -> dict:
        pos = self._one("SELECT COALESCE(MAX(position), 0) + 1 AS p FROM components WHERE project_id = ?",
                        (project_id,))["p"]  # type: ignore[index]
        cur = self._exec(
            "INSERT INTO components (project_id, query, quantity, position, created_at) VALUES (?,?,?,?,?)",
            (project_id, query, quantity, pos, now_iso()),
        )
        self.touch_project(project_id)
        return self.get_component(cur.lastrowid)  # type: ignore[return-value]

    def update_component(self, component_id: int, **fields: Any) -> dict | None:
        allowed = {"query", "quantity", "status", "excluded", "locked_candidate_id",
                   "selected_candidate_id", "last_error", "searched_at"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if "status" in sets and sets["status"] not in STATUSES:
            raise ValueError(f"Stato non valido: {sets['status']}")
        if sets:
            cols = ", ".join(f"{k} = ?" for k in sets)
            self._exec(f"UPDATE components SET {cols} WHERE id = ?", (*sets.values(), component_id))
        return self.get_component(component_id)

    def delete_component(self, component_id: int) -> None:
        self._exec("DELETE FROM components WHERE id = ?", (component_id,))

    # ---------- candidati ----------
    def list_candidates(self, component_id: int) -> list[dict]:
        rows = self._all("SELECT * FROM candidates WHERE component_id = ? ORDER BY score DESC, id",
                         (component_id,))
        for r in rows:
            r["is_prime"] = bool(r["is_prime"])
            r["is_demo"] = bool(r["is_demo"])
            r["available"] = None if r["available"] is None else bool(r["available"])
        return rows

    def get_candidate(self, candidate_id: int) -> dict | None:
        return self._one("SELECT * FROM candidates WHERE id = ?", (candidate_id,))

    def replace_candidates(self, component_id: int, candidates: list[dict]) -> None:
        ts = now_iso()
        with self._lock:
            self.conn.execute("DELETE FROM candidates WHERE component_id = ?", (component_id,))
            for c in candidates:
                self.conn.execute(
                    """INSERT INTO candidates (component_id, asin, title, price, currency, rating, review_count,
                       available, availability_text, delivery_days, is_prime, url, image_url, is_demo,
                       score, explanation, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (component_id, c["asin"], c["title"], c.get("price"), c.get("currency", "EUR"),
                     c.get("rating"), c.get("review_count"),
                     None if c.get("available") is None else int(bool(c["available"])),
                     c.get("availability_text"), c.get("delivery_days"), int(bool(c.get("is_prime"))),
                     c.get("url"), c.get("image_url"), int(bool(c.get("is_demo"))),
                     c.get("score"), c.get("explanation"), ts),
                )
            self.conn.execute(
                "UPDATE components SET locked_candidate_id = NULL, selected_candidate_id = NULL WHERE id = ?",
                (component_id,),
            )
            self.conn.commit()

    def update_candidate_score(self, candidate_id: int, score: float, explanation: str) -> None:
        self._exec("UPDATE candidates SET score = ?, explanation = ? WHERE id = ?",
                   (score, explanation, candidate_id))

    # ---------- cache ----------
    def cache_get(self, provider: str, query: str, max_age_hours: float) -> list[dict] | None:
        row = self._one("SELECT * FROM search_cache WHERE provider = ? AND query = ?", (provider, query))
        if not row:
            return None
        created = datetime.fromisoformat(row["created_at"])
        if datetime.now(timezone.utc) - created > timedelta(hours=max_age_hours):
            return None
        return json.loads(row["results_json"])

    def cache_put(self, provider: str, query: str, results: list[dict]) -> None:
        self._exec(
            "INSERT OR REPLACE INTO search_cache (provider, query, results_json, created_at) VALUES (?,?,?,?)",
            (provider, query, json.dumps(results, ensure_ascii=False), now_iso()),
        )

    def cache_clear(self) -> int:
        return self._exec("DELETE FROM search_cache").rowcount

    # ---------- impostazioni ----------
    def get_settings(self) -> dict[str, float]:
        values = dict(DEFAULT_SETTINGS)
        for row in self._all("SELECT key, value FROM settings"):
            if row["key"] in values:
                try:
                    values[row["key"]] = float(row["value"])
                except ValueError:
                    pass
        return values

    def save_settings(self, updates: dict[str, Any]) -> dict[str, float]:
        for key, value in updates.items():
            if key in DEFAULT_SETTINGS:
                self._exec("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(float(value))))
        return self.get_settings()
