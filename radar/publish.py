"""Builds the shareable site: python -m radar.publish OUTPUT_FOLDER

Every NSE stock is analysed in advance and written as small files, so that the pages need no server.
Prices, accounts and headlines are kept in my-data between runs, which makes daily updates quick.
"""
import csv
import gzip
import json
import logging
import re
import shutil
import sys
import time
from pathlib import Path

import requests

from . import config, crypto, db, facts, news, rsi, value, yahoo
from .engine import DAY, Engine

log = logging.getLogger("radar")
SITE = config.HERE.parent / "site"
NSE_LIST = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_COPY = config.HERE / "data" / "nse.csv"
SECTORS = config.HERE / "data" / "sectors.json"  # NSE code to sector, for stocks outside the Nifty 500
IN_BROWSER = ("__init__", "config", "facts", "rsi", "screener", "trades", "browser")  # what Find stocks and My trades run inside the visitor's browser
KEEP_BARS = {"daily": 520, "weekly": 270, "monthly": 400}  # RSI history sent to Find stocks
QUIET_DAYS = 14      # not traded for this long: left out of the lists, though its page still opens
OLD_NEWS = 4 * DAY   # headlines kept from an earlier run when the feed does not answer
NEWS_SHOWN = 12
LEAST_BUILT = 0.85   # below this share of the stocks, the last good site is left in place

# Yahoo's sector names, matched to the NSE list's.
SECTOR_NAMES = {
    "Technology": "Information Technology", "Financial Services": "Financial Services", "Healthcare": "Healthcare",
    "Consumer Defensive": "Fast Moving Consumer Goods", "Consumer Cyclical": "Consumer Services",
    "Basic Materials": "Metals & Mining", "Energy": "Oil Gas & Consumable Fuels", "Utilities": "Power",
    "Industrials": "Capital Goods", "Real Estate": "Realty", "Communication Services": "Telecommunication",
}
# Its narrower industries come first where the NSE list has a sector of its own for them.
INDUSTRY_NAMES = {
    **dict.fromkeys(("Auto Manufacturers", "Auto Parts", "Auto & Truck Dealerships"), "Automobile and Auto Components"),
    **dict.fromkeys(("Chemicals", "Specialty Chemicals", "Agricultural Inputs"), "Chemicals"),
    "Building Materials": "Construction Materials", "Engineering & Construction": "Construction",
    **dict.fromkeys(("Textile Manufacturing", "Apparel Manufacturing"), "Textiles"),
    **dict.fromkeys(("Furnishings, Fixtures & Appliances", "Consumer Electronics", "Footwear & Accessories", "Luxury Goods"), "Consumer Durables"),
    **dict.fromkeys(("Entertainment", "Broadcasting", "Publishing", "Advertising Agencies"), "Media Entertainment & Publication"),
    **dict.fromkeys(("Paper & Paper Products", "Lumber & Wood Production"), "Forest Materials"),
}


def parse_nse(lines):
    """[(code, name)] for every company share on the NSE's main board."""
    out = []
    for row in csv.reader(lines):
        if len(row) >= 3 and row[2].strip() in ("EQ", "BE", "BZ"):
            out.append((row[0].strip(), re.sub(r"\s+(?:Limited|Ltd\.?)$", "", row[1].strip(), flags=re.I)))
    return out


class AllStocks(Engine):
    """Follows every NSE stock. Sector figures still come from the Nifty 500, as in the app on a computer."""

    def __init__(self):
        super().__init__()
        self.nifty = set()

    def refresh_universe(self):
        super().refresh_universe()  # the Nifty 500 list
        nifty = facts.universe() if not db.get("nifty", "main") else None
        rows = db.get("universe", "main")
        if rows and not rows[0].get("all"):
            nifty = rows
        if nifty:
            db.put("nifty", "main", nifty)
        nifty = {u["code"]: u for u in db.get("nifty", "main")}
        try:
            r = requests.get(NSE_LIST, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            listed = parse_nse(r.text.splitlines())
            if len(listed) > 1500:
                db.put("nse", "main", listed)
        except requests.RequestException:
            log.info("The NSE site did not answer, so the last saved list of stocks is used.")
        listed = db.get("nse", "main") or parse_nse(NSE_COPY.read_text(encoding="utf-8").splitlines())
        sectors = {**(db.get("sectors", "main") or {}), **json.loads(SECTORS.read_text(encoding="utf-8"))}
        self._find_sectors([c for c, _ in listed if c not in nifty and c not in sectors], sectors)
        db.put("sectors", "main", sectors)
        everything = {c: {"code": c, "symbol": c + config.SYMBOL_SUFFIX, "name": n, "sector": sectors.get(c, "Other")} for c, n in listed}
        everything.update(nifty)
        self.nifty = {u["symbol"] for u in nifty.values()}
        db.put("universe", "main", [{**u, "all": 1} for u in everything.values()])

    def _find_sectors(self, codes, sectors):
        def one(code):
            q = next((q for q in yahoo.search(code + config.SYMBOL_SUFFIX) if q["symbol"] == code + config.SYMBOL_SUFFIX), None)
            if q:
                sectors[code] = INDUSTRY_NAMES.get(q.get("industry")) or SECTOR_NAMES.get(q.get("sector"), "Other")
        if codes:
            self._step("Reading sectors", len(codes))
            self._each(codes, one)

    def compute(self):
        near, fx = self.settings()["near_points"], self.fx()
        built = [facts.build(u["symbol"], u["name"], u["sector"], near, fx) for u in facts.universe()]
        built = [b for b in built if b]
        self.medians = value.complete([b for b in built if b["symbol"] in self.nifty])
        for f in built:
            if f["symbol"] not in self.nifty:
                fair = value.fair_price(f, self.medians)
                f["fair"], f["fair_verdict"], f["upside"] = fair.get("price"), fair.get("verdict"), fair.get("upside")
                f["score"] = value.score(f, fair, self.medians)["score"]
        self.stocks = {b["symbol"]: b for b in built}


def slim(x):
    """Six figures are plenty for a page, and make the files much smaller."""
    if isinstance(x, float):
        x = float("%.6g" % x)
        return int(x) if x.is_integer() else x
    if isinstance(x, dict):
        return {k: slim(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [slim(v) for v in x]
    return x


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def file_name(symbol):
    return symbol.replace("&", "_") + ".json"


def steps(days):
    """The first day, then the gap to each next one."""
    return list(days[:1]) + [b - a for a, b in zip(days, days[1:])]


def neat(price, symbol):
    """Two decimals, or six figures that matter for coins costing cents or less."""
    return float("%.6g" % price) if price < 1000 and symbol.endswith("-USD") else round(price, 2)


def lows(engine, active, frame, nifty):
    rows, short = [], []
    for x in active:
        r = x["frames"][frame]["record"]
        if not r:
            short.append([x["code"], int(x["symbol"] in nifty)])
            continue
        rows.append(slim({
            "symbol": x["symbol"], "code": x["code"], "name": x["name"], "sector": x["sector"], "nifty": int(x["symbol"] in nifty),
            "rsi": r["rsi"], "record": r["record"], "record_date": yahoo.day_to_iso(r["record_day"]), "gap": r["gap"],
            "stage": r["stage"], "record_price": r["record_price"], "price": x["price"], "score": x.get("score"),
            "link": x.get("link"), "suspect": bool(r["suspect"])}))
    rows.sort(key=lambda r: r["gap"])
    return {"frame": frame, "rows": rows, "short": sorted(short), "near_points": engine.settings()["near_points"],
            "left_out": getattr(engine, "left_out", []), "as_of": yahoo.day_to_iso(max(x["last_day"] for x in active))}


def rsi_history(x, frame, days, closes):
    symbol, coin = x["symbol"], config.market_of(x["symbol"]).key == "crypto"
    b = rsi.bars(frame, days, closes, symbol)
    after_bars = config.market_of(symbol).days[1:] if coin and frame == "daily" else config.FRAMES[frame].after
    found = []
    for i in rsi.troughs(b):
        after = {}
        for name, step in zip(("m1", "m3", "m6", "y1"), after_bars):
            finished = i + step < len(b.days) - 1  # the latest day, week or month is still moving
            after[name] = (b.joined[i + step] / b.joined[i] - 1) * 100 if finished else None
        drop = None if coin else rsi.suspect_drop(days, closes, b, i)
        found.append(slim({"i": i, "date": yahoo.day_to_iso(b.days[i]), "rsi": b.rsi[i], "price": b.closes[i], "after": after,
                           "suspect": drop and {"date": yahoo.day_to_iso(drop["day"]), "move": drop["move"] * 100}}))
    return {"symbol": symbol, "frame": frame, "code": x["code"], "name": x["name"], "sector": x["sector"],
            "splits": (db.get("splits", symbol) or []) if frame == "daily" else [],
            "record": slim({k: v for k, v in (x["frames"][frame]["record"] or {}).items() if k != "suspect"}) or None,
            "days": steps(b.days), "closes": [neat(c, symbol) for c in b.closes],
            "rsi": [None if v is None else round(v, 1) for v in b.rsi], "lows": found}


def headlines(x):
    found = news.fetch(x["symbol"], x["name"])
    if found.get("failed"):  # usually a request to slow down
        time.sleep(8)
        found = news.fetch(x["symbol"], x["name"])
    if found.get("failed"):
        found = db.get("news", x["symbol"], OLD_NEWS) or found
    return found


def analysis(x, engine):
    found = headlines(x)
    if x.get("market") == "crypto":
        fair = crypto.usual_price(x)
        result = crypto.score(x, fair, found)
        summary = crypto.summary(x, fair, result)
    else:
        fair = value.fair_price(x, engine.medians)
        result = value.score(x, fair, engine.medians, found)
        summary = value.summary(x, fair, result, found)
    body = {k: x.get(k) for k in (
        "symbol", "code", "name", "sector", "price", "mcap_cr", "pe", "pb", "roe", "margin", "debt_equity",
        "dividend_yield", "eps", "book", "high_52w", "low_52w", "ret_1m", "ret_6m", "ret_1y", "rsi_d", "rsi_w", "rsi_m",
        "profit_years", "revenue_years", "profit_quarters",
        "volume_cr", "supply", "max_supply", "rank", "peak", "from_peak", "link")}
    body.update(as_of=yahoo.day_to_iso(x["last_day"]), fair=fair, score=result, list_score=x.get("score"), summary=summary)
    return {**slim(body), "news": {**found, "items": [{**n, "when": int(n["when"])} for n in found["items"][:NEWS_SHOWN]]}}


def for_screener(x, nifty):
    """What Find stocks needs. RSI is stored as whole hundredths, and days as the gaps between them."""
    frames = {}
    for frame, f in x["frames"].items():
        n = KEEP_BARS[frame]
        frames[frame] = {"record": f["record"] and slim({"stage": f["record"]["stage"], "record": f["record"]["record"]}),
                         "tail": [round(v * 100) for v in f["tail"][-n:]], "days": steps(f["days"][-n:].tolist())}
    return {**slim({k: v for k, v in x.items() if k != "frames"}), "frames": frames, "nifty": x["symbol"] in nifty}


def publish(engine, out):
    """Writes one side of the site, and returns what the pages need to know first."""
    market, nifty = engine.market, getattr(engine, "nifty", set())
    everything = list(engine.stocks.values())
    newest = max(x["last_day"] for x in everything)
    active = [x for x in everything if newest - x["last_day"] <= QUIET_DAYS]
    names = {file_name(x["symbol"]) for x in everything}
    assert len(names) == len(everything), "Two symbols share a file name."
    for frame in config.FRAMES:
        write(out / market / ("lows-%s.json" % frame), lows(engine, active, frame, nifty))
    # The search box ranks equally good matches by size, so the biggest come first.
    write(out / market / "names.json", [[x["symbol"], x["code"], x["name"]] for x in
                                        sorted(everything, key=lambda x: -(x.get("mcap_cr") or 0))])
    screen = json.dumps([for_screener(x, nifty) for x in active], separators=(",", ":")).encode()
    (out / market / "screen.gz").write_bytes(gzip.compress(screen, 9, mtime=0))
    failed_news = []

    def one(x):
        days, closes = rsi.clean(*db.load_series(x["symbol"]), x["symbol"])
        for frame in config.FRAMES:
            write(out / "rsi" / frame / file_name(x["symbol"]), rsi_history(x, frame, days, closes))
        body = analysis(x, engine)
        if body["news"].get("failed"):
            failed_news.append(x["symbol"])
        write(out / "stock" / file_name(x["symbol"]), body)
    problems = engine._each(everything, one)
    if problems:
        raise SystemExit("Some pages could not be written: %s" % problems[:3])
    log.info("%s: %d pages, %d in the lists, headlines missing for %d.", market, len(everything), len(active), len(failed_news))
    return {"count": len(active), "nifty": sum(x["symbol"] in nifty for x in active), "quiet": len(everything) - len(active)}


def main(target):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    out = Path(target)
    if out.exists() and any(out.iterdir()) and not (out / "data" / "meta.json").exists():
        raise SystemExit("%s holds other files. Pick an empty folder." % out)
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(SITE, out)
    meta = {"markets": {}}
    for engine in (AllStocks(), crypto.CryptoEngine()):
        engine.refresh(send=False)
        wanted = len(engine.tracked()) if engine.market == "stocks" else crypto.KEEP
        log.info("%s: %d of %d read. %s", engine.market, len(engine.stocks), wanted, engine.status["error"] or "")
        if len(engine.stocks) < LEAST_BUILT * wanted:
            raise SystemExit("Too much data is missing, so the site was not updated.")
        meta["markets"][engine.market] = publish(engine, out / "data")
    index = config.MARKETS["stocks"].index  # what dummy trades are compared with
    try:
        AllStocks().fetch_history(index)
    except yahoo.DataError as e:
        log.info("The index keeps its last saved prices. %s", e)
    days, closes = db.load_series(index)
    write(out / "data" / "index.json", {"days": steps(days), "closes": [round(c, 2) for c in closes]})
    code = {name: (config.HERE / (name + ".py")).read_text(encoding="utf-8") for name in IN_BROWSER}
    write(out / "data" / "code.json", code)
    write(out / "data" / "groww.json", json.loads(config.GROWW_PAGES.read_text(encoding="utf-8")))
    write(out / "data" / "meta.json", {"updated": time.time(), **meta})
    db.conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")


if __name__ == "__main__":
    main(sys.argv[1])
