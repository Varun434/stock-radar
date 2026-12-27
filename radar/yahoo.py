"""Free market data from Yahoo Finance's public endpoints (no key)."""
import threading
import time
from datetime import date

import requests

BASE = "https://query1.finance.yahoo.com"
_local = threading.local()

LINE_ITEMS = [
    "NetIncome", "NormalizedIncome", "OperatingRevenue", "TotalRevenue", "OperatingCashFlow",
    "FreeCashFlow", "StockholdersEquity", "TotalDebt", "CashDividendsPaid", "OrdinarySharesNumber",
]
FUNDAMENTAL_TYPES = (["annual" + x for x in LINE_ITEMS]
                     + ["quarterlyNetIncome", "quarterlyNormalizedIncome", "quarterlyOperatingRevenue",
                        "quarterlyTotalRevenue", "quarterlyOrdinarySharesNumber"])


class DataError(Exception):
    """A lookup failed. The message is written for the person using the app."""


def _session():
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = requests.Session()
        s.headers["User-Agent"] = "Mozilla/5.0"
    return s


def _get(path, params):
    for attempt in range(4):
        try:
            r = _session().get(BASE + path, params=params, timeout=25)
        except requests.RequestException:
            if attempt == 3:
                raise DataError("Yahoo Finance could not be reached. Check the internet connection.")
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            return None
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(4 * (attempt + 1))
            continue
        raise DataError("Yahoo Finance refused the request (code %d)." % r.status_code)
    raise DataError("Yahoo Finance is asking us to slow down. Try again in a few minutes.")


def _clean(timestamps, closes, gmtoffset):
    """One positive close per market day, oldest first."""
    by_day = {}
    for t, c in zip(timestamps or [], closes or []):
        if c and c > 0:
            by_day[(t + gmtoffset) // 86400] = float(c)
    days = sorted(by_day)
    return days, [by_day[d] for d in days]


def history(symbol):
    """Every daily close on record, adjusted for splits and bonus issues."""
    data = _get("/v8/finance/chart/" + symbol,
                {"period1": 0, "period2": int(time.time()) + 86400, "interval": "1d",
                 "events": "split"})
    result = ((data or {}).get("chart") or {}).get("result")
    if not result or not result[0].get("timestamp"):
        return [], [], {}
    r = result[0]
    splits = [[(e["date"] + r["meta"].get("gmtoffset", 0)) // 86400, e["numerator"] / e["denominator"]]
              for e in ((r.get("events") or {}).get("splits") or {}).values() if e.get("denominator")]
    r["meta"]["splits"] = sorted(splits)
    days, closes = _clean(r["timestamp"], r["indicators"]["quote"][0].get("close"),
                          r["meta"].get("gmtoffset", 0))
    return days, closes, r["meta"]


def recent(symbols):
    """Last few daily closes for up to 20 symbols in one request."""
    data = _get("/v7/finance/spark", {"symbols": ",".join(symbols), "range": "5d", "interval": "1d"})
    out = {}
    for item in ((data or {}).get("spark") or {}).get("result") or []:
        r = (item.get("response") or [{}])[0]
        if r.get("timestamp"):
            out[item["symbol"]] = _clean(r["timestamp"], r["indicators"]["quote"][0].get("close"),
                                         r["meta"].get("gmtoffset", 0))
    return out


def fundamentals(symbol):
    """{"currency": .., "annualNetIncome": [[iso date, value], ..], ..}"""
    data = _get("/ws/fundamentals-timeseries/v1/finance/timeseries/" + symbol,
                {"type": ",".join(FUNDAMENTAL_TYPES), "period1": 0, "period2": int(time.time()) + 86400})
    out = {"currency": None}
    for item in ((data or {}).get("timeseries") or {}).get("result") or []:
        name = item["meta"]["type"][0]
        points = [p for p in item.get(name) or [] if p]
        out[name] = [[p["asOfDate"], p["reportedValue"]["raw"]] for p in points]
        if points and "Shares" not in name:
            out["currency"] = points[-1].get("currencyCode")
    return out


def coins(count=750):
    """Quotes for the largest coins, biggest first."""
    out = {}
    for start in range(0, count, 250):
        data = _get("/v1/finance/screener/predefined/saved",
                    {"scrIds": "all_cryptocurrencies_us", "count": 250, "start": start})
        for r in ((data or {}).get("finance") or {}).get("result") or []:
            for q in r.get("quotes") or []:
                if q.get("symbol", "").endswith("-USD"):
                    out.setdefault(q["symbol"], q)
    return sorted(out.values(), key=lambda q: -(q.get("marketCap") or 0))


def search(text, kind="EQUITY"):
    data = _get("/v1/finance/search", {"q": text, "quotesCount": 10, "newsCount": 0,
                                       "region": "IN", "lang": "en-IN"})
    return [q for q in (data or {}).get("quotes") or [] if q.get("quoteType") == kind]


def day_to_iso(day):
    return date.fromordinal(day + 719163).isoformat()


def iso_to_day(iso):
    return date.fromisoformat(iso).toordinal() - 719163
