"""Dummy trades, for practice and backtesting. Nothing here places a real order.

Every price comes from the saved daily closes, which are adjusted for splits and bonus issues. A trade
remembers the last price day it was written against (`basis`), so a later split changes its share count
and buying price together and never looks like a loss.
"""
import math
import time
from datetime import date, datetime

from . import config, db, rsi, yahoo

FRESH_OPEN, FRESH_CLOSED = 60, 900  # seconds a price is kept while the market is open and shut
MAX_GAP = 15       # days without a price before a date counts as having none
COIN_PRICE_RANGE = (0.3, 3.0)  # coins can move this much within a day
PRICE_RANGE = (0.6, 1.67)  # a typed price outside this share of the day's close is a mistake or an old split


class TradeError(Exception):
    """A trade that cannot be recorded. The message is written for the person using the app."""


def index_of(symbol):
    """What the same money would have earned without picking: the Nifty 500, or Bitcoin for coins."""
    return config.market_of(symbol).index


def today():
    return datetime.now(config.MARKET_TZ).date()


class Prices:
    """Cleaned closes, read once per symbol while answering one request."""

    def __init__(self):
        self.known = {}

    def series(self, symbol):
        if symbol not in self.known:
            self.known[symbol] = rsi.clean(*db.load_series(symbol), symbol)
        return self.known[symbol]

    def at(self, symbol, iso):
        """(day, close) on a date, or on the last market day before it. None without a price near it."""
        days, closes = self.series(symbol)
        i = _upto(days, yahoo.iso_to_day(iso))
        if not i:
            return None
        if yahoo.iso_to_day(iso) - days[i - 1] > MAX_GAP and i < len(days):
            return None
        return days[i - 1], closes[i - 1]

    def none_near(self, symbol):
        """Why a date has no price, for the person using the app."""
        days, _ = self.series(symbol)
        return "There is no price for this %s on that date." % config.market_of(symbol).one + (
            " Its prices start on %s." % date.fromordinal(days[0] + 719163).strftime("%d %b %Y").lstrip("0") if days else "")

    def last_day(self, symbol):
        days, _ = self.series(symbol)
        return days[-1] if days else 0


def _upto(days, day):
    """How many entries are on or before a day."""
    lo, hi = 0, len(days)
    while lo < hi:
        mid = (lo + hi) // 2
        if days[mid] <= day:
            lo = mid + 1
        else:
            hi = mid
    return lo


def refresh(engine, symbols):
    """Brings these stocks and the index up to date, unless that was done a moment ago."""
    now = datetime.now(config.MARKET_TZ)
    minute = now.hour * 60 + now.minute
    opens, closes = (h * 60 + m for h, m in (config.MARKET_OPEN, config.MARKET_CLOSE))
    trading = engine.market == "crypto" or (now.weekday() < 5 and opens <= minute <= closes + 20)
    keep = FRESH_OPEN if trading else FRESH_CLOSED
    old = [s for s in dict.fromkeys([*symbols, config.MARKETS[engine.market].index]) if time.time() - engine.quoted.get(s, 0) > keep]
    if not old or not engine.lock.acquire(blocking=False):  # a full check is running and brings the same prices
        return None
    try:
        failed = engine.update_prices(old)
        if failed:
            return "The latest prices could not be read, so these are the last saved ones."
        engine.quoted.update(dict.fromkeys(old, time.time()))
        _fill_index(Prices(), engine.market)
    finally:
        engine.status.update(step="", done=0, total=0)
        engine.lock.release()
    return None


def _fill_index(prices, market="stocks"):
    """Adds the index level to trades written before it could be read."""
    for t in db.trades(market):
        for name, iso in (("index_buy", t["buy_date"]), ("index_sell", t["sell_date"])):
            level = _index_at(prices, t["symbol"], iso) if iso and t[name] is None else None
            if level:
                db.change_trade(t["id"], {name: level})


def read_date(value, earliest=None):
    if not value:
        return today().isoformat()
    try:
        d = date.fromisoformat(str(value))
    except ValueError:
        raise TradeError("Pick a date.")
    if d > today():
        raise TradeError("That date is in the future.")
    if earliest and d.isoformat() < earliest:
        raise TradeError("The selling date is before the buying date.")
    return d.isoformat()


def _read_number(value, name):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise TradeError("Enter %s as a number." % name)
    if not math.isfinite(n) or n <= 0 or n > 1e9:
        raise TradeError("Enter %s above zero." % name)
    return n


def _price(prices, symbol, iso, typed):
    found = prices.at(symbol, iso)
    if not found:
        raise TradeError(prices.none_near(symbol))
    close = found[1]
    if typed in (None, ""):
        return close
    typed = _read_number(typed, "the price")
    low, high = COIN_PRICE_RANGE if config.market_of(symbol).key == "crypto" else PRICE_RANGE
    if not low <= typed / close <= high:
        market = config.market_of(symbol)
        raise TradeError("The price on that date was about %s%s. Check the price you typed." % (
            config.money(close, market), ", counting any later split or bonus issue" if market.key == "stocks" else ""))
    return typed


def _setup(prices, symbol, iso):
    """RSI as it stood on the buying date, using nothing from after it."""
    days, closes = prices.series(symbol)
    n = _upto(days, yahoo.iso_to_day(iso))
    days, closes = days[:n], closes[:n]
    joined = rsi.rejoin(days, closes, symbol)
    return {"rsi_" + f[0]: rsi.bars(f, days, closes, symbol, joined).rsi[-1] for f in config.FRAMES}


def _index_at(prices, symbol, iso):
    """The index on the day the stock's price is from. None while the index is still a day behind."""
    found, own = prices.at(index_of(symbol), iso), prices.at(symbol, iso)
    return found[1] if found and own and found[0] >= own[0] else None


def _whole(value, symbol):
    if config.market_of(symbol).key == "crypto":  # any part of a coin can be bought
        return round(_read_number(value, "the number of coins"), 8)
    n = _read_number(value, "the number of shares")
    if n != int(n):
        raise TradeError("Enter whole shares.")
    return int(n)


def buy(stock, data, prices):
    """Records a dummy buy. Without details it is today's price and the usual amount of money."""
    symbol, iso = stock["symbol"], read_date(data.get("date"))
    price = _price(prices, symbol, iso, data.get("price"))
    if data.get("shares") not in (None, ""):
        shares = _whole(data["shares"], symbol)
    else:
        amount = db.settings(config.market_of(symbol).key)["buy_amount"] / price
        shares = float("%.6g" % amount) if config.market_of(symbol).key == "crypto" else max(1, int(amount))
    return db.add_trade({
        "symbol": symbol, "code": stock["code"], "name": stock["name"], "sector": stock["sector"], "shares": shares,
        "buy_date": iso, "buy_price": price, "basis": prices.last_day(symbol), "note": str(data.get("note") or "").strip()[:500],
        "index_buy": _index_at(prices, symbol, iso), "score": stock.get("score") if iso == today().isoformat() else None,
        "created": time.time(), **_setup(prices, symbol, iso)})


def _factor(t):
    """How many shares one share has become since the trade was last written."""
    out = 1.0
    for day, ratio in db.get("splits", t["symbol"]) or []:
        if day > t["basis"]:
            out *= ratio
    return out


def _current(t):
    """An open trade in today's shares."""
    f = _factor(t)
    return {**t, "shares": round(t["shares"] * f, 8), "buy_price": t["buy_price"] / f}


def _open_trade(number):
    t = db.trade(number)
    if not t or t["removed"]:
        raise TradeError("That trade is no longer there.")
    if t["sell_date"]:
        raise TradeError("That trade is already sold.")
    return _current(t)


def edit(number, data, prices):
    t = _open_trade(number)
    iso = read_date(data.get("date"))
    if not prices.series(t["symbol"])[0]:
        raise TradeError("There are no saved prices for this %s." % config.market_of(t["symbol"]).one)
    shares = _read_number(data.get("shares"), "the number of shares")
    if shares != t["shares"]:  # a split can leave part of a share, which is fine to keep
        shares = _whole(shares, t["symbol"])
    changes = {"shares": shares, "buy_date": iso, "buy_price": _price(prices, t["symbol"], iso, data.get("price")),
               "basis": prices.last_day(t["symbol"]), "note": str(data.get("note") or "").strip()[:500]}
    if iso != t["buy_date"]:
        changes.update(index_buy=_index_at(prices, t["symbol"], iso), score=None, **_setup(prices, t["symbol"], iso))
    db.change_trade(number, changes)


def sell(number, data, prices):
    """Sells all or part of an open trade. The part that is kept stays open as its own trade."""
    t = _open_trade(number)
    iso = read_date(data.get("date"), t["buy_date"])
    price = _price(prices, t["symbol"], iso, data.get("price"))
    shares = t["shares"] if data.get("shares") in (None, "") else _read_number(data["shares"], "the number of shares")
    if shares > t["shares"]:
        raise TradeError("You hold %.8g, so you cannot sell %.8g." % (t["shares"], shares))
    if shares != t["shares"]:
        shares = _whole(shares, t["symbol"])
    basis = {"buy_price": t["buy_price"], "basis": prices.last_day(t["symbol"])}
    db.change_trade(number, {**basis, "shares": shares, "sell_date": iso, "sell_price": price,
                             "index_sell": _index_at(prices, t["symbol"], iso), "sold": time.time()},
                    rest={**t, **basis, "shares": round(t["shares"] - shares, 8)} if shares < t["shares"] else None)


def reopen(number):
    t = db.trade(number)
    if not t or t["removed"] or not t["sell_date"]:
        raise TradeError("That sale is no longer there.")
    db.change_trade(number, {"sell_date": None, "sell_price": None, "index_sell": None, "sold": None})


def remove(number, removed=True):
    if not db.trade(number):
        raise TradeError("That trade is no longer there.")
    db.change_trade(number, {"removed": int(removed)})


def _day_of(t):
    return datetime.fromtimestamp(t, config.MARKET_TZ).date().isoformat()


def _row(t, prices):
    sold = bool(t["sell_date"])
    t = t if sold else _current(t)
    days, closes = prices.series(t["symbol"])
    now = t["sell_price"] if sold else closes[-1] if closes else t["buy_price"]
    end = t["sell_date"] or today().isoformat()
    cost, index_now = t["shares"] * t["buy_price"], t["index_sell"] if sold else _last(prices, index_of(t["symbol"]))
    # A split-off that the free prices were not adjusted for looks like a crash.
    a, b = _upto(days, yahoo.iso_to_day(t["buy_date"])), _upto(days, yahoo.iso_to_day(end))
    coin = config.market_of(t["symbol"]).key == "crypto"
    fall = None if coin else next((i for i in range(max(1, a), b) if closes[i] / closes[i - 1] - 1 <= rsi.SUSPECT_DOWN), None)
    return {
        **{k: t[k] for k in ("id", "symbol", "code", "name", "sector", "shares", "buy_date", "buy_price", "sell_date",
                             "sell_price", "note", "rsi_d", "rsi_w", "rsi_m", "score")},
        "price": now, "price_day": yahoo.day_to_iso(days[-1]) if days else None, "cost": cost,
        "profit": t["shares"] * now - cost, "profit_pct": (now / t["buy_price"] - 1) * 100,
        "index_pct": (index_now / t["index_buy"] - 1) * 100 if index_now and t["index_buy"] else None,
        "held": (date.fromisoformat(end) - date.fromisoformat(t["buy_date"])).days,
        "fall": yahoo.day_to_iso(days[fall]) if fall else None,
        # Dates picked with hindsight say less about skill than buying and selling at the time.
        "past": t["buy_date"] < _day_of(t["created"]) or bool(sold and t["sell_date"] < _day_of(t["sold"]))}


def _last(prices, symbol):
    closes = prices.series(symbol)[1]
    return closes[-1] if closes else None


def _average(values):
    return sum(values) / len(values) if values else None


def totals(rows):
    open_rows, sold = [r for r in rows if not r["sell_date"]], [r for r in rows if r["sell_date"]]
    won, lost = [r for r in sold if r["profit"] > 0], [r for r in sold if r["profit"] <= 0]
    against = [r for r in rows if r["index_pct"] is not None]
    cost = sum(r["cost"] for r in rows)
    profit = sum(r["profit"] for r in rows)
    return {
        "invested": sum(r["cost"] for r in open_rows), "worth": sum(r["cost"] + r["profit"] for r in open_rows),
        "open_profit": sum(r["profit"] for r in open_rows), "booked": sum(r["profit"] for r in sold),
        "profit": profit, "profit_pct": profit / cost * 100 if cost else None,
        "open": len(open_rows), "open_up": sum(r["profit"] > 0 for r in open_rows),
        "sold": len(sold), "won": len(won), "win_rate": len(won) / len(sold) * 100 if sold else None,
        "average_win": _average([r["profit_pct"] for r in won]), "average_loss": _average([r["profit_pct"] for r in lost]),
        "average_held": _average([r["held"] for r in sold]),
        "index_profit": sum(r["cost"] * r["index_pct"] / 100 for r in against) if against else None,
        "ahead": sum(r["profit"] - r["cost"] * r["index_pct"] / 100 for r in against) if against else None}


def timeline(trades, prices):
    """Total profit or loss at the end of each market day, and the same money in the index."""
    if not trades:
        return None
    index_days, index_closes = prices.series(index_of(trades[0]["symbol"]))
    if not index_days:
        return None
    first = min(yahoo.iso_to_day(t["buy_date"]) for t in trades)
    from_ = max(0, _upto(index_days, first) - 1)
    days = index_days[from_:]
    mine, index = [0.0] * len(days), [0.0] * len(days)
    for t in trades:
        f = _factor(t)
        shares, paid = t["shares"] * f, t["buy_price"] / f
        got = t["sell_price"] / f if t["sell_date"] else None
        start = yahoo.iso_to_day(t["buy_date"])
        end = yahoo.iso_to_day(t["sell_date"]) if t["sell_date"] else None
        own_days, own = prices.series(t["symbol"])
        k = _upto(own_days, start)
        # A buy on a day off shows from the last market day before it.
        begin = max(0, _upto(days, start) - 1)
        for i in range(begin, len(days)):
            while k < len(own_days) and own_days[k] <= days[i]:
                k += 1
            sold = end is not None and (days[i] >= end or i == len(days) - 1)
            now = got if sold else own[k - 1] if k else paid
            mine[i] += shares * (now - paid)
            if t["index_buy"]:
                level = t["index_sell"] if sold and t["index_sell"] else index_closes[from_ + i]
                index[i] += shares * paid * (level / t["index_buy"] - 1)
    return {"days": days, "mine": [round(v, 2) for v in mine], "index": [round(v, 2) for v in index]}


def overview(kind, prices, market="stocks"):
    """Everything the page shows. `kind` is all, live (bought and sold at the time) or past."""
    every = [(t, _row(t, prices)) for t in db.trades(market)]
    picked = [(t, r) for t, r in every if kind == "all" or r["past"] == (kind == "past")]
    rows = [r for _, r in picked]
    newest = max([prices.last_day(config.MARKETS[market].index), *(prices.last_day(t["symbol"]) for t, _ in every)])
    return {"kind": kind, "count": len(every), "rows": rows, "totals": totals(rows),
            "timeline": timeline([t for t, _ in picked], prices), "today": today().isoformat(),
            "as_of": yahoo.day_to_iso(newest) if newest else None}
