"""SQLite storage for job history, schedules and SQL history."""

import json
import sqlite3
import threading
from typing import Any, Dict, List, Optional

from app.core.paths import database_file

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, state TEXT, operation TEXT,
  started REAL, ended REAL, progress REAL, error TEXT, log TEXT, pid INTEGER, meta TEXT);
CREATE TABLE IF NOT EXISTS schedules(id TEXT PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS sql_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, profile TEXT, sql TEXT, ok INTEGER, info TEXT);
"""


class Store:
    def __init__(self, path=None):
        self._db = sqlite3.connect(str(path or database_file()), check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)

    def close(self):
        with self._lock:
            self._db.close()

    def execute(self, sql: str, args=()) -> List[Dict[str, Any]]:
        with self._lock, self._db:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    # Jobs
    def save_job(self, row: Dict[str, Any]):
        cols = ("id", "name", "kind", "state", "operation", "started", "ended",
                "progress", "error", "log", "pid", "meta")
        self.execute(
            f"INSERT OR REPLACE INTO jobs({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
            [row.get(c) for c in cols])

    def jobs(self, limit=300) -> List[Dict[str, Any]]:
        return self.execute(
            "SELECT id,name,kind,state,operation,started,ended,progress,error,pid,meta "
            "FROM jobs ORDER BY started DESC LIMIT ?", (limit,))

    def job_log(self, job_id: str) -> str:
        rows = self.execute("SELECT log FROM jobs WHERE id=?", (job_id,))
        return (rows[0]["log"] or "") if rows else ""

    # Schedules
    def schedules(self) -> List[Dict[str, Any]]:
        return [json.loads(r["data"]) for r in self.execute("SELECT data FROM schedules ORDER BY id")]

    def schedule(self, sid: str) -> Optional[Dict[str, Any]]:
        rows = self.execute("SELECT data FROM schedules WHERE id=?", (sid,))
        return json.loads(rows[0]["data"]) if rows else None

    def save_schedule(self, data: Dict[str, Any]):
        self.execute("INSERT OR REPLACE INTO schedules(id,data) VALUES(?,?)",
                     (data["id"], json.dumps(data, ensure_ascii=False)))

    def delete_schedule(self, sid: str):
        self.execute("DELETE FROM schedules WHERE id=?", (sid,))

    # SQL history
    def add_sql(self, at, profile, sql, ok, info):
        self.execute("INSERT INTO sql_history(at,profile,sql,ok,info) VALUES(?,?,?,?,?)",
                     (at, profile, sql, int(ok), info))
        self.execute("DELETE FROM sql_history WHERE id <= (SELECT MAX(id) FROM sql_history) - 1000")

    def sql_history(self, limit=200):
        return self.execute("SELECT * FROM sql_history ORDER BY id DESC LIMIT ?", (limit,))
