import gzip
import json
import math

from radar import config, db, facts, news, publish as P, yahoo

TODAY = yahoo.iso_to_day(facts.today().isoformat())


def wave(n):
    return [100 * (1 + .3 * math.sin(i / 40) + .03 * math.sin(i * 2.1)) for i in range(n)]


def engine(monkeypatch, quiet=0):
    monkeypatch.setattr(news, "fetch", lambda *a: {"count": 0, "good": 0, "bad": 0, "score": None, "items": []})
    monkeypatch.setattr(P.AllStocks, "fx", lambda self: {})
    db.put("universe", "main", [{"symbol": s, "code": s[:-3], "name": s[:-3], "sector": "Power", "all": 1} for s in ("A&B.NS", "CCC.NS")])
    for symbol, late in (("A&B.NS", 0), ("CCC.NS", quiet)):
        n = 1500
        db.save_series(symbol, list(range(TODAY - late - n + 1, TODAY - late + 1)), wave(n))
    e = P.AllStocks()
    e.nifty = {"A&B.NS"}
    e.compute()
    return e


def test_every_stock_gets_its_pages(tmp_path, monkeypatch):
    e = engine(monkeypatch)
    assert P.publish(e, tmp_path) == {"count": 2, "nifty": 1, "quiet": 0}
    for folder in ("stock", "rsi/daily", "rsi/weekly", "rsi/monthly"):
        assert (tmp_path / folder / "A_B.NS.json").exists() and (tmp_path / folder / "CCC.NS.json").exists()
    d = json.loads((tmp_path / "rsi/daily/A_B.NS.json").read_text())
    days, at = [], 0
    for gap in d["days"]:
        at += gap
        days.append(at)
    assert days == db.load_series("A&B.NS")[0] and len(days) == len(d["rsi"]) == len(d["closes"])
    rows = json.loads((tmp_path / "stocks/lows-daily.json").read_text())["rows"]
    assert {r["symbol"]: r["nifty"] for r in rows} == {"A&B.NS": 1, "CCC.NS": 0}
    screen = json.loads(gzip.decompress((tmp_path / "stocks/screen.gz").read_bytes()))
    assert len(screen[0]["frames"]["daily"]["tail"]) == P.KEEP_BARS["daily"] == len(screen[0]["frames"]["daily"]["days"])


def test_stocks_that_stopped_trading_leave_the_lists_but_keep_their_page(tmp_path, monkeypatch):
    assert P.publish(engine(monkeypatch, quiet=60), tmp_path) == {"count": 1, "nifty": 1, "quiet": 1}
    assert (tmp_path / "stock/CCC.NS.json").exists()
    assert len(json.loads((tmp_path / "stocks/names.json").read_text())) == 2


def test_the_nse_list_is_read():
    lines = ["SYMBOL,NAME OF COMPANY, SERIES", "ABC,Abc Industries Limited,EQ", "X&Y,X & Y Ltd.,BE", "FND,Some Fund,MF"]
    assert P.parse_nse(lines) == [("ABC", "Abc Industries"), ("X&Y", "X & Y")]
    assert len(P.parse_nse(P.NSE_COPY.read_text(encoding="utf-8").splitlines())) > 2000


def test_numbers_are_shortened_without_changing_their_meaning():
    assert P.slim({"a": 123456789.123, "b": [0.1 + 0.2, None, "x"], "c": True}) == {"a": 123457000, "b": [0.3, None, "x"], "c": True}
    assert all((config.HERE / (n + ".py")).exists() for n in P.IN_BROWSER)
