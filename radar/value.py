"""Fair price and the score out of 100. Every number can be traced to a rule here."""
from . import config
from . import facts as F

DISCOUNT = 0.12      # yearly return a buyer of Indian shares would want
LONG_RUN = 0.06      # growth assumed forever after ten years
MARGIN = 15          # percent away from fair price before we call it cheap or expensive


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def scale(x, points):
    """Straight lines between (value, score) points, flat outside them."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def expected_growth(f):
    """Past profit growth, tempered by sales growth and capped, as a fraction."""
    seen = [f[k] for k in ("profit_cagr", "revenue_cagr") if f.get(k) is not None]
    return clamp(sum(seen) / len(seen) / 100, 0.0, 0.20) if seen else 0.06


def discounted_profit(eps, roe, growth):
    """Value today of the profit the company can hand to owners over time."""
    roe = clamp(roe / 100, 0.08, 0.40)
    total, e = 0.0, eps
    for year in range(1, 11):
        g = growth + (LONG_RUN - growth) * (year - 1) / 9
        e *= 1 + g
        total += e * clamp(1 - g / roe, 0.1, 1.0) / (1 + DISCOUNT) ** year
    final = e * (1 + LONG_RUN) * clamp(1 - LONG_RUN / roe, 0.1, 1.0) / (DISCOUNT - LONG_RUN)
    return total + final / (1 + DISCOUNT) ** 10


def fair_price(f, medians):
    eps, price = f.get("eps"), f["price"]
    if not eps:
        return {"price": None, "why_not": "No usable profit figures were found for this company."}
    if eps <= 0:
        return {"price": None, "why_not": "The company is not making a profit, so there is no "
                                          "earnings-based fair price to work out."}
    if f["price"] / eps > 150:
        return {"price": None, "why_not": "Its profit is tiny next to its share price (over 150 times), so the price "
                                          "rests on hopes for the future. A profit-based fair price would mean little."}
    if f.get("restructured"):
        return {"price": None, "why_not": "The share price was reset around %s, which usually means part of the "
                "business was split off. The yearly accounts still include that part, so a fair price would be "
                "misleading for now." % f["restructured"]}
    methods = []
    if f.get("pe_usual"):
        methods.append({"name": "Its own usual price", "weight": 35, "price": eps * f["pe_usual"],
                        "how": "Investors usually paid about %.0f times yearly profit for this stock."
                               % f["pe_usual"]})
    sector_pe = medians.get(f["sector"]) or medians.get("_market")
    if sector_pe:
        methods.append({"name": "Similar companies", "weight": 25, "price": eps * sector_pe,
                        "how": "The typical %s company trades at about %.0f times yearly profit."
                               % (f["sector"], sector_pe)})
    if f.get("roe") and f["roe"] > 0:
        g = expected_growth(f)
        methods.append({"name": "Future profits", "weight": 40, "price": discounted_profit(eps, f["roe"], g),
                        "how": "Assumes profit growth starts at %.0f%% a year, settles at 6%%, and that "
                               "you want a 12%% yearly return." % (g * 100)})
    if not methods:
        return {"price": None, "why_not": "There is not enough history to work out a fair price."}
    weight = sum(m["weight"] for m in methods)
    fair = sum(m["price"] * m["weight"] for m in methods) / weight
    low, high = min(m["price"] for m in methods), max(m["price"] for m in methods)
    upside = (fair / price - 1) * 100
    gap = (price / fair - 1) * 100
    verdict = "Undervalued" if gap < -MARGIN else "Overvalued" if gap > MARGIN else "Fairly priced"
    # A wide spread or a thin set of methods means the single number deserves less trust.
    odd = f.get("pe") is not None and f["pe"] < 4 or upside > 120
    trust = "low" if len(methods) < 2 or high / low > 2.5 or odd else "medium" if high / low > 1.6 else "good"
    return {"price": fair, "low": low, "high": high, "upside": upside, "gap": gap,
            "verdict": verdict, "trust": trust, "methods": methods, "odd": odd}


def _part(name, weight, checks):
    checks = [c for c in checks if c is not None]
    if not checks:
        return {"name": name, "weight": weight, "score": None, "checks": []}
    return {"name": name, "weight": weight, "checks": checks,
            "score": sum(c["score"] * c["w"] for c in checks) / sum(c["w"] for c in checks)}


def _check(label, value, score, text, w=1):
    return {"label": label, "value": value, "score": round(score), "text": text, "w": w}


def _pct(x):
    return "%+.0f%%" % x


def fundamentals_part(f):
    checks = []
    if f.get("roe") is not None:
        s = scale(f["roe"], [(0, 0), (8, 30), (15, 65), (25, 100)])
        checks.append(_check("Return on owners' money (ROE)", "%.0f%%" % f["roe"], s,
                             "For every ₹100 of owners' money, it earns about ₹%.0f a year." % f["roe"], 2))
    years = f.get("profit_years") or []
    if f.get("profit_cagr") is not None:
        s = scale(f["profit_cagr"], [(-15, 0), (0, 30), (10, 60), (20, 90), (30, 100)])
        checks.append(_check("Profit growth", _pct(f["profit_cagr"]) + " a year", s,
                             "Average yearly change in profit over %d years." % f["cagr_years"], 2))
    elif len(years) > 1:
        now_ok = years[-1][1] > 0
        checks.append(_check("Profit growth", "Turned profitable" if now_ok else "Loss-making",
                             50 if now_ok else 0,
                             "It made a loss in at least one of the years we compare.", 2))
    if f.get("revenue_cagr") is not None:
        s = scale(f["revenue_cagr"], [(-10, 0), (0, 25), (10, 65), (20, 100)])
        checks.append(_check("Sales growth", _pct(f["revenue_cagr"]) + " a year", s,
                             "Average yearly change in sales."))
    if len(years) >= 3:
        rises = sum(b[1] > a[1] for a, b in zip(years, years[1:]))
        checks.append(_check("Years profit went up", "%d of %d" % (rises, len(years) - 1),
                             100 * rises / (len(years) - 1), "How often yearly profit went up."))
    if f.get("margin") is not None:
        s = scale(f["margin"], [(0, 0), (5, 40), (12, 70), (25, 100)])
        checks.append(_check("Profit margin", "%.0f%%" % f["margin"], s,
                             "What it keeps from every ₹100 of sales."))
    if f.get("debt_equity") is not None:
        s = scale(f["debt_equity"], [(0, 100), (0.5, 80), (1, 55), (2, 20), (3, 0)])
        checks.append(_check("Debt", "%.1f× owners' money" % f["debt_equity"], s,
                             "Lower is safer. Above 1 means it has borrowed more than owners put in.", 1.5))
    if f.get("cash_conversion") is not None:
        s = scale(f["cash_conversion"], [(0, 0), (0.5, 40), (0.9, 80), (1.1, 100)])
        checks.append(_check("Profit backed by cash", "%.0f%%" % (100 * f["cash_conversion"]), s,
                             "Cash collected compared with profit reported. Near 100% or above is healthy."))
    if f.get("eps") is not None and f["eps"] <= 0:
        checks.append(_check("Making money now", "No", 0, "It lost money over the last 12 months.", 3))
    return _part("Business quality", 45, checks)


def valuation_part(f, fair, medians):
    checks = []
    if fair.get("price"):
        s = scale(fair["gap"], [(-50, 100), (-15, 78), (0, 60), (15, 45), (60, 15), (120, 0)])
        if fair["trust"] == "low":
            s = (s + 50) / 2  # a shaky estimate should not move the score much
        checks.append(_check("Price against fair price", _pct(fair["gap"]), s,
                             "How far today's price is from our fair price. Below zero is cheaper.", 3))
    sector_pe = medians.get(f["sector"]) or medians.get("_market")
    if f.get("pe") and sector_pe:
        r = f["pe"] / sector_pe
        s = scale(r, [(0.4, 100), (1, 60), (2, 20), (3, 0)])
        checks.append(_check("P/E against similar companies", "%.0f vs %.0f" % (f["pe"], sector_pe), s,
                             "Price for each ₹1 of yearly profit, next to the sector's typical figure."))
    if f.get("eps") is not None and f["eps"] <= 0:
        checks.append(_check("Price against profit", "No profit", 10,
                             "With no profit, the price rests on hopes for the future."))
    return _part("Price paid", 30, checks)


def trend_part(f):
    checks = []
    if f.get("vs_dma200") is not None:
        s = scale(f["vs_dma200"], [(-30, 5), (-10, 30), (0, 55), (15, 90), (40, 75), (80, 45)])
        checks.append(_check("Against its 200-day average", _pct(f["vs_dma200"]), s,
                             "Above the average means the longer trend is up.", 2))
    if f.get("ret_6m") is not None:
        s = scale(f["ret_6m"], [(-40, 0), (0, 50), (25, 90), (50, 100)])
        checks.append(_check("Last 6 months", _pct(f["ret_6m"]), s, "Change in share price."))
    if f.get("rsi_m") is not None:
        s = scale(f["rsi_m"], [(20, 30), (35, 40), (50, 65), (60, 80), (70, 70), (80, 45), (90, 25)])
        checks.append(_check("Monthly RSI", "%.0f" % f["rsi_m"], s,
                             "Below 40 means months of heavy selling, above 70 months of heavy buying."))
    return _part("Price trend", 10, checks)


def news_part(news):
    if not news or not news.get("count"):
        return {"name": "News", "weight": 15, "score": None, "checks": []}
    good, bad = news["good"], news["bad"]
    return _part("News", 15, [_check(
        "Recent headlines", "%d good, %d bad of %d" % (good, bad, news["count"]), news["score"],
        "Headlines from the last 30 days, sorted into good, bad and neutral.")])


def label(score):
    for limit, name in ((75, "Strong"), (60, "Good"), (45, "Average"), (30, "Weak")):
        if score >= limit:
            return name
    return "Poor"


def score(f, fair, medians, news=None):
    parts = [fundamentals_part(f), valuation_part(f, fair, medians), trend_part(f), news_part(news)]
    used = [p for p in parts if p["score"] is not None]
    weight = sum(p["weight"] for p in used)
    # Without company accounts there is nothing sound to score.
    if parts[0]["score"] is None:
        return {"score": None, "label": None, "parts": parts, "missing": ["Business quality"]}
    total = sum(p["score"] * p["weight"] for p in used) / weight
    return {"score": round(total), "label": label(total), "parts": parts,
            "missing": [p["name"] for p in parts if p["score"] is None]}


def complete(all_facts):
    """Adds fair price and score (before news) to every stock."""
    medians = F.sector_medians(all_facts)
    for f in all_facts:
        fair = fair_price(f, medians)
        f["fair"], f["fair_verdict"], f["upside"] = fair.get("price"), fair.get("verdict"), fair.get("upside")
        f["score"] = score(f, fair, medians)["score"]
    return medians


def summary(f, fair, result, news):
    """A few plain sentences built from the strongest and weakest checks."""
    out = []
    if result["score"] is None:
        return ["We could not find this company's accounts, so there is no score."]
    checks = [c for p in result["parts"][:1] for c in p["checks"]]
    good = sorted((c for c in checks if c["score"] >= 70), key=lambda c: -c["score"])[:2]
    weak = sorted((c for c in checks if c["score"] <= 35), key=lambda c: c["score"])[:2]
    if good:
        out.append("What looks good: " + " and ".join("%s (%s)" % (c["label"].lower().replace(" (roe)", ""), c["value"]) for c in good) + ".")
    if weak:
        out.append("What to watch: " + " and ".join("%s (%s)" % (c["label"].lower().replace(" (roe)", ""), c["value"]) for c in weak) + ".")
    if fair.get("price"):
        gap = abs(fair["gap"])
        side = "about the same as" if gap < 3 else "%.0f%% %s" % (gap, "below" if fair["gap"] < 0 else "above")
        out.append("Today's price is %s our fair price of ₹%s." % (side, "{:,.0f}".format(fair["price"])))
        if fair["trust"] == "low":
            out.append("Treat that fair price as a rough guess, because "
                       + ("recent profits look unusual." if fair["odd"] else "our methods disagree a lot on this stock."))
    else:
        out.append(fair["why_not"])
    r = f["frames"][config.MAIN_FRAME]["record"] if f.get("frames") else None
    if r and r["stage"] != "normal":
        out.append("Monthly RSI is at or near the lowest it has ever been, which means unusually heavy selling.")
    return out
