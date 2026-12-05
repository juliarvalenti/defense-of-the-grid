"""SQLite storage for accounts, profiles and match history."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    pid          TEXT PRIMARY KEY,
    platform_id  TEXT UNIQUE,          -- e.g. Steam ID sent at login
    display_name TEXT NOT NULL,
    created_at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS profiles (
    pid          TEXT PRIMARY KEY REFERENCES accounts(pid),
    data         TEXT NOT NULL DEFAULT '{}',   -- client_data blob from user/sync_client_data
    updated_at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS matches (
    match_id     TEXT PRIMARY KEY,
    p1           TEXT NOT NULL,
    p2           TEXT NOT NULL,
    winner_slot  INTEGER,                      -- NULL for draws and aborted matches
    network_type INTEGER,                      -- ArenaProtocol.NetworkType that was used
    started_at   INTEGER NOT NULL,
    ended_at     INTEGER
);
"""


class Database:
    def __init__(self, path: Path) -> None:
        self.conn = sqlite3.connect(path, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def account_for_platform(self, platform_id: str, display_name: str) -> str:
        row = self.conn.execute("SELECT pid FROM accounts WHERE platform_id = ?", (platform_id,)).fetchone()
        if row:
            return row["pid"]
        pid = uuid.uuid4().hex
        now = int(time.time())
        self.conn.execute("INSERT INTO accounts VALUES (?, ?, ?, ?)", (pid, platform_id, display_name, now))
        self.conn.execute("INSERT INTO profiles VALUES (?, '{}', ?)", (pid, now))
        return pid

    def profile(self, pid: str) -> dict:
        row = self.conn.execute("SELECT data FROM profiles WHERE pid = ?", (pid,)).fetchone()
        return json.loads(row["data"]) if row else {}

    def save_profile(self, pid: str, data: dict) -> None:
        self.conn.execute("UPDATE profiles SET data = ?, updated_at = ? WHERE pid = ?",
                          (json.dumps(data), int(time.time()), pid))

    def start_match(self, match_id: str, p1: str, p2: str) -> None:
        self.conn.execute("INSERT INTO matches (match_id, p1, p2, started_at) VALUES (?, ?, ?, ?)",
                          (match_id, p1, p2, int(time.time())))

    def finish_match(self, match_id: str, winner_slot: int | None, network_type: int | None) -> None:
        self.conn.execute("UPDATE matches SET winner_slot = ?, network_type = ?, ended_at = ? WHERE match_id = ?",
                          (winner_slot, network_type, int(time.time()), match_id))
