"""The crypto side: which coins to follow, what is known about each, and how they are scored.

A coin has no profits or accounts, so there is no fair price. In its place, today's price is set
against what the coin usually cost, and the score rests on size, trading, age, supply and trend.
"""
import math
import re
import statistics
import time

from . import config, db, facts, rsi, yahoo
from .engine import DAY, Engine
from .value import _check, _part, _pct, label, news_part, scale

MARKET = config.MARKETS["crypto"]
KEEP = 200             # coins followed, largest first
CANDIDATES = 320       # read before stablecoins, copies and coins with unusable prices are taken out
MIN_VOLUME = 2e6       # dollars traded a day, below which prices mean little
MIN_DAYS = 90
SMALLEST = 0.0002      # Yahoo rounds past prices to six decimals, which ruins RSI for coins cheaper than this
NOT_A_COIN = re.compile(r"wrapped|staked|restaked|bridged|tokenized|tokenised|\bgold\b|\bLP\b|\b(?:BTC|ETH|USD|EUR)\b|USDC|USDT|\(Ondo\)", re.I)
COPIED = ("BTC-USD", "ETH-USD", "BNB-USD", "SOL-USD", "XRP-USD", "TRX-USD", "AVAX-USD", "HYPE32196-USD")
SIZES = ((1e10, "Large (over $10 billion)"), (1e9, "Medium ($1 to $10 billion)"), (0, "Small (under $1 billion)"))


def read_coin(q, rank):
    code = q["symbol"][:-4]
    short = re.sub(r"(?<=[A-Za-z])\d{4,}$", "", code)  # Yahoo adds a number when two coins share a code
    name = re.sub(r" USD$", "", q.get("shortName") or q.get("longName") or short).strip()
    size = q.get("marketCap") or 0
    link = q.get("coinMarketCapLink") or ""
    return {"symbol": q["symbol"], "code": name if code.isdigit() else short, "name": name, "rank": rank, "mcap": size,
            "volume": q.get("volume24Hr") or q.get("regularMarketVolume") or 0,
            "supply": q.get("circulatingSupply") or None, "max_supply": q.get("maxSupply") or None,
            "link": link if link.startswith("https://coinmarketcap.com/") else None}


def _moves(symbol):
    days, closes = rsi.clean(*db.load_series(symbol), symbol)
    return {d: b / a - 1 for d, a, b in zip(days[-120:], closes[-121:], closes[-120:])} if len(days) > 121 else {}


def unusable(symbol, days, closes, leaders):
    """Why a coin is not followed: "new", "rounded", "stable" or "copy". None when it is fine."""
    if len(days) < MIN_DAYS:
        return "new"
    if closes[-1] < SMALLEST and not db.get("via", symbol):
        return "rounded"
    n = min(120, len(closes) - 1)
    moves = {d: b / a - 1 for d, a, b in zip(days[-n:], closes[-n - 1:], closes[-n:])}
    if statistics.median(map(abs, moves.values())) < 0.004:
        return "stable"
    for leader, theirs in leaders.items():
        gaps = [abs(moves[d] - theirs[d]) for d in moves if d in theirs]
        if leader != symbol and len(gaps) > 50 and statistics.median(gaps) < 0.003:
            return "copy"
    return None


def usual_price(f):
    """What the coin has usually cost, in the place where a stock has its fair price."""
    methods = []
    if f.get("average_1y"):
        methods.append({"name": "Its average over 1 year", "weight": 50, "price": f["average_1y"],
                        "how": "The average daily closing price of the last 12 months."})
    if f.get("average_4y"):
        methods.append({"name": "Its average over 4 years", "weight": 50, "price": f["average_4y"],
                        "how": "The average over about one full crypto cycle of rises and falls."
                               if f["history_days"] >= 1460 else "The average since its prices start, as it has under 4 years of them."})
    if not methods:
        return {"price": None, "why_not": "This coin has under a year of prices, too few to say what it usually costs."}
    if len(methods) == 1:
        methods[0]["weight"] = 100
    usual = sum(m["price"] * m["weight"] for m in methods) / 100
    low, high = min(m["price"] for m in methods), max(m["price"] for m in methods)
    gap = (f["price"] / usual - 1) * 100
    verdict = "Below usual" if gap < -25 else "Above usual" if gap > 25 else "Near usual"
    trust = "low" if len(methods) < 2 or high / low > 3 else "medium"
    return {"price": usual, "low": low, "high": high, "gap": gap, "upside": (usual / f["price"] - 1) * 100,
            "verdict": verdict, "trust": trust, "methods": methods, "odd": False}


def _strength(f):
    checks = []
    if f.get("mcap"):
        checks.append(_check("Size", config.big_money(f["mcap"], MARKET),
                             scale(math.log10(f["mcap"]), [(7.5, 0), (8.5, 25), (9.5, 55), (10.5, 80), (11.5, 100)]),
                             "The value of all its coins together. Bigger coins are harder to push around.", 2))
        if f.get("volume"):
            share = f["volume"] / f["mcap"] * 100
            checks.append(_check("Trading in 24 hours", config.big_money(f["volume"], MARKET),
                                 scale(share, [(0, 0), (0.5, 25), (2, 60), (5, 90), (15, 100), (50, 60), (120, 20)]),
                                 "%.1f%% of its size changed hands. Very little makes selling hard, and more than half "
                                 "can mean hype or faked trades." % share, 1.5))
    years = f["history_days"] / 365
    checks.append(_check("Track record", "%.1f years" % years, scale(years, [(0, 5), (2, 35), (5, 75), (8, 100)]),
                         "How long its prices go back. Most coins fade within a few years.", 1.5))
    if f.get("supply_out") is not None:
        checks.append(_check("Coins already out", "%.0f%%" % f["supply_out"], scale(f["supply_out"], [(10, 0), (50, 45), (80, 80), (95, 100)]),
                             "Share of the most coins there can ever be. Coins still to come can push the price down."))
    elif f.get("supply"):
        checks.append(_check("Coins already out", "No limit", 45, "New coins can be made without a fixed limit."))
    return _part("Coin strength", 40, checks)


def _price_paid(f, usual):
    checks = []
    if usual.get("price"):
        s = scale(usual["gap"], [(-90, 30), (-60, 70), (-30, 80), (0, 60), (50, 35), (150, 10)])
        checks.append(_check("Price against its usual price", _pct(usual["gap"]), (s + 50) / 2 if usual["trust"] == "low" else s,
                             "Below zero is cheaper than usual. A coin that is dying also looks cheap.", 2))
    if f.get("from_peak") is not None and f["history_days"] >= 365:
        checks.append(_check("Below its highest price", _pct(f["from_peak"]), scale(f["from_peak"], [(-97, 10), (-85, 40), (-60, 75), (-30, 60), (0, 40)]),
                             "Most coins that fall over 90% never get back to their high."))
    return _part("Price paid", 25, checks)


def _trend(f):
    checks = []
    if f.get("vs_dma200") is not None:
        checks.append(_check("Against its 200-day average", _pct(f["vs_dma200"]), scale(f["vs_dma200"], [(-60, 5), (-20, 30), (0, 55), (30, 90), (80, 75), (200, 35)]),
                             "Above the average means the longer trend is up.", 2))
    if f.get("ret_6m") is not None:
        checks.append(_check("Last 6 months", _pct(f["ret_6m"]), scale(f["ret_6m"], [(-70, 0), (0, 50), (50, 90), (100, 100)]), "Change in price."))
    if f.get("rsi_m") is not None:
        checks.append(_check("Monthly RSI", "%.0f" % f["rsi_m"], scale(f["rsi_m"], [(20, 30), (35, 40), (50, 65), (60, 80), (70, 70), (80, 45), (90, 25)]),
                             "Below 40 means months of heavy selling, above 70 months of heavy buying."))
    return _part("Price trend", 25, checks)


def score(f, usual, news=None):
    parts = [_strength(f), _price_paid(f, usual), _trend(f), {**news_part(news), "weight": 10}]
    missing = [p["name"] for p in parts if p["score"] is None]
    if not f.get("mcap"):
        return {"score": None, "label": None, "parts": parts, "missing": ["Size"]}
    used = [p for p in parts if p["score"] is not None]
    total = sum(p["score"] * p["weight"] for p in used) / sum(p["weight"] for p in used)
    return {"score": round(total), "label": label(total), "parts": parts, "missing": missing}


def summary(f, usual, result):
    if result["score"] is None:
        return ["We could not find this coin's size and trading figures, so there is no score."]
    out, checks = [], [c for p in result["parts"][:3] for c in p["checks"]]
    for start, picked in (("What looks good: ", sorted((c for c in checks if c["score"] >= 70), key=lambda c: -c["score"])[:2]),
                          ("What to watch: ", sorted((c for c in checks if c["score"] <= 35), key=lambda c: c["score"])[:2])):
        if picked:
            out.append(start + " and ".join("%s (%s)" % (c["label"][0].lower() + c["label"][1:].replace(" RSI", " RSI"), c["value"]) for c in picked) + ".")
    if usual.get("price"):
        gap = abs(usual["gap"])
        out.append("Today's price is %s its usual price of %s." % (
            "about the same as" if gap < 3 else "%.0f%% %s" % (gap, "below" if usual["gap"] < 0 else "above"), config.money(usual["price"], MARKET)))
    else:
        out.append(usual["why_not"])
    r = f["frames"][config.MAIN_FRAME]["record"]
    if r and r["stage"] != "normal":
        out.append("Monthly RSI is at or near the lowest it has ever been, which means unusually heavy selling.")
    out.append("Coins have no profits to value them by, so this score is a rougher guide than the one for stocks.")
    return out


def build(coin, near_points):
    symbol = coin["symbol"]
    days, closes = rsi.clean(*db.load_series(symbol), symbol)
    if len(days) < 20:
        return None
    f = {**coin, "market": "crypto"}
    f.update(facts.price_facts(days, closes, symbol, near_points))
    if coin.get("supply"):
        f["mcap"] = coin["supply"] * f["price"]
    f["sector"] = next(name for least, name in SIZES if (f.get("mcap") or 0) >= least)
    # Sizes are kept in units of ten million, the same as crores of rupees for stocks.
    f["mcap_cr"] = f["mcap"] / facts.CRORE if f.get("mcap") else None
    f["volume_cr"] = f["volume"] / facts.CRORE if f.get("volume") else None
    if coin.get("supply") and coin.get("max_supply"):
        f["supply_out"] = min(100.0, coin["supply"] / coin["max_supply"] * 100)
    f["peak"] = max(closes)
    f["from_peak"] = (closes[-1] / f["peak"] - 1) * 100
    if len(closes) >= 365:
        f["average_1y"] = statistics.fmean(closes[-365:])
    if len(closes) >= 730:
        f["average_4y"] = statistics.fmean(closes[-1460:])
    usual = usual_price(f)
    f["fair_verdict"], f["upside"] = usual.get("verdict"), usual.get("upside")
    f["score"] = score(f, usual)["score"]
    return f


class CryptoEngine(Engine):
    market = "crypto"

    def __init__(self):
        super().__init__()
        self.left_out = []  # large coins whose free prices cannot be used

    def refresh_universe(self):
        if db.ages("coins").get("main", 1e9) < 3000:
            return
        self._step("Reading the list of coins")
        try:
            quotes = yahoo.coins()
        except yahoo.DataError:
            if not db.get("coins", "main"):
                raise
            return
        if len(quotes) > 300:
            db.put("coins", "main", [read_coin(q, i + 1) for i, q in enumerate(quotes)])

    def listed(self):
        return db.get("coins", "main") or []

    def tracked(self):
        picked = [c for c in self.listed() if c["volume"] >= MIN_VOLUME and not NOT_A_COIN.search(c["name"])]
        return [c["symbol"] for c in picked[:CANDIDATES]]

    def read_accounts(self, symbols):
        return []  # coins have none

    def fetch_history(self, symbol):
        days, closes, _ = yahoo.history(symbol)
        if closes and closes[-1] < SMALLEST:
            better = self._finer(symbol)
            if better:
                days, closes = better
                db.put("via", symbol, "KRW")
        if days:
            db.save_series(symbol, days, closes)
        db.put("history", symbol, {"count": len(days)})
        return days

    def _finer(self, symbol):
        """Prices in Korean won have a thousand times more room before rounding. Turned back into dollars."""
        days, closes, _ = yahoo.history(symbol[:-3] + "KRW")
        if not days:
            return None
        if time.time() - getattr(self, "won_read", 0) > DAY / 4:
            self.won, self.won_read = yahoo.history("KRW=X")[:2], time.time()
        rates, out, i = self.won, [], 0
        for day, close in zip(days, closes):
            while i < len(rates[0]) - 1 and rates[0][i + 1] <= day:
                i += 1
            out.append(close / rates[1][i])
        return days, out

    def update_prices(self, symbols):
        fine = db.ages("via")
        failed = super().update_prices([s for s in symbols if s not in fine])
        return failed + self._each([s for s in symbols if s in fine], self.fetch_history)

    def compute(self):
        self._step("Working out RSI and scores")
        near = self.settings()["near_points"]
        coins, wanted = {c["symbol"]: c for c in self.listed()}, self.tracked()
        leaders = {s: _moves(s) for s in COPIED}
        built, left = {}, []
        for symbol in wanted:
            days, closes = rsi.clean(*db.load_series(symbol), symbol)
            why = unusable(symbol, days, closes, leaders)
            if why == "rounded":
                left.append(coins[symbol]["name"])
            if not why:
                built[symbol] = build(coins[symbol], near)
                if len(built) == KEEP:
                    break
        self.stocks, self.left_out = built, left

    def look_up(self, symbol):
        """A coin outside the followed list, read on demand."""
        if db.ages("history").get(symbol, 1e9) > 3600 or not db.load_series(symbol)[0]:
            self.fetch_history(symbol)
        coin = next((c for c in self.listed() if c["symbol"] == symbol), None)
        if not coin:
            q = next((q for q in yahoo.search(symbol, "CRYPTOCURRENCY") if q["symbol"] == symbol), {"symbol": symbol})
            coin = {**read_coin({**q, "shortName": q.get("shortname") or q.get("longname")}, None), "volume": None}
        closes = db.load_series(symbol)[1]
        if closes and closes[-1] < SMALLEST and not db.get("via", symbol):
            raise yahoo.DataError("The free prices for %s are rounded too much to work out RSI or a dummy trade." % coin["name"])
        return build(coin, self.settings()["near_points"])

    def pause(self):
        return max(5, int(self.settings()["scan_minutes"])) * 60 if self.stocks else 120  # crypto never closes
