"""One flat record of facts per stock, which the screener, scoring and pages all read."""
import csv
import statistics
from array import array
from datetime import date, datetime

from . import config, db, rsi, yahoo

FINANCIAL = "Financial Services"
CRORE = 1e7


def universe():
    """[{symbol, code, name, sector}] for the tracked list."""
    rows = db.get("universe", "main")
    if rows:
        return rows
    with open(config.UNIVERSE_CSV, encoding="utf-8") as f:
        return parse_universe(f)


def parse_universe(lines):
    out = []
    for r in csv.DictReader(lines):
        code = (r.get("Symbol") or "").strip()
        if code and not code.startswith("DUMMY"):
            name = r["Company Name"].strip()
            name = name[:-5] if name.endswith(" Ltd.") else name
            out.append({"symbol": code + config.SYMBOL_SUFFIX, "code": code, "name": name,
                        "sector": r["Industry"].strip()})
    return out


def fiscal_year(d):
    """The year a fiscal year ends in: April 2026 to March 2027 is 2027."""
    return d.year + 1 if d.month >= config.FISCAL_YEAR_START_MONTH else d.year


def fiscal_quarter(d):
    return ((d.month - config.FISCAL_YEAR_START_MONTH) % 12) // 3 + 1


def today():
    return datetime.now(config.MARKET_TZ).date()


def _points(f, *names):
    for n in names:
        if f.get(n):
            return [(date.fromisoformat(d), v) for d, v in f[n]]
    return []


def _split_factor(splits, since):
    factor = 1.0
    for day, ratio in splits or []:
        if day > yahoo.iso_to_day(since.isoformat()):
            factor *= ratio
    return factor


def _ttm(quarters):
    """Sum of the last four quarters, only when they are consecutive."""
    last = quarters[-4:]
    if len(last) == 4 and 250 < (last[-1][0] - last[0][0]).days < 300:
        return sum(v for _, v in last)
    return None


def _pct(new, old):
    return (new / old - 1) * 100 if old and old > 0 and new is not None else None


def _change(closes, back):
    return (closes[-1] / closes[-1 - back] - 1) * 100 if len(closes) > back else None


def _average(closes, n):
    return sum(closes[-n:]) / n if len(closes) >= n else None


def iso_day(day):
    """Days since 1970 as "2026-12-24"."""
    return date.fromordinal(day + 719163).isoformat()


def price_facts(days, closes, symbol, near_points):
    out = {"price": closes[-1], "last_day": days[-1], "history_days": len(days)}
    market = config.market_of(symbol)
    week, month, quarter, half, whole = market.days
    year = closes[-whole:]
    out["high_52w"], out["low_52w"] = max(year), min(year)
    out["from_high"] = (closes[-1] / max(year) - 1) * 100
    out["from_low"] = (closes[-1] / min(year) - 1) * 100
    for name, back in (("ret_1w", week), ("ret_1m", month), ("ret_3m", quarter), ("ret_6m", half), ("ret_1y", whole)):
        out[name] = _change(closes, back)
    for n in (50, 200):
        avg = _average(closes, n)
        out["vs_dma%d" % n] = (closes[-1] / avg - 1) * 100 if avg else None
    for i in range(max(1, len(closes) - 300), len(closes)):
        if market.key == "stocks" and closes[i] / closes[i - 1] - 1 <= rsi.BREAK_DOWN:
            out["restructured"] = date.fromordinal(days[i] + 719163).strftime("%B %Y")
    out["frames"], joined = {}, rsi.rejoin(days, closes, symbol)
    for frame in config.FRAMES:
        b = rsi.bars(frame, days, closes, symbol, joined)
        out["rsi_" + frame[0]] = b.rsi[-1]  # rsi_d, rsi_w and rsi_m
        record = rsi.summary(days, closes, b, near_points)
        if record and market.key == "crypto":
            record["suspect"] = None  # a big one-day fall is ordinary for a coin
        out["frames"][frame] = {"record": record,
                                "tail": array("d", (round(v, 2) for v in b.rsi if v is not None)),
                                "days": array("i", (d for d, v in zip(b.days, b.rsi) if v is not None))}
    return out


def money_facts(f, splits, price, days, closes, sector, fx):
    """Profit, sales, balance sheet and ratios. Money is in rupees."""
    out = {}
    if not f:
        return out
    rate = 1.0 if f.get("currency") in (None, config.CURRENCY) else fx.get(f["currency"])
    if rate is None:
        return out

    def get(*names):
        return [(d, v * rate) for d, v in _points(f, *names)]

    ny, nq = get("annualNetIncome"), get("quarterlyNetIncome")
    ry = get("annualOperatingRevenue", "annualTotalRevenue")
    rq = get("quarterlyOperatingRevenue", "quarterlyTotalRevenue")
    eq = get("annualStockholdersEquity")
    debt, cash, fcf = get("annualTotalDebt"), get("annualOperatingCashFlow"), get("annualFreeCashFlow")
    div = get("annualCashDividendsPaid")
    norm = get("quarterlyNormalizedIncome")
    out["profit_years"] = [[d.isoformat(), v] for d, v in ny]
    out["profit_quarters"] = [[d.isoformat(), v] for d, v in nq]
    out["revenue_years"] = [[d.isoformat(), v] for d, v in ry]
    out["revenue_quarters"] = [[d.isoformat(), v] for d, v in rq]
    if not ny:
        return out

    out["profit_ttm"] = _ttm(nq) if _ttm(nq) is not None else ny[-1][1]
    # One-off gains and losses are stripped out when valuing the business.
    out["core_profit_ttm"] = _ttm(norm) if _ttm(norm) is not None else out["profit_ttm"]
    out["revenue_ttm"] = _ttm(rq) if _ttm(rq) is not None else (ry[-1][1] if ry else None)
    if out["revenue_ttm"] and out["revenue_ttm"] > 0:
        margin = out["profit_ttm"] / out["revenue_ttm"] * 100
        if abs(margin) <= 150:  # beyond that, sales are too small for the ratio to mean anything
            out["margin"] = margin
    if len(ny) > 1:
        out["profit_growth"] = _pct(ny[-1][1], ny[-2][1])
        span = (ny[-1][0] - ny[0][0]).days / 365.25
        if ny[0][1] > 0 and ny[-1][1] > 0 and span > 1.5:
            out["profit_cagr"] = ((ny[-1][1] / ny[0][1]) ** (1 / span) - 1) * 100
            out["cagr_years"] = round(span)
    if len(ry) > 1:
        out["revenue_growth"] = _pct(ry[-1][1], ry[-2][1])
        span = (ry[-1][0] - ry[0][0]).days / 365.25
        if ry[0][1] > 0 and ry[-1][1] > 0 and span > 1.5:
            out["revenue_cagr"] = ((ry[-1][1] / ry[0][1]) ** (1 / span) - 1) * 100
    if nq:
        year_ago = [v for d, v in nq if 350 < (nq[-1][0] - d).days < 380]
        if year_ago:
            out["profit_growth_q"] = _pct(nq[-1][1], year_ago[0])
    if eq and eq[-1][1] > 0:
        equity = eq[-1][1]
        base = (eq[-1][1] + eq[-2][1]) / 2 if len(eq) > 1 and eq[-2][1] > 0 else equity
        out["roe"] = ny[-1][1] / base * 100
        if sector != FINANCIAL:
            out["debt_equity"] = (debt[-1][1] if debt else 0.0) / equity
    if sector != FINANCIAL and cash:
        profits = {d: v for d, v in ny}
        pairs = [(v, profits[d]) for d, v in cash if d in profits]
        if pairs and sum(p for _, p in pairs) > 0:
            out["cash_conversion"] = sum(c for c, _ in pairs) / sum(p for _, p in pairs)
    if fcf:
        out["fcf"] = fcf[-1][1]

    share_points = sorted(_points(f, "annualOrdinarySharesNumber") + _points(f, "quarterlyOrdinarySharesNumber"))
    if share_points:
        d, count = share_points[-1]
        shares = count * _split_factor(splits, d)
        out["shares"] = shares
        out["mcap"] = price * shares
        out["mcap_cr"] = out["mcap"] / CRORE
        out["eps"] = out["core_profit_ttm"] / shares
        if out["profit_ttm"] > 0:
            out["pe"] = out["mcap"] / out["profit_ttm"]
        if eq and eq[-1][1] > 0:
            out["book"] = eq[-1][1] / shares
            out["pb"] = out["mcap"] / eq[-1][1]
        if div and (today() - div[-1][0]).days < 500:
            out["dividend_yield"] = abs(div[-1][1]) / out["mcap"] * 100
        elif ny:
            out["dividend_yield"] = 0.0
        # What the market usually paid for a rupee of this company's profit.
        past = []
        for d, profit in ny:
            day = yahoo.iso_to_day(d.isoformat())
            at = next((i for i in range(len(days) - 1, -1, -1) if days[i] <= day), None)
            if at is not None and day - days[at] < 15 and profit > 0:
                pe = closes[at] * shares / profit
                if 3 < pe < 120:
                    past.append(pe)
        if len(past) >= 3:
            out["pe_usual"] = statistics.median(past)
    return out


def build(symbol, name, sector, near_points, fx):
    days, closes = db.load_series(symbol)
    if len(days) < 20:
        return None
    days, closes = rsi.clean(days, closes)
    out = {"symbol": symbol, "code": symbol.split(".")[0], "name": name, "sector": sector}
    out.update(price_facts(days, closes, symbol, near_points))
    out.update(money_facts(db.get("fundamentals", symbol), db.get("splits", symbol),
                           closes[-1], days, closes, sector, fx))
    return out


def sector_medians(all_facts):
    """Typical P/E per sector, falling back to the whole market for small sectors."""
    groups, every = {}, []
    for f in all_facts:
        if f.get("pe") and 3 < f["pe"] < 150:
            groups.setdefault(f["sector"], []).append(f["pe"])
            every.append(f["pe"])
    market = statistics.median(every) if every else None
    return {"_market": market, **{s: statistics.median(v) for s, v in groups.items() if len(v) >= 5}}
