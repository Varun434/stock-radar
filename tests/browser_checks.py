"""Checks of the dummy trades as they run in the browser. Started by test_browser.py in a process of its own,
because radar.browser puts stand-ins in place of the database."""
import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from radar import browser as B, trades  # noqa: E402

TODAY = trades.yahoo.iso_to_day(trades.today().isoformat())
INDEX = "^CRSLDX"
STOCK = json.dumps({"symbol": "AAA.NS", "code": "AAA", "name": "A & Co", "sector": "Healthcare", "list_score": 60, "link": None})


def ago(n):
    return (trades.today() - timedelta(days=n)).isoformat()


def near(a, b):
    return abs(a - b) < 1e-6


def save(symbol, closes, splits=()):
    first = TODAY - len(closes) + 1
    B.add_prices(symbol, json.dumps({"days": [first] + [1] * (len(closes) - 1), "closes": closes, "splits": list(splits)}))


class Browser:
    """Keeps the trades between requests, as the page does."""
    saved = "[]"

    def __call__(self, action, stock=STOCK, market="stocks", amount=10000, **body):
        out = json.loads(B.trade(action, json.dumps(body), self.saved, amount, market, stock))
        if "trades" in out:
            self.saved = json.dumps(out["trades"])
        return out

    def view(self, kind="all", market="stocks"):
        return self("view", kind=kind, market=market)


def fresh():
    save("AAA.NS", [100.0 + i % 7 for i in range(293)] + [100, 110, 120, 130, 140, 150, 160])
    save(INDEX, [1000.0] * 293 + [1000, 1010, 1020, 1030, 1040, 1050, 1060])
    return Browser()


b = fresh()  # one click
t = b("buy", symbol="AAA.NS")["trade"]
assert (t["shares"], t["buy_price"], t["buy_date"], t["score"]) == (62, 160, ago(0), 60)
save("AAA.NS", [100.0] * 299 + [176])
r = b.view()["rows"][0]
assert near(r["profit"], 62 * 16) and near(r["profit_pct"], 10) and not r["past"]
assert Browser().view()["rows"] == [], "Another visitor starts with nothing."
assert b("buy", symbol="AAA.NS", amount=100)["trade"]["shares"] == 1

b = fresh()  # a backtest
t = b("buy", symbol="AAA.NS", date=ago(6), shares=10)["trade"]
b("sell", id=t["id"], date=ago(1))
d = b.view()
r = d["rows"][0]
assert (r["profit"], r["held"], r["past"], r["score"]) == (500, 5, True, None)
assert near(r["index_pct"], 5) and near(d["totals"]["ahead"], 450) and d["totals"]["win_rate"] == 100
assert d["timeline"]["mine"] == [0, 100, 200, 300, 400, 500, 500]
assert b.view("live")["rows"] == [] and len(b.view("past")["rows"]) == 1

b = fresh()  # selling a part, then undoing it
t = b("buy", symbol="AAA.NS", date=ago(6), shares=10)["trade"]
b("sell", id=t["id"], shares=4, price=150)
rows = {bool(r["sell_date"]): r for r in b.view()["rows"]}
assert rows[True]["profit"] == 200 and rows[False]["shares"] == 6
kept = b.saved
assert "problem_with_input" in b("sell", id=rows[False]["id"], shares=7) and b.saved == kept
b("reopen", id=t["id"])
assert b.view()["totals"]["sold"] == 0

b = fresh()  # a split after buying is not a loss
b("buy", symbol="AAA.NS", shares=5)
old = json.loads(b.saved)
old[0].update(basis=old[0]["basis"] - 10, buy_date=ago(10))
b.saved = json.dumps(old)
save("AAA.NS", [80.0] * 299 + [88], [[TODAY - 5, 2.0]])
r = b.view()["rows"][0]
assert (r["shares"], r["buy_price"]) == (10, 80) and near(r["profit"], 80)

b = fresh()  # mistakes change nothing
for wrong in ({"date": ago(-1)}, {"date": "x"}, {"shares": 0}, {"shares": 1.5}, {"price": 1}, {"date": "1990-01-01"}):
    assert "problem_with_input" in b("buy", symbol="AAA.NS", **wrong), wrong
assert b.saved == "[]"
assert "problem_with_input" in b("price", symbol="AAA.NS", date="1990-01-01") and b("price", symbol="AAA.NS", date=ago(6))["price"] == 100

t = b("buy", symbol="AAA.NS")["trade"]  # remove, restore and edit
b("remove", id=t["id"])
assert b.view()["rows"] == []
b("restore", id=t["id"])
b("edit", id=t["id"], date=ago(6), shares=3, price=101, note="RSI low")
r = b.view()["rows"][0]
assert (r["shares"], r["buy_price"], r["note"], r["past"], r["score"]) == (3, 101, "RSI low", True, None) and near(r["index_pct"], 6)

save("BTC-USD", [100.0] * 299 + [110.0])  # coins keep apart from stocks, and can be bought in parts
t = b("buy", symbol="BTC-USD", market="crypto", amount=50, stock=json.dumps(
    {"symbol": "BTC-USD", "code": "BTC", "name": "Bitcoin", "sector": "Large", "list_score": 80, "link": "https://coinmarketcap.com/x"}))["trade"]
assert abs(t["shares"] * 110 - 50) < .01
d = b.view(market="crypto")
assert d["count"] == 1 and d["rows"][0]["link"] and b.view()["count"] == 1
gone = json.loads(b.saved)
gone[0]["symbol"] = "GONE.NS"  # a stock that left the market
b.saved = json.dumps(gone)
assert b.view()["rows"][0]["profit"] == 0
print("all good")
