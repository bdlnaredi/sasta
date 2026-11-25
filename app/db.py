"""Sasta's data, in one SQLite file in the data folder."""
import json
import os
import sqlite3
import threading
import time

import sites as S

DATA_DIR = os.environ.get("DATA_DIR", "/data")
PATH = os.path.join(DATA_DIR, "sasta.db")
_lock = threading.RLock()

DEFAULTS = {
    "min_pct": 40,             # a deal: at least this much off
    "wow_pct": 70,             # alert for any deal this good, whatever it is
    "hunt_every": 180,         # minutes between two hunts through every shop
    "watch_every": 120,        # minutes between two checks of a watched product
    "feed_every": 15,          # minutes between two reads of the deal feeds
    "gap": 6,                  # seconds between two requests to the same shop
    "telegram_token": "", "telegram_chat": "", "ntfy_url": "",
    "keep_days": 30,           # deals not seen for this long are cleared
}

FEEDS = [
    ("DesiDime", "https://www.desidime.com/new.atom"),
    ("FreeKaaMaal", "https://freekaamaal.com/feed"),
    ("DealsMagnet", "https://www.dealsmagnet.com/feed"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS setting (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS site (id TEXT PRIMARY KEY, name TEXT, kind TEXT, search_url TEXT, builtin INTEGER, enabled INTEGER,
  note TEXT DEFAULT '', last_at REAL, last_ok REAL, last_error TEXT DEFAULT '', last_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS hunt (id INTEGER PRIMARY KEY, query TEXT, kinds TEXT, enabled INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS feed (id INTEGER PRIMARY KEY, name TEXT, url TEXT, enabled INTEGER DEFAULT 1,
  last_at REAL, last_ok REAL, last_error TEXT DEFAULT '', last_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS deal (id INTEGER PRIMARY KEY, key TEXT UNIQUE, site TEXT, title TEXT, url TEXT, image TEXT,
  price REAL, mrp REAL, pct INTEGER, source TEXT, query TEXT, first_seen REAL, last_seen REAL, low REAL, usual REAL,
  notified INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0, saved INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS deal_seen ON deal(last_seen);
CREATE TABLE IF NOT EXISTS price (key TEXT, t REAL, price REAL);
CREATE INDEX IF NOT EXISTS price_key ON price(key, t);
CREATE TABLE IF NOT EXISTS watch (id INTEGER PRIMARY KEY, url TEXT, site TEXT, title TEXT, image TEXT, target REAL,
  price REAL, mrp REAL, low REAL, high REAL, added REAL, last_at REAL, last_error TEXT DEFAULT '', notified_price REAL);
CREATE TABLE IF NOT EXISTS alert (id INTEGER PRIMARY KEY, words TEXT, max_price REAL, min_pct INTEGER, enabled INTEGER DEFAULT 1, added REAL);
CREATE TABLE IF NOT EXISTS notice (id INTEGER PRIMARY KEY, t REAL, text TEXT, url TEXT, deal_id INTEGER);
"""


def conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    c = sqlite3.connect(PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


def init():
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        for sid, (name, kind, url, note) in S.BUILTIN.items():
            have = c.execute("SELECT id FROM site WHERE id=?", (sid,)).fetchone()
            if not have:
                c.execute("INSERT INTO site (id, name, kind, search_url, builtin, enabled, note) VALUES (?,?,?,?,1,1,?)",
                          (sid, name, kind, url, note))
            else:                                   # a newer version may search better
                c.execute("UPDATE site SET search_url=?, note=? WHERE id=? AND builtin=1", (url, note, sid))
        if not c.execute("SELECT 1 FROM hunt").fetchone():
            c.executemany("INSERT INTO hunt (query, kinds) VALUES (?,?)", S.HUNTS)
        if not c.execute("SELECT 1 FROM feed").fetchone():
            c.executemany("INSERT INTO feed (name, url) VALUES (?,?)", FEEDS)


def settings():
    with conn() as c:
        got = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM setting")}
    return {**DEFAULTS, **got}


def set_settings(d):
    with _lock, conn() as c:
        for k, v in d.items():
            c.execute("INSERT OR REPLACE INTO setting (key, value) VALUES (?,?)", (k, json.dumps(v)))


def get(key, default=None):
    return settings().get(key, default)


def notice(text, url="", deal_id=None):
    with _lock, conn() as c:
        c.execute("INSERT INTO notice (t, text, url, deal_id) VALUES (?,?,?,?)", (time.time(), text, url, deal_id))
        c.execute("DELETE FROM notice WHERE id NOT IN (SELECT id FROM notice ORDER BY id DESC LIMIT 500)")
