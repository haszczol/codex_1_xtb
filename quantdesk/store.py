"""Local state and transactional audit ledger."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bars(
 symbol TEXT, frame TEXT, ts TEXT, source TEXT, quality TEXT,
 o REAL, h REAL, l REAL, c REAL, v REAL, bid REAL, ask REAL,
 PRIMARY KEY(symbol,frame,ts,source));
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY, ts TEXT, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS orders(
 id TEXT PRIMARY KEY, status TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS positions(
 symbol TEXT PRIMARY KEY, payload TEXT);
CREATE TABLE IF NOT EXISTS equity(
 ts TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS replay(
 symbol TEXT, frame TEXT, ts TEXT, PRIMARY KEY(symbol,frame));
CREATE TABLE IF NOT EXISTS xtb(
 digest TEXT PRIMARY KEY, payload TEXT);
"""

def utc():
    return datetime.now(timezone.utc)

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > 1:
                raise ValueError("Database requires a newer QuantDesk version")
            db.executescript("PRAGMA journal_mode=WAL;" + SCHEMA + "PRAGMA user_version=1;")

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def get(db, key, default=None):
        row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    @staticmethod
    def put(db, key, value):
        db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)", (key, json.dumps(value)))

    @staticmethod
    def audit(db, kind, payload):
        db.execute("INSERT INTO audit(ts,kind,payload) VALUES (?,?,?)",
                   (utc().isoformat(), kind, json.dumps(payload, default=str, allow_nan=False)))

    def backup(self, destination):
        target = Path(destination)
        if target.resolve() == self.path.resolve() or target.exists():
            raise ValueError("Choose a new backup file")
        with self.connect() as source:
            with sqlite3.connect(target) as copy:
                source.backup(copy)
