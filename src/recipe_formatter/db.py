"""SQLite storage for recipes.

Each row keeps the text exactly as pasted (``source_text``) alongside the
edited card structure (``structure``), so a recipe can always be re-parsed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL DEFAULT '',
    source_text TEXT    NOT NULL DEFAULT '',
    structure   TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS recipes_title ON recipes(title COLLATE NOCASE);
"""


@dataclass
class StoredRecipe:
    id: int
    title: str
    source_text: str
    structure: str
    created_at: str
    updated_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RecipeStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def create(self, title: str, source_text: str, structure: str) -> StoredRecipe:
        now = _now()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO recipes (title, source_text, structure, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (title, source_text, structure, now, now),
            )
        return self.get(cur.lastrowid)  # type: ignore[return-value]

    def get(self, recipe_id: int) -> StoredRecipe | None:
        row = self._conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        return StoredRecipe(**dict(row)) if row else None

    def list(self, query: str = "") -> list[StoredRecipe]:
        if query:
            like = f"%{query}%"
            rows = self._conn.execute(
                "SELECT * FROM recipes WHERE title LIKE ? OR structure LIKE ? "
                "ORDER BY title COLLATE NOCASE, id",
                (like, like),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM recipes ORDER BY title COLLATE NOCASE, id"
            ).fetchall()
        return [StoredRecipe(**dict(r)) for r in rows]

    def update(
        self,
        recipe_id: int,
        *,
        title: str | None = None,
        source_text: str | None = None,
        structure: str | None = None,
    ) -> StoredRecipe | None:
        fields = {k: v for k, v in
                  (("title", title), ("source_text", source_text), ("structure", structure))
                  if v is not None}
        if not fields:
            return self.get(recipe_id)
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self._conn:
            cur = self._conn.execute(
                f"UPDATE recipes SET {sets} WHERE id = ?", (*fields.values(), recipe_id)
            )
        return self.get(recipe_id) if cur.rowcount else None

    def delete(self, recipe_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
        return cur.rowcount > 0
