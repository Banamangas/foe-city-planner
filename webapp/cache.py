from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading


class CityCache:
    def __init__(self, db_path: str = ":memory:"):
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._lock = threading.Lock()
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS cities (
                id TEXT PRIMARY KEY,
                payload BLOB NOT NULL,
                buildings TEXT NOT NULL,
                region_cells INTEGER,
                road_estimate INTEGER,
                created_at TEXT DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS layouts (
                id TEXT PRIMARY KEY,
                city_id TEXT NOT NULL,
                k INTEGER,
                achieved INTEGER,
                layout TEXT NOT NULL,
                roads_count INTEGER,
                created_at TEXT DEFAULT (datetime('now'))
            );
        """)
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(cities)")}
        if "upload_revision" not in cols:
            self._conn.execute("ALTER TABLE cities ADD COLUMN upload_revision TEXT")
        if "population_inputs" not in cols:
            self._conn.execute("ALTER TABLE cities ADD COLUMN population_inputs TEXT")
        if "edits" not in cols:   # databases created before plan E
            self._conn.execute("ALTER TABLE cities ADD COLUMN edits TEXT")
        if "name" not in cols:    # databases created before plan X
            self._conn.execute("ALTER TABLE cities ADD COLUMN name TEXT")
        self._conn.commit()

    def store_city(self, city_id: str, payload: bytes,
                   buildings: list[dict], region_cells: int,
                   road_estimate: int, name: str | None = None) -> str:
        revision = secrets.token_hex(16).upper()
        with self._lock:
            # Upsert, not REPLACE: re-loading the same file keeps its saved edits
            # (and its file name when the reload does not say one).
            self._conn.execute(
                "INSERT INTO cities (id, payload, buildings, region_cells, road_estimate, name, upload_revision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "population_inputs = CASE WHEN cities.payload = excluded.payload "
                "THEN cities.population_inputs END, "
                "upload_revision = excluded.upload_revision, "
                "payload = excluded.payload, buildings = excluded.buildings, "
                "region_cells = excluded.region_cells, road_estimate = excluded.road_estimate, "
                "name = COALESCE(excluded.name, cities.name)",
                (city_id, payload, json.dumps(buildings), region_cells, road_estimate, name, revision)
            )
            self._conn.commit()
        return revision

    def revision(self) -> tuple[int, int]:
        """Cheap invalidation token for local writes and other SQLite connections."""
        with self._lock:
            return self._conn.total_changes, self._conn.execute("PRAGMA data_version").fetchone()[0]

    def get_city(self, city_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM cities WHERE id = ?", (city_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "payload": json.loads(row["payload"]),
            "upload_revision": row["upload_revision"],
            "population_inputs": json.loads(row["population_inputs"]) if row["population_inputs"] else None,
            "buildings": json.loads(row["buildings"]),
            "region_cells": row["region_cells"],
            "road_estimate": row["road_estimate"],
            "created_at": row["created_at"],
            "edits": json.loads(row["edits"]) if row["edits"] else None,
            "name": row["name"],
        }

    def save_population(self, city_id: str, revision: str, inputs: dict | None) -> str | None:
        """Atomically invalidate old forms and previews, keeping the edit draft."""
        updated = secrets.token_hex(16).upper()
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE cities SET population_inputs = ?, upload_revision = ? "
                "WHERE id = ? AND upload_revision = ?",
                (json.dumps(inputs) if inputs else None, updated, city_id, revision))
            self._conn.commit()
            return updated if cursor.rowcount == 1 else None

    def get_population(self, city_id, revision):
        with self._lock:
            row = self._conn.execute(
                "SELECT population_inputs FROM cities WHERE id = ? AND upload_revision = ?",
                (city_id, revision)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

    def get_edits(self, city_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT edits FROM cities WHERE id = ?", (city_id,)).fetchone()
        return json.loads(row["edits"]) if row is not None and row["edits"] else None

    def save_edits(self, city_id: str, edits: dict, upload_revision: str | None) -> bool:
        """Only write against the exact upload that passed validation."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE cities SET edits = ? WHERE id = ? AND upload_revision IS ?",
                (json.dumps(edits) if edits else None, city_id, upload_revision))
            self._conn.commit()
            return cursor.rowcount == 1

    def list_cities(self) -> list[dict]:
        """Newest first. `label` is the uploaded file's stem; when several
        cities share it, the oldest keeps it bare and later ones get _2, _3..."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, name, region_cells, road_estimate, created_at FROM cities "
                "ORDER BY created_at, rowid"
            ).fetchall()
        seen: dict[str, int] = {}
        out = []
        for r in rows:
            stem = os.path.splitext(os.path.basename(r["name"] or ""))[0]
            if stem:
                seen[stem] = seen.get(stem, 0) + 1
                label = stem if seen[stem] == 1 else f"{stem}_{seen[stem]}"
            else:
                label = f"city {r['id'][:8]}"
            out.append({"id": r["id"], "label": label, "region_cells": r["region_cells"],
                        "road_estimate": r["road_estimate"], "created_at": r["created_at"]})
        return out[::-1]

    def store_layout(self, layout_id: str, city_id: str, k: int,
                     achieved: int, layout: dict, roads_count: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO layouts (id, city_id, k, achieved, layout, roads_count) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (layout_id, city_id, k, achieved, json.dumps(layout), roads_count)
            )
            self._conn.commit()

    def get_layout(self, layout_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM layouts WHERE id = ?", (layout_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"], "city_id": row["city_id"],
            "k": row["k"], "achieved": row["achieved"],
            "layout": json.loads(row["layout"]),
            "roads_count": row["roads_count"],
            "created_at": row["created_at"],
        }

    def list_layouts(self, city_id: str | None = None) -> list[dict]:
        with self._lock:
            if city_id is not None:
                rows = self._conn.execute(
                    "SELECT id, city_id, k, achieved, roads_count, created_at "
                    "FROM layouts WHERE city_id = ? ORDER BY created_at DESC",
                    (city_id,)
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT id, city_id, k, achieved, roads_count, created_at "
                    "FROM layouts ORDER BY created_at DESC"
                ).fetchall()
        return [{"id": r["id"], "city_id": r["city_id"], "k": r["k"],
                 "achieved": r["achieved"], "roads_count": r["roads_count"],
                 "created_at": r["created_at"]}
                for r in rows]

    def delete_layout(self, layout_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM layouts WHERE id = ?", (layout_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def keep_only_city(self, city_id: str) -> None:
        """Delete every other city and every layout not of this city."""
        with self._lock:
            self._conn.execute("DELETE FROM cities WHERE id != ?", (city_id,))
            self._conn.execute("DELETE FROM layouts WHERE city_id != ?", (city_id,))
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
