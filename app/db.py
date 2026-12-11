import os, sqlite3, threading

DB_PATH = os.environ.get("HELPHUB_DB", "helphub.db")
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  pw TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('ngo','donor')),
  created REAL NOT NULL DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS tokens(
  token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  created REAL NOT NULL DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS needs(
  id INTEGER PRIMARY KEY, ngo_id INTEGER NOT NULL REFERENCES users(id),
  title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL,
  lat REAL NOT NULL, lng REAL NOT NULL, goal INTEGER NOT NULL CHECK(goal>0),
  status TEXT NOT NULL DEFAULT 'open',
  created REAL NOT NULL DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS pledges(
  id INTEGER PRIMARY KEY, need_id INTEGER NOT NULL REFERENCES needs(id),
  donor_id INTEGER NOT NULL REFERENCES users(id), qty INTEGER NOT NULL CHECK(qty>0),
  created REAL NOT NULL DEFAULT (strftime('%s','now')));
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, need_id INTEGER NOT NULL REFERENCES needs(id),
  user_id INTEGER NOT NULL REFERENCES users(id), body TEXT NOT NULL,
  created REAL NOT NULL DEFAULT (strftime('%s','now')));
CREATE INDEX IF NOT EXISTS idx_pledges_need ON pledges(need_id);
CREATE INDEX IF NOT EXISTS idx_messages_need ON messages(need_id);
"""

def connect():
    c = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA journal_mode=WAL")
    return c

def init():
    with connect() as c:
        c.executescript(SCHEMA)
