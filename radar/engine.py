"""Keeps data fresh, spots record-low RSI and sends alerts."""
import html
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import requests

from . import config, db, facts, telegram, value, yahoo

log = logging.getLogger("radar")
DAY = 86400
WORKERS = 5
REARM_POINTS = 4  # RSI must climb this far past the alert line before the same stock can alert again


class Engine:
    market = "stocks"
    def __init__(self):
        self.lock = threading.Lock()      # one refresh at a time
        self.stocks = {}
        self.medians = {}
        self.quoted = {}  # when each traded stock's price was last read
        self.status = {"busy": False, "step": "", "done": 0, "total": 0, "last_scan": None, "error": None}
        self.wake = threading.Event()

    def settings(self):
        return db.settings(self.market)

    # --- loading ----------------------------------------------------------

    def _step(self, step, total=0):
        self.status.update(step=step, done=0, total=total)

    def _each(self, items, work):
        """Runs work over items a few at a time and returns those that failed."""
        failed = []

        def one(item):
            try:
                work(item)
            except yahoo.DataError as e:
                failed.append((item, str(e)))
            self.status["done"] += 1
        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(one, items))
        return failed

    def fetch_history(self, symbol):
        days, closes, meta = yahoo.history(symbol)
        if days:
            db.put("splits", symbol, meta.get("splits", []))
            db.save_series(symbol, days, closes)
        db.put("history", symbol, {"count": len(days)})
        return days

    def fetch_fundamentals(self, symbol):
        db.put("fundamentals", symbol, yahoo.fundamentals(symbol))

    def refresh_universe(self):
        """The official Nifty 500 list changes twice a year. Falls back to the bundled copy."""
        if db.ages("universe_try").get("main", 1e9) < 7 * DAY:
            return
        db.put("universe_try", "main", 1)
        try:
            r = requests.get("https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
                             timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            rows = facts.parse_universe(r.text.splitlines())
            if len(rows) > 400:
                db.put("universe", "main", rows)
        except (requests.RequestException, KeyError):
            log.info("Kept the saved stock list, the NSE site did not answer.")

    def fx(self):
        rate = db.get("fx", "USD", DAY)
        if rate is None:
            try:
                _, closes, _ = yahoo.history("INR=X")
                rate = closes[-1] if closes else None
            except yahoo.DataError:
                rate = None
            if rate:
                db.put("fx", "USD", rate)
            else:
                rate = db.get("fx", "USD")
        return {"USD": rate} if rate else {}

    def update_prices(self, symbols):
        """Adds the latest closes, and re-reads the full history where that is needed."""
        stale = []
        batches = [symbols[i:i + 20] for i in range(0, len(symbols), 20)]
        self._step("Checking latest prices", len(batches))

        def one(batch):
            for symbol, (days, closes) in yahoo.recent(batch).items():
                old_days, old_closes = db.load_series(symbol)
                if not old_days:
                    stale.append(symbol)
                    continue
                known = dict(zip(old_days, old_closes))
                shared = [(known[d], c) for d, c in zip(days[:-1], closes) if d in known and d != old_days[-1]]
                if days and (days[0] > old_days[-1] or any(abs(a / b - 1) > 0.01 for a, b in shared)):
                    # Too long since the last update, or a split changed every past price.
                    stale.append(symbol)
                    continue
                merged = dict(zip(days, closes))
                keep = [i for i, d in enumerate(old_days) if d not in merged]
                all_days = [old_days[i] for i in keep] + days
                all_closes = [old_closes[i] for i in keep] + closes
                order = sorted(range(len(all_days)), key=all_days.__getitem__)
                db.save_series(symbol, [all_days[i] for i in order], [all_closes[i] for i in order])
        failed = self._each(batches, one)
        if stale:
            self._step("Reading price history", len(stale))
            failed += self._each(stale, self.fetch_history)
        return failed

    def compute(self):
        self._step("Working out RSI and scores")
        near = self.settings()["near_points"]
        fx = self.fx()
        built = [facts.build(u["symbol"], u["name"], u["sector"], near, fx) for u in facts.universe()]
        built = [b for b in built if b]
        self.medians = value.complete(built)
        self.stocks = {b["symbol"]: b for b in built}

    def tracked(self):
        return [u["symbol"] for u in facts.universe()]

    def read_accounts(self, symbols):
        ages = db.ages("fundamentals")
        old = [s for s in symbols if ages.get(s, 1e9) > 7 * DAY]
        if not old:
            return []
        self._step("Reading company accounts", len(old))
        return self._each(old, self.fetch_fundamentals)

    def refresh(self, send=True):
        """One full pass. Safe to call at any time; a second call waits its turn."""
        with self.lock:
            self.status.update(busy=True, error=None)
            try:
                self.refresh_universe()
                symbols = self.tracked()
                have, tried = db.series_symbols(), db.ages("history")
                missing = [s for s in symbols if s not in have and tried.get(s, 1e9) > DAY]
                failed = []
                if missing:
                    self._step("First-time setup: reading every price since listing", len(missing))
                    failed += self._each(missing, self.fetch_history)
                rest = [s for s in symbols if s in have]
                if rest:
                    failed += self.update_prices(rest)
                failed += self.read_accounts(symbols)
                self.compute()
                if failed:
                    self.status["error"] = "%d of the lookups failed: %s" % (len(failed), failed[0][1])
                if send:
                    self.check_alerts()
                self.status["last_scan"] = time.time()
            finally:
                self.status.update(busy=False, step="", done=0, total=0)

    # --- alerts -----------------------------------------------------------

    def check_alerts(self):
        s = self.settings()
        if not (s["alerts_on"] and s["telegram_token"] and s["telegram_chat_id"]):
            return []
        return [hit for frame in config.FRAMES if frame in s["alert_frames"] for hit in self._check_frame(frame, s)]

    def _check_frame(self, frame, s):
        key = frame if self.market == "stocks" else "%s-%s" % (self.market, frame)
        state = db.get("alert_state", key) or {}
        fresh = []
        newest = max((x["last_day"] for x in self.stocks.values()), default=0)
        for symbol, x in self.stocks.items():
            r = x["frames"][frame]["record"]
            if not r:
                continue
            last = state.get(symbol)
            if r["stage"] == "normal":
                if last and r["gap"] > s["near_points"] + REARM_POINTS:
                    del state[symbol]
                continue
            if newest - x["last_day"] > 5:
                continue  # suspended or delisted, so its price is old news
            # One alert when it gets close and one more if it breaks the record.
            if last is None or (r["stage"] == "new_low" and last == "near"):
                fresh.append((x, r))
        for part in _chunks(fresh, 10):
            try:
                telegram.send(s["telegram_token"], s["telegram_chat_id"], alert_text(part, frame, config.MARKETS[self.market]))
            except telegram.TelegramError as e:
                self.status["error"] = "An alert could not be sent. %s" % e
                break  # not marked as sent, so the next scan tries again
            for x, r in part:
                db.add_alert(x["symbol"], frame, r["stage"], r["rsi"], r["previous_record"], x["price"])
                state[x["symbol"]] = r["stage"]
        db.put("alert_state", key, state)
        return fresh

    # --- schedule ---------------------------------------------------------

    def run_forever(self):
        while True:
            try:
                self.refresh()
            except Exception as e:  # keep the watcher alive whatever happens
                log.exception("Scan failed")
                self.status["error"] = "The last scan failed: %s" % e
            self.wake.wait(self.pause())
            self.wake.clear()

    def pause(self):
        """Seconds until the next scan: often while the market is open, rarely when it is not."""
        now = datetime.now(config.MARKET_TZ)
        minute = now.hour * 60 + now.minute
        opens, closes = (h * 60 + m for h, m in (config.MARKET_OPEN, config.MARKET_CLOSE))
        step = max(5, int(self.settings()["scan_minutes"]))
        if now.weekday() < 5 and opens - step <= minute <= closes + 45:
            return step * 60
        return 3600


def _chunks(items, n):
    return [items[i:i + n] for i in range(0, len(items), n)]


def alert_text(pairs, frame, market):
    now, when, moves = {
        "daily": ("RSI today", "on %d %b %Y", "Today's RSI can still change until the %s." % (
            "market closes" if market.key == "stocks" else "day ends at 5:30 am India time")),
        "weekly": ("RSI this week so far", "in the week to %d %b %Y", "This week's RSI can still change until the week ends."),
        "monthly": ("RSI this month so far", "in %b %Y", "This month's RSI can still change until the month ends."),
    }[frame]
    lines = []
    for x, r in pairs:
        head = "🔴 <b>%s</b> just hit a new all-time low %s RSI" if r["stage"] == "new_low" \
            else "🟠 <b>%s</b> is close to its all-time low %s RSI"
        lines.append(head % (html.escape(x["name"]), frame))
        lines.append("%s: %.1f. Previous lowest: %.1f %s." % (
            now, r["rsi"], r["previous_record"], date.fromordinal(r["previous_record_day"] + 719163).strftime(when)))
        extra = "Price " + config.money(x["price"], market)
        if x.get("score") is not None:
            extra += ". Score %d out of 100" % x["score"]
        lines.append(extra + ".\n")
    lines.append("A very low RSI means heavy selling. %s Check why it fell before acting." % moves)
    return "\n".join(lines)
