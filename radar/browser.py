"""Runs Find stocks and My trades inside the visitor's browser, on files made by publish.py.

There is no database or network here, so the few parts of db.py and yahoo.py that the shared code calls
are stood in for below. Trades arrive with each request and are handed back to be saved in the browser.
"""
import gzip
import json
import sys
import types
from array import array
from datetime import date

import radar

_stocks, _series, _splits = {}, {}, {}
_now = {"trades": [], "amount": 0}


def _module(name, **parts):
    m = types.ModuleType("radar." + name)
    m.__dict__.update(parts)
    sys.modules["radar." + name] = m
    setattr(radar, name, m)


def _market(symbol):
    return "crypto" if symbol.endswith("-USD") else "stocks"


def _add_trade(t):
    number = max([x["id"] for x in _now["trades"]], default=0) + 1
    blank = dict.fromkeys(("sell_date", "sell_price", "index_buy", "index_sell", "sold", "note", "score"))
    _now["trades"].append({**blank, **t, "id": number, "removed": 0})
    return number


def _trade(number):
    return next((dict(t) for t in _now["trades"] if t["id"] == number), None)


def _change_trade(number, changes, rest=None):
    next(t for t in _now["trades"] if t["id"] == number).update(changes)
    if rest:
        _add_trade(rest)


_module("db",
        load_series=lambda symbol: _series.get(symbol, ([], [])),
        get=lambda kind, key, max_age=None: _splits.get(key) if kind == "splits" else None,
        settings=lambda market="stocks": {"buy_amount": _now["amount"]},
        trades=lambda market="stocks": sorted((dict(t) for t in _now["trades"] if not t["removed"] and _market(t["symbol"]) == market),
                                              key=lambda t: (t["buy_date"], t["id"]), reverse=True),
        trade=_trade, add_trade=_add_trade, change_trade=_change_trade)
_module("yahoo", day_to_iso=lambda day: date.fromordinal(day + 719163).isoformat(),
        iso_to_day=lambda iso: date.fromisoformat(iso).toordinal() - 719163)

from radar import screener, trades  # noqa: E402  (they need the stand-ins above)


def _running(steps):
    out, at = array("i"), 0
    for n in steps:
        at += n
        out.append(at)
    return out


def add_stocks(market, packed):
    rows = json.loads(gzip.decompress(packed.to_py() if hasattr(packed, "to_py") else packed))
    for x in rows:
        for f in x["frames"].values():
            f["tail"] = array("d", (v / 100 for v in f["tail"]))
            f["days"] = _running(f["days"])
    _stocks[market] = rows


def answer(q, frame, market, nifty):
    spec = screener.parse(q[:500], frame, market)
    rows = [x for x in _stocks[market] if x["nifty"]] if nifty else _stocks[market]
    note = None
    for f in (f for g in spec["groups"] for f in g if f["f"] == "rsi_kept"):
        if all(len(x["frames"][f["frame"]]["tail"]) < f["bars"] for x in rows):
            note = ("This shared version keeps about 2 years of daily and 5 years of weekly RSI for questions, so it cannot "
                    "check a period that long. Try monthly RSI.")
    return json.dumps({"question": q, "frame": frame, "uses_frame": spec.get("uses_frame", False), "too_long": note,
                       **screener.run(spec, rows, market == "crypto")})


def add_prices(symbol, text):
    d = json.loads(text)
    _series[symbol] = (_running(d["days"]).tolist(), d["closes"])
    _splits[symbol] = d.get("splits") or []


def trade(action, body, saved, amount, market, stock=None):
    """Does one thing with the trades. Returns what the page shows, and the trades to save when they changed."""
    body, before = json.loads(body), json.loads(saved)
    _now.update(trades=json.loads(saved), amount=amount)
    prices, out = trades.Prices(), {}
    try:
        if action == "price":
            found = prices.at(body["symbol"], trades.read_date(body.get("date")))
            if not found:
                raise trades.TradeError(prices.none_near(body["symbol"]))
            out = {"day": trades.yahoo.day_to_iso(found[0]), "price": found[1]}
        elif action == "buy":
            d = json.loads(stock)
            number = trades.buy({**d, "score": d.get("list_score")}, body, prices)
            _change_trade(number, {"link": d.get("link")})
            out = {"trade": _trade(number)}
        elif action == "sell":
            trades.sell(body["id"], body, prices)
        elif action == "edit":
            trades.edit(body["id"], body, prices)
        elif action == "reopen":
            trades.reopen(body["id"])
        elif action in ("remove", "restore"):
            trades.remove(body["id"], action == "remove")
        elif action == "view":
            trades._fill_index(prices, market)
            out = trades.overview(body.get("kind", "all"), prices, market)
            for r in out["rows"]:
                r["link"] = _trade(r["id"]).get("link")
    except trades.TradeError as e:
        return json.dumps({"problem_with_input": str(e)})
    return json.dumps({**out, "trades": _now["trades"]} if _now["trades"] != before else out)
