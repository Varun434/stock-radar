"""Local storage. One SQLite file, nothing leaves the computer."""
import json
import os
import sqlite3
import threading
import time
from array import array

from . import config

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS series(symbol TEXT PRIMARY KEY, days BLOB, closes BLOB, updated REAL);
CREATE TABLE IF NOT EXISTS docs(kind TEXT, key TEXT, body TEXT, updated REAL, PRIMARY KEY(kind, key));
CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, symbol TEXT, stage TEXT, rsi REAL,
    record REAL, price REAL, created REAL);
CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, symbol TEXT, code TEXT, name TEXT, sector TEXT, shares REAL,
    buy_date TEXT, buy_price REAL, sell_date TEXT, sell_price REAL, basis INTEGER, note TEXT, index_buy REAL,
    index_sell REAL, rsi_d REAL, rsi_w REAL, rsi_m REAL, score INTEGER, created REAL, sold REAL, removed INTEGER DEFAULT 0);
"""


def conn():
    c = getattr(_local, "conn", None)
    if c is None:
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(config.DB_PATH), timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
        if "frame" not in [r[1] for r in c.execute("PRAGMA table_info(alerts)")]:  # made before there were timeframes
            c.execute("ALTER TABLE alerts ADD COLUMN frame TEXT DEFAULT 'monthly'")
        try:
            os.chmod(config.DB_PATH, 0o600)  # it holds the Telegram token
        except OSError:
            pass
        _local.conn = c
    return c


def save_series(symbol, days, closes):
    with conn() as c:
        c.execute("REPLACE INTO series VALUES(?,?,?,?)",
                  (symbol, array("i", days).tobytes(), array("d", closes).tobytes(), time.time()))


def load_series(symbol):
    """Returns (days since 1970, closes) as lists, both empty when unknown."""
    row = conn().execute("SELECT days, closes FROM series WHERE symbol=?", (symbol,)).fetchone()
    if not row:
        return [], []
    d, p = array("i"), array("d")
    d.frombytes(row["days"])
    p.frombytes(row["closes"])
    return d.tolist(), p.tolist()


def series_symbols():
    return {r[0] for r in conn().execute("SELECT symbol FROM series")}


def put(kind, key, body):
    with conn() as c:
        c.execute("REPLACE INTO docs VALUES(?,?,?,?)", (kind, key, json.dumps(body), time.time()))


def get(kind, key, max_age=None):
    row = conn().execute("SELECT body, updated FROM docs WHERE kind=? AND key=?", (kind, key)).fetchone()
    if not row or (max_age is not None and time.time() - row["updated"] > max_age):
        return None
    return json.loads(row["body"])


def ages(kind):
    now = time.time()
    return {r["key"]: now - r["updated"] for r in conn().execute(
        "SELECT key, updated FROM docs WHERE kind=?", (kind,))}


def settings(market="stocks"):
    s = {**config.DEFAULT_SETTINGS, **(get("settings", "main") or {})}
    if market == "crypto":
        s.update({k: config.DEFAULT_SETTINGS[k] for k in config.OWN_SETTINGS})
        s.update({**config.CRYPTO_SETTINGS, **(get("settings", "crypto") or {})})
    return s


def update_settings(changes, market="stocks"):
    known = {k: v for k, v in changes.items() if k in config.DEFAULT_SETTINGS}
    own = {k: v for k, v in known.items() if k in config.OWN_SETTINGS}
    if market == "crypto" and own:
        put("settings", "crypto", {**(get("settings", "crypto") or {}), **own})
        known = {k: v for k, v in known.items() if k not in own}
    if known:
        put("settings", "main", {**settings(), **known})
    return settings(market)


def add_alert(symbol, frame, stage, rsi, record, price):
    with conn() as c:
        c.execute("INSERT INTO alerts(symbol,frame,stage,rsi,record,price,created) VALUES(?,?,?,?,?,?,?)",
                  (symbol, frame, stage, rsi, record, price, time.time()))


def _of(market):
    return "symbol %s LIKE '%%-USD'" % ("" if market == "crypto" else "NOT")


def recent_alerts(limit=50, market="stocks"):
    return [dict(r) for r in conn().execute("SELECT * FROM alerts WHERE %s ORDER BY id DESC LIMIT ?" % _of(market), (limit,))]


def _insert_trade(c, t):
    names = [k for k in t if k != "id"]
    return c.execute("INSERT INTO trades(%s) VALUES(%s)" % (",".join(names), ",".join("?" * len(names))),
                     [t[k] for k in names]).lastrowid


def add_trade(t):
    with conn() as c:
        return _insert_trade(c, t)


def trade(number):
    row = conn().execute("SELECT * FROM trades WHERE id=?", (number,)).fetchone()
    return dict(row) if row else None


def trades(market="stocks"):
    return [dict(r) for r in conn().execute("SELECT * FROM trades WHERE removed=0 AND " + _of(market) + " ORDER BY buy_date DESC, id DESC")]


def change_trade(number, changes, rest=None):
    """Changes one trade and, in the same step, adds the part of it that was kept."""
    with conn() as c:
        c.execute("UPDATE trades SET %s WHERE id=?" % ",".join(k + "=?" for k in changes), [*changes.values(), number])
        if rest:
            _insert_trade(c, rest)
