"""Runs every phrase in phrases.py alone, in pairs and in threes, then some whole questions."""
import time

import pytest

from radar import screener as S
from phrases import key, kept, m, questions


def groups(q):
    spec = S.parse(q)
    return [{key(f) for f in g} for g in spec["groups"]], spec["ignored"]


def test_every_phrase_alone_and_together():
    asked = list(dict(questions()).items())
    assert len(asked) > 2500
    wrong = [q for q, want in asked if groups(q) != ([set(want)], [])]
    assert not wrong, "%d of %d misread, such as %s" % (len(wrong), len(asked), wrong[:5])


LOW, HIGH = m("price", "<", 100), m("price", ">", 1000)


@pytest.mark.parametrize("q,want", [
    ("Stocks with prices under 100 and RSI above 40 for 3 months", [{LOW, kept(">", 40, 3, "any")}]),
    ("stocks under 100rs rsi 40 plus", [{LOW, m("rsi", ">", 40)}]),
    ("price of 100 or less with rsi 40 or more", [{LOW, m("rsi", ">", 40)}]),
    ("price less than or equal to 100", [{LOW}]),
    ("rsi above 40 and price under 100 for 3 months", [{LOW, kept(">", 40, 3, "any")}]),
    ("stocks with prise undr 100", [{LOW}]),
    ("RSI below 30 or above 70", [{m("rsi", "<", 30)}, {m("rsi", ">", 70)}]),
    ("price under 100 and rsi below 30 or above 70", [{LOW, m("rsi", "<", 30)}, {LOW, m("rsi", ">", 70)}]),
    ("stocks under 100 or above 1000", [{LOW}, {HIGH}]),
    ("stocks under 100 or RSI below 30", [{LOW}, {m("rsi", "<", 30)}]),
    ("stocks under 100 excluding banks", [{LOW, ("sector", ("_bank",), True)}]),
    ("stocks not in loss under 100", [{LOW, ("profitable", True)}]),
    ("IT stocks under 100 and not banks", [{LOW, ("sector", ("_bank",), True), ("sector", ("Information Technology",), False)}]),
    ("stocks whose rsi has not gone below 40 in the last 3 months", [{kept(">", 40, 3, "now")}])])
def test_whole_questions(q, want):
    assert groups(q) == (want, [])


def test_not_overvalued_is_never_read_as_overvalued():
    f, = S.parse("not overvalued stocks")["groups"][0]
    assert [S.test({"fair_verdict": v}, f) for v in ("Overvalued", "Undervalued", "Fairly priced")] == [False, True, True]


def test_what_it_cannot_check_is_always_reported():
    for q in ("stocks with promoter holding above 50%", "hourly rsi above 40", "stocks whose rsi is falling", "multibagger stocks under 100",
              "rsi above 40 since january", "eps above 10", "stocks with volume above 1 lakh"):
        assert groups(q)[1], q


def test_long_questions_stay_fast():
    started = time.time()
    for q in ("price under 100 and rsi above 40 or " * 13, "in in the " * 50, "1 or 1 to " * 50, "not " * 125):
        S.parse(q[:500])
    assert time.time() - started < 5
