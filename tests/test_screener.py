import pytest

from radar import facts, screener as S


@pytest.fixture(autouse=True)
def fixed_day(monkeypatch):
    from datetime import date
    monkeypatch.setattr(facts, "today", lambda: date(2026, 12, 24))


def one(q):
    spec = S.parse(q)
    assert not spec["ignored"], spec["ignored"]
    assert len(spec["groups"]) == 1
    return spec["groups"][0]


def test_the_three_examples_from_the_request():
    f, = one("give the list of the stocks whose RSI is maintained above the 40% mark")
    assert (f["f"], f["op"], f["value"], f["bars"]) == ("rsi_kept", ">", 40, 3)
    f, = one("list the stocks of company who are in profit in 1st quarter or this year")
    assert (f["f"], f["state"], f["quarter"]) == ("quarter", "profit", 1)
    assert "April to June 2026" in S.describe(f)
    f, = one("list stocks of the company that are increasing their profit each year")
    assert (f["f"], f["way"], f["item"], f["every"]) == ("steady", "up", "profit", "years")


@pytest.mark.parametrize("q,metric,op,value", [
    ("PE below 20", "pe", "<", 20), ("stocks with more than 15% ROE", "roe", ">", 15),
    ("market cap above 10,000 crore", "mcap_cr", ">", 10000), ("market cap over 2 lakh crore", "mcap_cr", ">", 200000),
    ("p/e less than 12", "pe", "<", 12), ("stocks down more than 20% in the last 6 months", "ret_6m", "<", -20),
    ("oversold stocks", "rsi_m", "<", 30), ("debt to equity under 0.5", "debt_equity", "<", 0.5)])
def test_metrics(q, metric, op, value):
    f, = one(q)
    assert (f["metric"], f["op"], f["value"]) == (metric, op, value)


def test_quarters():
    f, = one("loss making companies in Q2")
    assert (f["state"], f["quarter"]) == ("loss", 2)
    f, = one("companies in profit in Q4 FY26")
    assert "January to March 2026" in S.describe(f)


def test_or_and_and():
    assert len(S.parse("RSI below 30 or PE below 10")["groups"]) == 2
    assert len(one("IT or pharma stocks with ROE above 15")) == 2


def test_unknown_words_are_reported():
    assert "promoters" in S.parse("PE below 20 and promoters are buying")["ignored"]
    r = S.run(S.parse("which promoters are buying"), [{"name": "A", "sector": "B"}])
    assert r["total"] == 0


def test_missing_years_are_not_read_as_consecutive():
    f = {"f": "steady", "way": "up", "item": "profit", "every": "years", "count": None}
    gap = {"profit_years": [["2021-12-31", 1], ["2022-12-31", 2], ["2025-03-31", 3], ["2026-03-31", 4]]}
    full = {"profit_years": [["2023-03-31", 1], ["2024-03-31", 2], ["2025-03-31", 3]]}
    dip = {"profit_years": [["2023-03-31", 1], ["2024-03-31", 5], ["2025-03-31", 3]]}
    assert [S.test(x, f) for x in (gap, full, dip)] == [None, True, False]


def test_ai_filters_are_checked():
    spec = S.validate({"groups": [[{"f": "metric", "metric": "pe", "op": "<", "value": "20"}, {"f": "drop table"},
                                   {"f": "metric", "metric": "__class__", "op": "<", "value": 1}]], "sort": ["nope", True]})
    assert len(spec["groups"][0]) == 1 and spec["sort"] is None


@pytest.mark.parametrize("q", [
    "Stocks under 100 rs with Rsi above 40 for 3 months", "Price under 100 and Rsi above 40 for 3 months",
    "stocks below ₹100 and RSI above 40 for 3 months", "RSI above 40 for 3 months and under 100 rupees",
    "shares priced under 100 whose RSI stayed above 40 for any 3 months"])
def test_price_in_rupees_with_any_three_months(q):
    kept, amount = one(q)
    assert (kept["f"], kept["bars"], kept["when"]) == ("rsi_kept", 3, "any")
    assert (amount["metric"], amount["op"], amount["value"]) == ("price", "<", 100)


def test_bare_amounts_do_not_steal_other_numbers():
    for q, metric in (("stocks under 20 PE", "pe"), ("stocks above 15% ROE", "roe"), ("stocks above 200 DMA", "vs_dma200"),
                      ("companies with market cap under 500 crore", "mcap_cr"), ("stocks under 100", "price")):
        f, = one(q)
        assert f["metric"] == metric, q


def test_any_stretch_or_only_the_latest():
    any_time, = one("RSI above 40 for 3 months")
    latest, = one("RSI above 40 for the last 3 months")
    days = [20000 + 30 * i for i in range(30)]
    held_before, long_ago, still, too_short = ({"frames": {"monthly": {"tail": tail, "days": days}}} for tail in (
        [50] * 22 + [30] * 8, [50] * 10 + [30] * 20, [30] * 25 + [50] * 5, [50, 50, 30] * 10))
    assert [S.test(x, any_time) for x in (held_before, long_ago, still, too_short)] == [True, False, True, False]
    assert [S.test(x, latest) for x in (held_before, still)] == [False, True]
    assert S._stretch_end(held_before, any_time) == facts.iso_day(days[21])
    assert S._stretch_end(still, any_time) == "now"


def test_periods_fit_the_timeframe():
    for q, bars, said in (("RSI above 45 for the last 2 weeks", 1, "I used 1 month for 2 weeks"),
                          ("weekly RSI above 45 for the last 3 days", 1, "I used 1 week for 3 days"),
                          ("weekly RSI above 45 for 6 months", 26, "6 months (26 weeks)"),
                          ("daily RSI above 45 for 1 year", 252, "1 year (252 trading days)"),
                          ("daily RSI stayed above 45", 63, "you gave no period")):
        f, = one(q)
        assert f["bars"] == bars and said in S.describe(f), q


def test_the_picked_timeframe_is_used_only_when_none_is_named():
    for q in ("RSI below 30", "oversold stocks", "RSI near its all time low", "RSI above 40 for 3 months"):
        spec = S.parse(q, "weekly")
        assert spec["uses_frame"] and "Weekly RSI" in S.describe(spec["groups"][0][0]), q
    spec = S.parse("daily RSI below 30", "weekly")
    assert not spec["uses_frame"] and spec["groups"][0][0]["metric"] == "rsi_d"
    assert not S.parse("PE below 20", "weekly")["uses_frame"]
    assert S.parse("stocks with the lowest RSI", "daily")["sort"] == ["rsi_d", False]


def test_several_timeframes_together():
    def names(q):
        return [[f["metric"] for f in g] for g in S.parse(q)["groups"]]
    assert names("RSI above 60 on daily, weekly and monthly") == [["rsi_d", "rsi_w", "rsi_m"]]
    assert names("daily or weekly RSI below 30") == [["rsi_d"], ["rsi_w"]]
    assert names("daily RSI below 30 or weekly RSI below 30") == [["rsi_d"], ["rsi_w"]]
    assert S.parse("hourly RSI above 60")["ignored"] == ["hourly"]


def test_ai_filters_carry_a_timeframe():
    spec = S.validate({"groups": [[{"f": "rsi_kept", "frame": "weekly", "op": ">", "value": 40, "count": 3, "unit": "month", "when": "any"},
                                   {"f": "rsi_kept", "frame": "hourly", "op": ">", "value": 40, "count": 3, "unit": "month"},
                                   {"f": "near_record", "frame": "daily"}, {"f": "metric", "metric": "rsi_w", "op": "<", "value": 30}]]})
    assert [(f["f"], f.get("frame"), f.get("bars")) for f in spec["groups"][0]] == [
        ("rsi_kept", "weekly", 13), ("near_record", "daily", None), ("metric", None, None)]


@pytest.mark.parametrize("q", [
    "Stocks with prices under 100", "stock prices below 100", "stocks which cost less than 100", "shares cheaper than 100",
    "under 100 stocks", "price upto 100", "price within ₹100", "price not more than 100", "price less then 100",
    "stocks with rate below 100", "ltp below 100", "price under hundred", "stocks that trade under 100"])
def test_many_ways_to_say_a_price(q):
    amount, = one(q)
    assert (amount["metric"], amount["op"], amount["value"]) == ("price", "<", 100)
    kept, amount = one(q + " and RSI above 40 for 3 months")
    assert (kept["f"], amount["metric"], amount["value"]) == ("rsi_kept", "price", 100)


@pytest.mark.parametrize("q", ["stocks between 50 and 100 rs", "price 50-100", "prices between 50 and 100"])
def test_price_range(q):
    assert [(f["metric"], f["op"], f["value"]) for f in one(q)] == [("price", ">", 50), ("price", "<", 100)]


def test_unknown_amounts_are_not_called_a_price():
    for q in ("promoters above 50", "PE below 20 and promoter holding over 50", "stocks with volume above 100000",
              "stocks with delivery between 50 and 100", "beta under 1"):
        spec = S.parse(q)
        assert spec["ignored"], q
        assert not any(f.get("metric") == "price" for g in spec["groups"] for f in g), q
