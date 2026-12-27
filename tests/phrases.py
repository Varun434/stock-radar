"""Ways people type conditions, each with the filters it must turn into.

Used on its own, in pairs and in threes by test_phrases.py.
"""


def m(metric, op, value):
    """RSI with no timeframe is monthly here, as in the app until another one is picked."""
    return ("metric", "rsi_m" if metric == "rsi" else metric, op, float(value))


def kept(op, value, bars, when, frame="monthly"):
    return ("rsi_kept", op, float(value), bars, when, frame)


PRICE = {
    (m("price", "<", 100),): [
        "price under 100", "prices under 100", "price below 100", "price less than 100", "price is less than 100",
        "price lower than ₹100", "share price below Rs 100", "share price under rs. 100", "stock price under 100 rupees",
        "price < 100", "price<100", "price <= 100", "price upto 100", "price up to 100", "price within 100",
        "price not more than 100", "price no more than 100", "price less then 100", "cmp below 100", "ltp under 100",
        "current price below 100", "market price under 100", "price at most 100", "price should be under 100",
        "a price of under 100", "price under 100/-", "price under hundred", "price maximum 100", "price max 100",
        "price that is below 100", "price not above 100"],
    (m("price", ">", 500),): [
        "price above 500", "prices above 500", "price over 500", "price more than 500", "price greater than 500 rs",
        "price > 500", "price >= 500", "share price higher than ₹500", "price at least 500", "price not less than 500",
        "price above five hundred", "price minimum 500", "price exceeding 500", "price 500+"],
    (m("price", "<", 1500),): ["price under 1,500", "price below 1500 rs", "price under rs 1,500"],
    (m("price", ">", 50), m("price", "<", 200)): [
        "price between 50 and 200", "prices between 50 and 200", "price between ₹50 and ₹200", "price from 50 to 200",
        "price 50-200", "price 50 to 200", "price between 50 to 200", "price in the range of 50 to 200",
        "price range 50-200", "price range of 50 to 200", "price under 200 and above 50", "price above 50 but less than 200", "price above 50 and below 200", "price over 50 but under 200"],
}
RSI = {
    (m("rsi", "<", 30),): ["RSI below 30", "rsi under 30", "RSI less than 30", "RSI is below 30", "RSI < 30", "RSI<30",
                           "rsi value below 30", "RSI lower than 30", "current RSI below 30", "RSI below 30 now",
                           "RSI right now under 30", "RSI below 30%", "oversold RSI", "monthly RSI below 30", "RSI monthly below 30", "RSI below 30 on the monthly chart"],
    (m("rsi", ">", 60),): ["RSI above 60", "RSI over 60", "RSI greater than 60", "RSI > 60", "RSI more than 60", "RSI 60+",
                           "RSI crossed 60", "RSI at least 60"],
    (m("rsi", ">", 40), m("rsi", "<", 60)): ["RSI between 40 and 60", "RSI from 40 to 60", "RSI 40-60", "RSI in the range 40 to 60",
                                              "RSI above 40 and below 60", "RSI under 60 but over 40"],
    (kept(">", 40, 3, "any"), kept("<", 70, 3, "any")): ["RSI between 40 and 70 for 3 months", "RSI above 40 and below 70 for 3 months",
                                                           "RSI stayed between 40 and 70 for 3 months"],
    (kept(">", 40, 3, "now"), kept("<", 70, 3, "now")): ["RSI between 40 and 70 for the last 3 months"],
    (kept(">", 40, 3, "any"),): [
        "RSI above 40 for 3 months", "RSI over 40 for three months", "RSI staying above 40 for 3 months",
        "RSI maintained above 40 for 3 months", "RSI that stayed above 40 for 3 months", "RSI not below 40 for 3 months",
        "RSI never below 40 for 3 months", "RSI above 40 for any 3 months", "RSI consistently above 40 for 3 months",
        "RSI above 40 mark for 3 months", "RSI greater than 40 for 3 month", "RSI 40+ for 3 months",
        "RSI above 40 for 3 months in a row", "RSI above 40 for 3 consecutive months", "RSI above 40 for 3 months at any time",
        "RSI above 40 continuously for 3 months", "RSI above 40 for at least 3 months", "RSI above 40 for more than 3 months",
        "monthly RSI above 40 for 3 months", "RSI on monthly timeframe above 40 for 3 months", "RSI (monthly) above 40 for 3 months"],
    (kept(">", 40, 3, "now"),): [
        "RSI above 40 for the last 3 months", "RSI above 40 in the past 3 months", "RSI above 40 over the last three months",
        "RSI above 40 since last 3 months", "RSI above 40 since 3 months", "RSI maintained above the 40% mark",
        "RSI that has stayed above 40 for the past 3 months", "RSI above 40 during the last 3 months",
        "RSI above 40 last 3 months", "RSI always above 40 in last 3 months"],
    (kept(">", 50, 6, "any"),): ["RSI above 50 for 6 months", "RSI held above 50 for six months"],
    (kept("<", 40, 1, "now"),): ["RSI below 40 for the last month", "RSI under 40 for the last 1 month", "RSI below 40 in the past month"],
    (kept(">", 45, 1, "now"),): ["RSI above 45 for the last 2 weeks", "RSI above 45 for the past 10 days"],
    (("near_record", "monthly"),): ["RSI near its all time low", "RSI at all-time low", "RSI close to all time low", "RSI near record low",
                          "RSI about to hit its all time low", "RSI near lifetime low", "all time low RSI", "RSI at its lowest ever"],
    (m("rsi_w", "<", 30),): ["weekly RSI below 30", "RSI below 30 on the weekly chart", "RSI (weekly) under 30", "RSI on weekly timeframe below 30",
                             "1 week RSI below 30", "RSI weekly < 30", "RSI below 30 on weekly", "weekly oversold RSI", "in weekly timeframe RSI below 30"],
    (m("rsi_d", ">", 60),): ["daily RSI above 60", "RSI above 60 on the daily chart", "RSI(14) daily above 60", "1D RSI above 60",
                             "RSI on daily candles above 60", "RSI daily 60+", "RSI (14, daily) over 60", "on the daily chart RSI above 60"],
    (m("rsi_d", ">", 40), m("rsi_d", "<", 60)): ["daily RSI between 40 and 60", "RSI from 40 to 60 on the daily chart"],
    (m("rsi_d", ">", 60), m("rsi_w", ">", 60)): ["daily and weekly RSI above 60", "RSI above 60 on daily and weekly timeframe", "weekly & daily RSI over 60"],
    (m("rsi_d", ">", 60), m("rsi_w", ">", 60), m("rsi_m", ">", 60)): [
        "RSI above 60 on daily, weekly and monthly", "RSI above 60 on all timeframes", "daily, weekly and monthly RSI above 60",
        "RSI above 60 in all three time frames", "daily/weekly/monthly RSI above 60"],
    (m("rsi_d", "<", 30), m("rsi_w", ">", 50)): ["daily RSI below 30 and weekly RSI above 50", "RSI below 30 on daily and above 50 on weekly",
                                                 "daily RSI below 30, weekly above 50", "weekly RSI above 50 but daily RSI below 30"],
    (kept(">", 40, 13, "any", "weekly"),): ["weekly RSI above 40 for 3 months", "RSI above 40 for 13 weeks on the weekly chart",
                                            "weekly RSI stayed above 40 for 3 months", "RSI on weekly timeframe above 40 for 3 months"],
    (kept(">", 40, 63, "now", "daily"),): ["daily RSI above 40 for the last 3 months", "RSI above 40 for the last 3 months on the daily chart"],
    (kept(">", 40, 10, "any", "daily"),): ["daily RSI above 40 for 10 days", "daily RSI above 40 for 2 weeks", "RSI above 40 for 10 daily candles"],
    (kept(">", 40, 10, "now", "daily"), kept("<", 60, 10, "now", "daily")): ["daily RSI between 40 and 60 for the last 10 days"],
    (("near_record", "weekly"),): ["weekly RSI near its all time low", "RSI near its all time low on the weekly chart", "all time low weekly RSI"],
    (("near_record", "daily"),): ["daily RSI at all-time low", "RSI at its lowest ever on the daily timeframe"],
}
MONEY = {
    (m("pe", "<", 20),): ["PE below 20", "P/E under 20", "PE ratio less than 20", "P/E ratio below 20", "pe < 20", "PE<20",
                          "price to earnings below 20", "PE ratios under 20", "p/e less than 20", "PE less than 20x", "P.E. below 20",
                          "price earnings ratio below 20"],
    (m("pe", ">", 10), m("pe", "<", 25)): ["PE between 10 and 25", "P/E 10-25", "PE from 10 to 25"],
    (m("pb", "<", 3),): ["PB below 3", "P/B under 3", "price to book below 3", "PB ratio less than 3", "price to book ratio under 3"],
    (m("roe", ">", 15),): ["ROE above 15", "ROE above 15%", "ROE more than 15 percent", "return on equity over 15%", "ROE > 15",
                           "roe greater than 15%", "more than 15% ROE", "ROE of at least 15%", "ROE 15+", "ROE higher than 15", "ROE 15%+"],
    (m("debt_equity", "<", 0.5),): ["debt to equity below 0.5", "debt/equity under 0.5", "low debt", "D/E below 0.5",
                                    "debt to equity ratio less than 0.5", "debt equity ratio below 0.5", "less debt"],
    (m("debt_equity", "<", 0.05),): ["no debt", "zero debt"],
    (m("mcap_cr", ">", 10000),): ["market cap above 10000 crore", "market cap over 10,000 cr", "market cap more than 10000 crores",
                                  "mcap above 10000", "market capitalization above 10,000 crore", "market cap > 10000 cr",
                                  "market cap above rs 10,000 crore", "market cap above ₹10000 cr", "more than 10000 crore market cap", "market cap 10000 cr+", "market cap at least 10k crore", "marketcap above 10000 cr"],
    (m("mcap_cr", "<", 5000),): ["market cap below 5000 crore", "market cap under 5,000 cr", "market cap less than 5000 crores"],
    (m("mcap_cr", ">", 100000),): ["market cap above 1 lakh crore", "market cap over 1 lakh cr"],
    (m("margin", ">", 15),): ["profit margin above 15%", "net margin over 15%", "margins above 15", "net profit margin more than 15%"],
    (m("dividend_yield", ">", 3),): ["dividend yield above 3%", "dividend above 3%", "dividend yield over 3", "high dividend",
                                     "dividend yield more than 3 percent", "more than 3% dividend yield", "high dividend yield"],
    (m("score", ">", 70),): ["score above 70", "rating above 70", "score over 70", "score more than 70", "AI score above 70",
                             "score of 70+", "a score above 70 out of 100", "score above 70/100"],
    (m("profit_growth", ">", 20),): ["profit growth above 20%", "profit growth over 20", "net profit growth more than 20%",
                                     "earnings growth above 20%", "profit growing more than 20%", "profit up more than 20%",
                                     "profit that grew over 20%", "profit growth of more than 20%"],
    (m("revenue_growth", ">", 10),): ["sales growth above 10%", "revenue growth over 10%", "sales growing more than 10%", "revenue up by over 10%"],
    (m("upside", ">", 20),): ["upside above 20%", "upside to fair price over 20%"],
}
# These follow "that are", "which are" or a comma, not "with".
STATE = {
    (("quarter", "profit", 1),): ["in profit in 1st quarter", "in profit in the first quarter of this year", "profitable in Q1",
                                  "in profit in Q1", "in profit in 1st quarter or this year", "making profit in first quarter",
                                  "in profit in quarter 1", "in profit in quarter one", "in profit in Q1 this year"],
    (("quarter", "loss", 2),): ["in loss in Q2", "loss making in 2nd quarter", "in loss in the second quarter"],
    (("quarter", "profit", None),): ["in profit in the last quarter", "in profit in the latest quarter", "profitable last quarter"],
    (("steady", "up", "profit", "years", None),): [
        "increasing their profit each year", "increasing profit every year", "growing their profits every year",
        "increasing profits year on year", "growing profit yearly"],
    (("steady", "up", "profit", "years", 3),): ["increasing profit for the last 3 years", "growing profits for last three years"],
    (("steady", "up", "revenue", "years", None),): ["increasing sales every year", "growing revenue each year"],
    (("steady", "up", "profit", "quarters", None),): ["increasing profit every quarter", "growing profit each quarter"],
    (("profitable", True),): ["profitable", "in profit", "making profit", "profit making", "making a profit"],
    (("profitable", False),): ["loss making", "in loss", "making losses"],
    (("verdict", "Undervalued"),): ["undervalued", "under valued", "below fair value", "cheap"],
    (("verdict", "Overvalued"),): ["overvalued", "expensive"],
    (m("debt_equity", "<", 0.05),): ["debt free", "debt-free"],
    (m("price", "<", 100),): ["under 100", "below ₹100", "under 100 rs", "less than 100 rupees", "trading under 100",
                              "priced below 100", "trading at less than 100", "available under 100", "cheaper than 100"],
    (m("price", ">", 50), m("price", "<", 200)): ["between 50 and 200", "priced between 50 and 200 rupees", "trading between ₹50 and ₹200"],
    (m("vs_dma200", ">", 0),): ["above 200 day average", "above 200 DMA", "trading above their 200 day moving average",
                                "above the 200-day average", "above 200 day SMA"],
    (m("vs_dma50", "<", 0),): ["below 50 DMA", "trading below 50 day average"],
    (m("from_high", ">", -5),): ["near 52 week high", "near their 52-week high", "close to 52 week high", "at 52 week high"],
    (m("from_low", "<", 5),): ["near 52 week low", "close to its 52-week low", "near 52 weeks low"],
    (m("from_high", ">", -10),): ["within 10% of 52 week high", "within 10% of their 52 week high", "less than 10% below 52 week high"],
    (m("from_low", "<", 10),): ["within 10% of 52 week low"],
    (m("ret_1m", ">", 10),): ["up 10% in the last month", "up more than 10% this month", "up over 10% in 1 month"],
    (m("ret_1y", "<", -20),): ["down 20% in the last year", "down more than 20% this year"],
    (m("ret_6m", ">", 25),): ["up 25% in 6 months", "up more than 25% in the last 6 months"],
    (m("rsi", "<", 30),): ["oversold"],
    (m("rsi", ">", 70),): ["overbought"],
}
KIND = {
    (("sector", ("Information Technology",), False),): ["IT stocks", "software companies", "tech stocks", "IT sector stocks"],
    (("sector", ("_bank",), False),): ["bank stocks", "banking stocks", "banks", "banking sector companies"],
    (("sector", ("Healthcare",), False),): ["pharma stocks", "healthcare companies", "pharma sector stocks"],
    (("sector", ("Automobile and Auto Components",), False),): ["auto stocks", "automobile companies"],
    (("sector", ("Fast Moving Consumer Goods",), False),): ["FMCG stocks", "FMCG companies"],
    (("sector", ("Metals & Mining",), False),): ["metal stocks", "steel companies"],
    (m("mcap_cr", "<", 33000),): ["small cap stocks", "smallcap stocks", "small-cap companies"],
    (m("mcap_cr", ">", 100000),): ["large cap stocks", "largecap companies"],
    (("verdict", "Undervalued"),): ["undervalued stocks", "undervalued companies"],
    (("profitable", True),): ["profitable companies", "profit making companies"],
    (m("debt_equity", "<", 0.05),): ["debt free companies", "zero debt companies"],
    (): ["stocks", "companies", "shares", "all stocks", "list of stocks", "give me the list of stocks", "show me companies",
         "find stocks", "which stocks are there", "NSE stocks", "Indian stocks", "good stocks to see", "I want stocks",
         "please give me all the stocks", "can you find me stocks", "stocks of companies"],
}


def flat(bank):
    return [(text, expected) for expected, texts in bank.items() for text in texts]


def key(f):
    """A filter as a plain tuple, to compare with the tables above."""
    kind = f["f"]
    if kind == "metric":
        return ("metric", f["metric"], f["op"], f["value"])
    if kind == "rsi_kept":
        return ("rsi_kept", f["op"], f["value"], f["bars"], f["when"], f["frame"])
    if kind == "quarter":
        return ("quarter", f["state"], f["quarter"])
    if kind == "steady":
        return ("steady", f["way"], f["item"], f["every"], f["count"])
    if kind == "sector":
        return ("sector", tuple(f["names"]), f["exclude"])
    if kind in ("profitable", "verdict"):
        return (kind, f["value"])
    return (kind, f["frame"])


def questions():
    """Yields (question, expected filters). Every phrase appears alone, in a pair and in a set of three."""
    nouns, withs, states = flat(KIND), flat(PRICE) + flat(RSI) + flat(MONEY), flat(STATE)
    plain = [n for n in nouns if not n[1]]
    for text, want in withs:
        yield text, want
        yield "stocks with " + text, want
        yield "stocks whose " + text, want
    for text, want in states:
        yield "stocks " + text, want
        yield "companies that are " + text, want
        yield "stocks which are " + text, want
    for text, want in nouns:
        if want:
            yield text, want
    pairs = ["{n} with {a} and {b}", "{n} with {a}, {b}", "{n} where {a} and {b}", "{a} and {b}", "{n} having {a} with {b}",
             "{n} with {a} & {b}", "{n} whose {a} and whose {b}", "{n} with {a} but {b}", "{a} + {b}", "{n} with {a} {b}"]
    i = 0
    for step in (1, 7, 31, 53, 89):
        for j, (a, wa) in enumerate(withs):
            b, wb = withs[(j * 5 + step * 11) % len(withs)]
            if clash(wa, wb):
                continue
            n, _ = plain[i % len(plain)]
            yield pairs[i % len(pairs)].format(n=n, a=a, b=b), wa + wb
            i += 1
    mixed = ["{n} {s} with {a}", "{n} {s} and {a}", "{n} with {a} that are {s}", "{n} with {a} and {s}", "{n} which are {s} and have {a}",
             "{n} {s}, {a}"]
    for step in (0, 3, 17, 41):
        for j, (s, ws) in enumerate(states):
            a, wa = withs[(j * 7 + step * 13) % len(withs)]
            n, wn = nouns[(j * 3 + step) % len(nouns)]
            if clash(ws, wa) or clash(wn, ws) or clash(wn, wa):
                continue
            yield mixed[i % len(mixed)].format(n=n, s=s, a=a), wn + ws + wa
            i += 1
    threes = ["{n} with {a}, {b} and {c}", "{n} with {a} and {b} and {c}", "{n} where {a}, {b}, {c}", "{a} and {b} and {c}",
              "{n} having {a} and {b} with {c}"]
    prices, rsis, moneys = flat(PRICE), flat(RSI), flat(MONEY)
    for step in range(6):
        for j in range(len(moneys)):
            p, wp = prices[(j * 3 + step * 17) % len(prices)]
            r, wr = rsis[(j * 5 + step * 13) % len(rsis)]
            x, wx = moneys[j]
            order = [[(p, wp), (r, wr), (x, wx)], [(r, wr), (x, wx), (p, wp)], [(x, wx), (p, wp), (r, wr)]][(j + step) % 3]
            n, wn = nouns[(j + step * 5) % len(nouns)]
            t = threes[i % len(threes)]
            if clash(wn, wx) or clash(wn, wp) or clash(wn, wr):
                continue
            i += 1
            yield t.format(n=n, a=order[0][0], b=order[1][0], c=order[2][0]), \
                (wn if "{n}" in t else ()) + order[0][1] + order[1][1] + order[2][1]


def clash(a, b):
    """True when two phrases are about the same thing, which nobody would type together."""
    def subject(f):
        return "rsi" if f[0] in ("rsi_kept", "near_record") or f[1] in ("rsi_d", "rsi_w", "rsi_m") else f[1] if f[0] == "metric" else \
            "profit" if f[0] in ("quarter", "profitable", "steady") else f[0]
    return bool({subject(f) for f in a} & {subject(f) for f in b})
