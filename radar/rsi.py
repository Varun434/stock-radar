"""RSI on daily, weekly and monthly prices, and the search for record lows.

Prices are cleaned day by day, then the last close of each day, week or month is used. The
current week and month use the latest price, so their RSI moves until they end.
"""
from collections import namedtuple
from datetime import date

from . import config

# Free price data has two faults that would fake a record-low RSI:
#  1. Single bad prints, where the price jumps and is back within days.
#  2. Demergers, bonus issues and splits that were never adjusted for.
SPIKE = 0.30            # a jump this big that reverses is a bad print
SPIKE_MAX_DAYS = 5
BREAK_DOWN, BREAK_UP = -0.38, 0.60   # one-day moves treated as corporate actions
SUSPECT_DOWN = -0.25                 # kept, but shown as "check this one"

# Real one-day crashes beyond BREAK_DOWN, which must stay in the record.
REAL_CRASHES = {("YESBANK.NS", 18327)}  # 6 March 2020


# Coins really do move this much, so for them only wilder jumps that reverse count as bad prints. Some
# also have an older coin's prices in front of theirs, which a jump this many times over gives away.
COIN_SPIKE = 0.5
OTHER_COIN = 20


def clean(days, closes, symbol=""):
    """Drops short-lived bad prints, and prices from before a coin was itself."""
    coin = config.market_of(symbol).key == "crypto"
    days, closes = _drop_spikes(days, closes, COIN_SPIKE if coin else SPIKE)
    if coin:
        start = max((i for i in range(1, len(closes)) if closes[i] / closes[i - 1] > OTHER_COIN), default=0)
        days, closes = days[start:], closes[start:]
    return days, closes


def _drop_spikes(days, closes, spike):
    keep_d, keep_c = [], []
    i, n = 0, len(closes)
    while i < n:
        if keep_c:
            base = keep_c[-1]
            if abs(closes[i] / base - 1) > spike:
                back = next((j for j in range(i + 1, min(i + 1 + SPIKE_MAX_DAYS, n))
                             if abs(closes[j] / base - 1) < 0.15), None)
                if back is not None and all(abs(closes[k] / base - 1) > spike * 0.8 for k in range(i, back)):
                    i = back
                    continue
        keep_d.append(days[i])
        keep_c.append(closes[i])
        i += 1
    return keep_d, keep_c


def rejoin(days, closes, symbol=""):
    """Prices with corporate-action jumps taken out, so that only real moves are left."""
    if config.market_of(symbol).key == "crypto":  # coins have no corporate actions, only real crashes
        return list(closes)
    out = closes[:1]
    for i in range(1, len(closes)):
        move = closes[i] / closes[i - 1] - 1
        reset = (move <= BREAK_DOWN or move >= BREAK_UP) and (symbol, days[i]) not in REAL_CRASHES
        out.append(out[-1] * (1 if reset else 1 + move))
    return out


def series(closes, period=config.RSI_PERIOD):
    """Wilder's RSI for each close. None until there are enough prices."""
    out = [None] * len(closes)
    gain = loss = 0.0
    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        up, down = max(change, 0.0), max(-change, 0.0)
        if i <= period:
            gain += up / period
            loss += down / period
        else:
            gain = (gain * (period - 1) + up) / period
            loss = (loss * (period - 1) + down) / period
        if i >= period:
            total = gain + loss
            out[i] = 50.0 if total < 1e-12 else 100.0 * gain / total
    return out


# One entry per day, week or month: its last trading day, closing price, price with resets taken out, RSI,
# whether that RSI can count as a record, and the position of its last day in the daily lists.
Bars = namedtuple("Bars", "frame days closes joined rsi ok ends")


def _group(frame, day):
    """The day, week or month a day belongs to. Weeks run Monday to Sunday."""
    if frame == "daily":
        return day
    if frame == "weekly":
        return (day + 3) // 7  # day 0, 1 January 1970, was a Thursday
    d = date.fromordinal(day + 719163)
    return d.year, d.month


def _settled_days(days, closes):
    """Days whose RSI rests on enough real price moves, going by the 50 days before each."""
    window = 50
    stale = [0] * len(closes)
    for i in range(1, len(closes)):
        if closes[i] == closes[i - 1]:
            stale[i] = 1
        elif days[i] - days[i - 1] > 15:
            stale[i] = window
    ok, running = [], 0
    for i in range(len(closes)):
        running += stale[i] - (stale[i - window] if i >= window else 0)
        ok.append(i >= config.FRAMES["daily"].warmup and running <= 10)
    return ok


def _settled(frame, days, closes, ends):
    """The same for weeks and months: few or frozen prices give RSI near 0 or 100 that means nothing."""
    rule, poor = config.FRAMES[frame], []
    for m, end in enumerate(ends):
        start = ends[m - 1] if m else -1
        moved = sum(closes[k] != closes[k - 1] for k in range(max(1, start + 1), end + 1))
        # A week can be short because of holidays, so there it is enough that the price moved.
        few = moved < 8 if frame == "monthly" else moved < min(2, end - start)
        gap = m and days[end] - days[start] > rule.longest_gap
        poor.append(bool(gap or (few and 0 < m < len(ends) - 1)))
    ok, clean_run = [], 0
    for m, bad in enumerate(poor):
        clean_run = 0 if bad else clean_run + 1
        ok.append(m >= rule.warmup and clean_run > rule.warmup)
    return ok


def bars(frame, days, closes, symbol="", joined=None):
    """RSI on one timeframe. `joined` saves work when several timeframes are made from the same prices."""
    joined = joined or rejoin(days, closes, symbol)
    if frame == "daily":
        return Bars(frame, days, closes, joined, series(joined), _settled_days(days, closes), range(len(days)))
    ends, seen = [], None
    for i, day in enumerate(days):
        group = _group(frame, day)
        if group == seen:
            ends[-1] = i
        else:
            ends.append(i)
            seen = group
    last = [joined[i] for i in ends]
    return Bars(frame, [days[i] for i in ends], [closes[i] for i in ends], last, series(last),
                _settled(frame, days, closes, ends), ends)


def troughs(b, count=8):
    """Deepest distinct RSI lows, some distance apart. Returns positions."""
    spacing = config.FRAMES[b.frame].spacing
    order = sorted((i for i in range(len(b.rsi)) if b.ok[i]), key=b.rsi.__getitem__)
    picked = []
    for i in order:
        if all(abs(i - p) >= spacing for p in picked):
            picked.append(i)
            if len(picked) == count:
                break
    return picked


def suspect_drop(days, closes, b, i):
    """A big one-day fall at or shortly before position i, which may be a corporate action."""
    back = config.FRAMES[b.frame].lookback
    for j in range(max(1, b.ends[i - back - 1] + 1 if i > back else 1), b.ends[i] + 1):
        move = closes[j] / closes[j - 1] - 1
        if BREAK_DOWN < move <= SUSPECT_DOWN:
            return {"day": days[j], "move": move}
    return None


def summary(days, closes, b, near_points):
    """Where RSI is now against the lowest it had been in any earlier day, week or month."""
    values, n = b.rsi, len(b.days)
    candidates = [i for i in range(n - 1) if b.ok[i]]
    if len(candidates) < config.FRAMES[b.frame].settled or values[-1] is None:
        return None
    before = min(candidates, key=values.__getitem__)
    now, record = values[-1], values[before]
    at = n - 1 if now < record else before
    stage = "new_low" if now < record else "near" if now - record <= near_points else "normal"
    return {"rsi": now, "prev_rsi": values[-2], "record": values[at], "record_day": b.days[at],
            "previous_record": record, "previous_record_day": b.days[before],
            "record_price": b.closes[at], "price": closes[-1], "gap": max(0.0, now - record),
            "stage": stage, "last_day": days[-1], "first_day": days[0],
            "suspect": suspect_drop(days, closes, b, at)}
