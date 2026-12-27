from radar import rsi


def walk(n=400, start=100.0):
    closes, p = [], start
    for i in range(n):
        p *= 1 + (0.012 if (i * 7) % 5 in (0, 2) else -0.007)
        closes.append(p)
    return list(range(n)), closes


def test_matches_the_published_wilder_example():
    # StockCharts' worked example of a 14-day RSI.
    closes = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826, 45.8931,
              46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328, 46.4116, 46.2222, 45.6439]
    values = rsi.series(closes)
    assert values[13] is None
    for got, want in zip(values[14:], [70.53, 66.32, 66.55, 69.41, 66.36, 57.97]):
        assert abs(got - want) < 0.1


def test_bad_prints_are_removed():
    days, closes = walk()
    spiked = closes[:]
    spiked[200] *= 5
    spiked[201] *= 5
    d, c = rsi.clean(days, spiked)
    assert len(c) == len(closes) - 2 and max(c) <= max(closes)


def test_month_uses_its_last_close():
    # 1 January 1970 is day 0, so this covers January, February and part of March.
    days = list(range(70))
    m = rsi.bars("monthly", days, [float(d + 1) for d in days])
    assert m.days == [30, 58, 69] and m.closes == [31.0, 59.0, 70.0]


def test_unadjusted_split_does_not_fake_a_low():
    days, closes = walk(2400)
    split = closes[:1500] + [c / 5 for c in closes[1500:]]
    plain, reset = rsi.bars("monthly", days, closes), rsi.bars("monthly", days, split)
    assert max(abs(a - b) for a, b in zip(plain.rsi[14:], reset.rsi[14:])) < 6


def test_real_crash_still_counts():
    days, closes = walk(2400)
    fallen = closes[:1500] + [c * 0.65 for c in closes[1500:]]
    plain, crashed = rsi.bars("monthly", days, closes), rsi.bars("monthly", days, fallen)
    assert min(crashed.rsi[45:52]) < min(plain.rsi[45:52]) - 15


def test_frozen_prices_cannot_set_a_record():
    days, closes = walk(2400)
    frozen = closes[:900] + [closes[899]] * 120 + closes[1020:]
    ok = rsi.bars("monthly", days, frozen).ok
    assert ok[28] and not any(ok[31:55]) and ok[70]


def test_stages():
    days, closes = walk(2400)
    p = closes[-1]
    ends = closes + [p * 0.99 ** k for k in range(1, 200)]
    d = list(range(len(ends)))
    r = rsi.summary(d, ends, rsi.bars("monthly", d, ends), 3)
    assert r["stage"] == "new_low" and r["rsi"] < r["previous_record"] and r["record"] == r["rsi"]
    r = rsi.summary(days, closes, rsi.bars("monthly", days, closes), 3)
    assert r["rsi"] >= r["record"]
    assert rsi.summary(days[:900], closes[:900], rsi.bars("monthly", days[:900], closes[:900]), 3) is None


def test_weeks_end_on_their_last_trading_day():
    # Day 0 was a Thursday, so the first week has 4 days and every later one 7.
    days = list(range(20))
    b = rsi.bars("weekly", days, [float(d + 1) for d in days])
    assert list(b.days) == [3, 10, 17, 19] and b.closes == [4.0, 11.0, 18.0, 20.0]


def test_daily_bars_are_the_prices_themselves():
    days, closes = walk(300)
    b = rsi.bars("daily", days, closes)
    assert list(b.days) == days and b.rsi == rsi.series(rsi.rejoin(days, closes))
    assert not b.ok[99] and b.ok[100]


def test_every_timeframe_finds_a_new_low():
    days, closes = walk(2400)
    fallen = closes + [closes[-1] * 0.99 ** k for k in range(1, 200)]
    d = list(range(len(fallen)))
    for frame in ("daily", "weekly", "monthly"):
        r = rsi.summary(d, fallen, rsi.bars(frame, d, fallen), 3)
        assert r["stage"] in ("new_low", "near"), frame
        short = d[:120]
        assert rsi.summary(short, fallen[:120], rsi.bars(frame, short, fallen[:120]), 3) is None


def test_frozen_prices_cannot_set_a_daily_or_weekly_record():
    days, closes = walk(2400)
    frozen = closes[:900] + [closes[899]] * 60 + closes[960:]
    assert not any(rsi.bars("daily", days, frozen).ok[915:955])
    weekly = rsi.bars("weekly", days, frozen)
    assert weekly.ok[127] and not any(weekly.ok[131:180]) and weekly.ok[200]
