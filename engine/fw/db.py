"""SQLite storage helpers."""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS source_run (
    source TEXT,
    table_name TEXT,
    fetched_at TEXT,
    url TEXT,
    rows INTEGER,
    sha256 TEXT
);

CREATE TABLE IF NOT EXISTS entity (
    entity_id INTEGER PRIMARY KEY,
    name TEXT,
    name_norm TEXT,
    address_norm TEXT
);

CREATE TABLE IF NOT EXISTS entity_link (
    entity_id INTEGER,
    source_table TEXT,
    row_id INTEGER,
    method TEXT,
    UNIQUE (source_table, row_id)
);

CREATE TABLE IF NOT EXISTS flag (
    flag_id INTEGER PRIMARY KEY,
    entity_id INTEGER,
    screen TEXT,
    severity INTEGER,
    value REAL,
    evidence_table TEXT,
    evidence_key TEXT,
    says TEXT,
    innocent TEXT,
    UNIQUE (entity_id, screen, evidence_table, evidence_key)
);

CREATE TABLE IF NOT EXISTS lead (
    entity_id INTEGER PRIMARY KEY,
    n_screens INTEGER,
    max_severity INTEGER,
    status TEXT,
    challenge_json TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS packet (
    packet_id INTEGER PRIMARY KEY,
    entity_id INTEGER UNIQUE,
    path TEXT,
    week TEXT,
    created_at TEXT
);
"""


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def current_iso_week() -> str:
    iso = dt.datetime.now(dt.timezone.utc).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def db_path(home: Path) -> Path:
    return home / "data" / "fraudwatch.db"


def ensure_dirs(home: Path) -> None:
    (home / "data").mkdir(parents=True, exist_ok=True)
    for sub in ("unreviewed", "reviewed", "dismissed"):
        (home / "packets" / sub).mkdir(parents=True, exist_ok=True)


def open_db(home: Path) -> sqlite3.Connection:
    ensure_dirs(home)
    con = sqlite3.connect(db_path(home))
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA_SQL)
    return con


def table_exists(con: sqlite3.Connection, table_name: str) -> bool:
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None
