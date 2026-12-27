import math

import pytest

from radar import config, crypto, news, rsi, screener as S

def wave(n, size=5.0, swing=0.4):
    return [size * (1 + swing * math.sin(i / 25) + 0.03 * math.sin(i * 2.1)) for i in range(n)]


def test_real_crashes_stay_but_another_coins_prices_go():
    crash = wave(200) + [v * .02 for v in wave(200)]
    days = list(range(400))
    assert rsi.clean(days, crash, "AAA-USD")[1] == crash
    reused = [0.001] * 100 + wave(300)
    assert rsi.clean(days, reused, "AAA-USD")[0][0] == 100


def test_stablecoins_copies_and_rounded_prices_are_left_out():
    days, base = list(range(300)), wave(300)
    moves = {d: b / a - 1 for d, a, b in zip(days[1:], base, base[1:])}
    why = lambda closes, n=300: crypto.unusable("X-USD", days[:n], closes[:n], {"BTC-USD": moves})
    assert why([1 + .0005 * (i % 2) for i in days]) == "stable"
    assert why([v * 20 for v in base]) == "copy"
    assert why([v / 1e6 for v in base]) == "rounded"
    assert why(base, 50) == "new"
    assert why([5 * (1 + .3 * math.sin(i / 11) + .05 * math.cos(i * 1.7)) for i in days]) is None


@pytest.mark.parametrize("name,out", [("Wrapped Bitcoin", True), ("Lido Staked ETH", True), ("Tether Gold", True), ("Bitcoin", False), ("Ondo", False),
                                      ("Bitcoin Cash", False), ("Ethereum Classic", False), ("Apple (Ondo) Tokenized", True)])
def test_names_that_are_not_coins(name, out):
    assert bool(crypto.NOT_A_COIN.search(name)) == out


@pytest.mark.parametrize("q,want", [
    ("coins under $1", [("price", "<", 1)]), ("coins under $0.01", [("price", "<", .01)]), ("tokens above 1000 dollars", [("price", ">", 1000)]),
    ("price below .05", [("price", "<", .05)]), ("market cap above 10 billion", [("mcap_cr", ">", 1000)]),
    ("market cap over $500 million", [("mcap_cr", ">", 50)]), ("market cap over 5b", [("mcap_cr", ">", 500)]),
    ("market cap above $1,000,000,000", [("mcap_cr", ">", 100)]), ("24 hour volume above $100m", [("volume_cr", ">", 10)]),
    ("volume over 50 million", [("volume_cr", ">", 5)]), ("down 80% from all time high", [("from_peak", "<", -80)]),
    ("coins more than 90% below their ATH", [("from_peak", "<", -90)]), ("within 20% of all-time high", [("from_peak", ">", -20)]),
    ("near all time high and price under $5", [("price", "<", 5), ("from_peak", ">", -10)]),
    ("large cap coins with rsi below 40", [("rsi_m", "<", 40), ("mcap_cr", ">", 1000)]),
    ("coins up 50% in 3 months", [("ret_3m", ">", 50)]), ("weekly rsi under 35 and price under $2 and market cap above 1 billion",
                                                        [("rsi_w", "<", 35), ("price", "<", 2), ("mcap_cr", ">", 100)])])
def test_questions_about_coins(q, want):
    spec = S.parse(q, "monthly", "crypto")
    assert spec["ignored"] == [] and len(spec["groups"]) == 1
    assert sorted((f["metric"], f["op"], round(f["value"], 6)) for f in spec["groups"][0]) == sorted(want)


def test_what_coins_do_not_have_is_reported():
    spec = S.parse("P/E below 20 and rsi below 40", "monthly", "crypto")
    assert spec["ignored"] and [f["metric"] for f in spec["groups"][0]] == ["rsi_m"]
    assert S.parse("top 10 coins by volume", "monthly", "crypto")["sort"] == ["volume_cr", True]


def test_months_have_thirty_days_for_coins():
    f, = S.parse("daily rsi above 40 for 3 months", "monthly", "crypto")["groups"][0]
    assert f["bars"] == 90
    assert S.parse("daily rsi above 40 for 3 months")["groups"][0][0]["bars"] == 63


def test_prices_keep_the_figures_that_matter():
    m = config.MARKETS["crypto"]
    assert [config.money(v, m) for v in (48245.2, 1.5, .0492236, 3.17714e-06)] == ["$48,245.20", "$1.50", "$0.04922", "$0.000003177"]
    assert config.big_money(971154639579, m) == "$971 billion"


def test_news_about_a_coin():
    assert news.about("Solana jumps 10%", "Solana", "SOL-USD") and news.about("SOL falls", "Solana", "SOL-USD")
    assert not news.about("People flow into parks", "Flow", "FLOW-USD")
