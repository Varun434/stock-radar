"""Turns a typed question into filters, and runs them.

The reader is told how each phrase was understood, and which words were not,
so a half-understood question never looks like a full answer.
"""
import re
from datetime import date

from . import config
from . import facts as F

# key: (label, unit, words people use)
METRICS = {
    # The question is first rewritten so that each "RSI" says which one it is: rsid, rsiw or rsim.
    "rsi_d": ("Daily RSI now", "", r"rsid(?: value| level)?"),
    "rsi_w": ("Weekly RSI now", "", r"rsiw(?: value| level)?"),
    "rsi_m": ("Monthly RSI now", "", r"rsim(?: value| level)?"),
    "pe": ("P/E", "", r"p\s*/\s*e(?: ratio)?|pe(?: ratio)?|price (?:to )?earnings?(?: ratio)?"),
    "pb": ("P/B", "", r"p\s*/\s*b(?: ratio)?|pb(?: ratio)?|price to book(?: ratio| value)?"),
    "roe": ("ROE", "%", r"roe|return on equity"),
    "debt_equity": ("Debt / equity", "", r"debt\s*(?:to|/|-)?\s*equity(?: ratio)?|d\s*/\s*e(?: ratio)?|debt(?: ratio)?"),
    "mcap_cr": ("Market cap", "cr", r"market\s*cap(?:itali[sz]ation)?|mcap"),
    "volume_cr": ("Trading in 24 hours", "cr", r"coinvolume"),  # coins only, see _coin_words
    "margin": ("Profit margin", "%", r"(?:net )?(?:profit )?margins?"),
    "profit_growth": ("Profit growth, last year", "%", r"(?:net )?(?:profit|earnings) growth"),
    "revenue_growth": ("Sales growth, last year", "%", r"(?:revenue|sales) growth"),
    "dividend_yield": ("Dividend yield", "%", r"dividends?(?: yields?)?"),
    "score": ("Score", "", r"(?:ai )?(?:score|rating)"),
    "upside": ("Upside to fair price", "%", r"upside(?: to fair (?:price|value))?"),
    "ret_1w": ("1-week return", "%", None),
    "ret_1m": ("1-month return", "%", None),
    "ret_3m": ("3-month return", "%", None),
    "ret_6m": ("6-month return", "%", None),
    "ret_1y": ("1-year return", "%", None),
    "price": ("Price", "₹", r"(?:(?:share|stock|current|market|last traded) )*price(?: range| value)?|cmp|ltp|(?:share|stock) (?:value|rate|cost)"),
}
RETURNS = {"week": "ret_1w", "month": "ret_1m", "quarter": "ret_3m", "year": "ret_1y"}

SECTORS = [
    (r"information technology|it(?= (?:sector|stocks?|compan|industry|firms?|shares?|or|and))|software|tech(?:nology)?", ["Information Technology"]),
    (r"banks?|banking", ["_bank"]),
    (r"financial(?: services)?|finance|nbfcs?|insurance", ["Financial Services"]),
    (r"pharma(?:ceuticals?)?|healthcare|hospitals?|health", ["Healthcare"]),
    (r"autos?|automobiles?|car", ["Automobile and Auto Components"]),
    (r"fmcg|consumer goods|fast moving consumer goods", ["Fast Moving Consumer Goods"]),
    (r"consumer durables?", ["Consumer Durables"]),
    (r"consumer services?|retail", ["Consumer Services"]),
    (r"metals?|mining|steel", ["Metals & Mining"]),
    (r"oil(?: (?:and|&) gas)?|gas", ["Oil Gas & Consumable Fuels"]),
    (r"power|energy|utilit(?:y|ies)", ["Power", "Oil Gas & Consumable Fuels"]),
    (r"real\s?estate|realty", ["Realty"]),
    (r"chemicals?", ["Chemicals"]),
    (r"cement|construction materials?", ["Construction Materials"]),
    (r"construction|infra(?:structure)?", ["Construction"]),
    (r"capital goods|defen[cs]e|industrials?", ["Capital Goods"]),
    (r"telecom(?:munications?)?", ["Telecommunication"]),
    (r"textiles?", ["Textiles"]),
    (r"media(?: (?:and|&) entertainment)?", ["Media Entertainment & Publication"]),
]

EVERY = "|".join(v[2] for v in METRICS.values() if v[2])
ANY_SECTOR = "|".join(p for p, _ in SECTORS)
NO = r"(?:is |are |was |were )?not|isn't|isnt|aren't|arent|non|no|without"
NOT = r"(?:%s)(?: in| a| any| making)*[- ]" % NO
LEAVE_OUT = (r"(?:exclud(?:e|es|ing)|except(?: for)?|other than|apart from|leaving out|avoid(?:ing)?|%s)"
             r"(?: in| from| of| any| the)*[- ]" % NO)
GT = (r"(?:is |are |be |stays? |of )?(?:at least|above|over|more than|greater than|higher than|higher|exceed(?:s|ing)?"
      r"|not below|never below|no less than|minimum|min|>=?|crossed)(?: than)?(?: the)?")
LT = (r"(?:is |are |be |stays? |of )?(?:at most|below|under|less than|lower than|lower|smaller than|not above|never above"
      r"|no more than|maximum|max|<=?)(?: than)?(?: the)?")
NUM = r"(?:rs\.?\s*|₹\s*|inr\s*)?(-?\d+(?:,\d+)*(?:\.\d+)?)\s*(%|percent(?:age)?|lakh crores?|lakh cr|crores?|cr|x|times)?(?:\s*(?:rs\.?|rupees?|inr|₹|/-))?(?: (?:mark|level|line))?"
KEEP = (r"(?:is |are |has |have |been |being |was |were |has been |have been )*(?:consistently |always )?"
        r"(?:maintain(?:ed|ing|s)?|stay(?:ed|ing|s)?|remain(?:ed|ing|s)?|held|hold(?:ing|s)?|kept|keep(?:ing|s)?"
        r"|sustain(?:ed|ing|s)?|consistently|always|never(?= (?:below|above|under|over)))")
SPAN = r"(?:(?:for|in|over|during|since)?\s*(?:the |at least |any )?(?:last|past|previous|this|whole|entire|full)?\s*(\d+|a|an|one|two|three|four|five|six|nine|twelve)?\s*(trading days?|days?|weeks?|months?|quarters?|years?|yrs?|candles?|bars?|sessions?))(?: or (?:more|longer|above))?"
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "nine": 9, "twelve": 12}
RSI = "rsi[dwm]"
FRAME_OF = {name[0]: name for name in config.FRAMES}
# How many bars of each timeframe a day, trading day, week, month, quarter, year or candle has.
BARS_IN = {"daily": {"d": 1, "t": 1, "w": 5, "m": 21, "q": 63, "y": 252, "c": 1},
           "weekly": {"d": 1 / 7, "t": 1 / 5, "w": 1, "m": 52 / 12, "q": 13, "y": 52, "c": 1},
           "monthly": {"d": 1 / 30, "t": 1 / 21, "w": 7 / 30, "m": 1, "q": 3, "y": 12, "c": 1}}
COIN_BARS_IN = {**BARS_IN, "daily": {"d": 1, "t": 1, "w": 7, "m": 30, "q": 91, "y": 365, "c": 1}}  # coins trade every day

FILLER = set("""a all an and any are as at be been being by can companies company currently could data display do every
fetch find firm firms for from get give have having has i in is it's its latest like list me my nifty 500 nse now of on s +
please provide show some stock stocks share shares scrip scrips tell that the their them there these they those to want
was we what where which who whose whos with would you your mark level sector sectors industry industries current today
right only good but also either should must names name indian india market me. need see trading trade per each ones + row rs rs. rupees inr priced costing
""".split())

QUARTER_WORDS = {"1st": 1, "first": 1, "q1": 1, "2nd": 2, "second": 2, "q2": 2, "3rd": 3, "third": 3, "q3": 3,
                 "4th": 4, "fourth": 4, "last": None, "latest": None, "q4": 4}
QUARTER_MONTHS = {1: "April to June", 2: "July to September", 3: "October to December", 4: "January to March"}


def _num(text, unit, metric):
    v = float(text.replace(",", ""))
    if metric == "mcap_cr" and unit and unit.startswith("lakh"):
        v *= 100000
    return v


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _span_bars(count, unit_text, frame, bars_in=BARS_IN):
    """Length in days, weeks or months of the timeframe, wording, and a note when it had to be rounded."""
    n = int(count) if count and count.isdigit() else WORDS.get(count, 1)
    letter = "c" if unit_text[0] in "cbs" else unit_text[0]
    bars, bar = max(1, round(n * bars_in[frame][letter])), config.FRAMES[frame].bar
    if bars_in is COIN_BARS_IN and frame == "daily":
        bar = "day"
    used = _plural(bars, bar)
    if letter == "c" or (frame, letter) in (("daily", "d"), ("daily", "t"), ("weekly", "w"), ("monthly", "m")):
        return bars, used, ""
    said = _plural(n, {"d": "day", "t": "trading day", "w": "week", "m": "month", "q": "quarter", "y": "year"}[letter])
    if bars_in[frame][letter] < 1:
        return bars, used, " (this is %s RSI, so I used %s for %s)" % (frame, used, said)
    return bars, said if frame == "monthly" else "%s (%s)" % (said, used), ""


class Text:
    """The question, with each understood phrase blanked out as it is used."""

    def __init__(self, text):
        self.t = " " + re.sub(r"\s+", " ", text) + " "

    def take(self, pattern, keep=""):
        m = re.search(r"(?<![\w])(?:" + pattern + r")(?![\w])", self.t)
        if m:
            self.t = self.t[:m.start()] + keep + " | " + self.t[m.end():]
        return m


def _frame(phrase):
    return FRAME_OF[re.search(r"\brsi([dwm])\b", phrase).group(1)]


def _period(t, count, unit, phrase):
    """The timeframe, length, wording and whether the period must run up to today."""
    frame = _frame(phrase)
    bars, said, note = _span_bars(count, unit, frame)
    # "for 3 months" may be any 3 months. "for the last 3 months" runs up to today.
    when = "now" if re.search(r"\b(?:last|past|previous|since|over the|this|whole|entire|full)\b", phrase) else "any"
    if t.take(r"(?:at )?any ?(?:time|point)(?: in time)?|ever"):
        when = "any"
    return {"frame": frame, "bars": bars, "said": said, "note": note, "when": when, "span": (count, unit)}


def _take_kept_range(t, out):
    keep = RSI + r" (?:which |that )?(?:is |was |has been )?(?:%s )?" % KEEP
    forms = [(">", keep + r"(?:between |from )%s (?:and|to) %s %s" % (NUM, NUM, SPAN)),
             (">", keep + r"%s %s,?(?: and| but| &)? %s %s %s" % (GT, NUM, LT, NUM, SPAN)),
             ("<", keep + r"%s %s,?(?: and| but| &)? %s %s %s" % (LT, NUM, GT, NUM, SPAN))]
    for op, p in forms:
        m = t.take(p)
        if m:
            a, _, b, _, count, unit = m.groups()
            period = _period(t, count, unit, m.group(0))
            for sign, v in ((op, a), ("<" if op == ">" else ">", b)):
                out.append({"f": "rsi_kept", "op": sign, "value": float(v.replace(",", "")), **period})


def _take_kept_rsi(t, out):
    for op, words in ((">", GT), ("<", LT)):
        forms = [
            RSI + r" (?:which |that )?%s (?:its |the )?(?:rsi[dwm] )?%s %s(?: %s)?" % (KEEP, words, NUM, SPAN),
            r"(?:which |that )?%s (?:its |the |an )?rsi[dwm] %s %s(?: %s)?" % (KEEP, words, NUM, SPAN),
            RSI + r" (?:is |was |has been )?%s %s (?:consistently |always )?%s" % (words, NUM, SPAN),
        ]
        for p in forms:
            m = t.take(p)
            if m:
                g = m.groups()
                if g[3]:
                    period = _period(t, g[2], g[3], m.group(0))
                else:
                    period = _period(t, "3", "months", "last " + m.group(0))
                    period.update(when="now", note=" (you gave no period, so I used 3 months)")
                out.append({"f": "rsi_kept", "op": op, "value": float(g[0].replace(",", "")), **period})
                return True
    return False


def _take_quarters(t, out):
    good = r"(?:in |into |making |made |make |with |posted |earn(?:ed|ing) |had |a |positive |net )*profit(?:s|able|ability)?"
    bad = r"(?:in |into |making |made |make |with |posted |had |a |net )*loss(?:es)?(?:[- ]making)?"
    q = (r"(?:the |its |their )?(?:(1st|first|2nd|second|3rd|third|4th|fourth|last|latest|q[1-4])(?: quarter| qtr)?)"
         r"(?:(?: (?:of|in|or|for))?(?: (?:the|this|current|fy|financial|fiscal))*(?: year)?(?: fy)?\s*((?:20)?\d\d)?)?")
    for state, word in (("profit", good), ("loss", bad)):
        for p in (word + r" (?:in|for|during|of|on)? ?" + q, q + r" (?:was |were |is |in )*" + word):
            before = t.t
            m = t.take(p)
            if m and (re.search(r"quarter|qtr|q[1-4]", m.group(0))):
                quarter = QUARTER_WORDS[m.group(1)]
                year = None
                if m.group(2):
                    year = int(m.group(2)) % 100 + 2000
                    if "fy" not in m.group(0) and quarter != 4 and len(m.group(2)) == 4:
                        year += 1  # "Q1 2026" means the April to June 2026 quarter
                    elif "fy" not in m.group(0) and quarter == 4:
                        pass
                out.append({"f": "quarter", "state": state, "quarter": quarter, "year": year})
                more = t.take(r"(?:and|&) (?:in |also |the )*(?:(1st|first|2nd|second|3rd|third|4th|fourth) (?:quarter|qtr)|q([1-4]))")
                if more:
                    other = int(more.group(2)) if more.group(2) else QUARTER_WORDS[more.group(1)]
                    out.append({"f": "quarter", "state": state, "quarter": other, "year": year})
                return True
            if m:
                t.t = before
    return False


def _return_key(count, unit):
    n = int(count) if (count or "").isdigit() else WORDS.get(count, 1)
    return {("month", 3): "ret_3m", ("month", 6): "ret_6m", ("month", 12): "ret_1y", ("week", 52): "ret_1y",
            ("week", 4): "ret_1m"}.get((unit, n)) or (RETURNS[unit] if n == 1 else None)


def _parse_group(text):
    t = Text(text)
    out = []
    _take_kept_range(t, out)
    while _take_kept_rsi(t, out):
        pass
    if out:  # "RSI above 40 for 3 months and above 50 now"
        for op, sign in ((">", GT), ("<", LT)):
            m = t.take(sign + r" (\d\d?) (?:now|today|currently|right now|at present)")
            if m:
                out.append({"f": "metric", "metric": "rsi_" + out[-1].get("frame", "monthly")[0], "op": op, "value": float(m.group(1))})
    m = t.take(r"(?:(?:is |are |about to |going to |close to |near(?:ing)? |hit(?:ting)? |at |to |its |their |an |the |on )*)"
               r"(?:all[- ]?time|record|historic(?:al)?|lifetime)[- ]lows?(?: (?:on|of|in|for))?(?: the| its| their)? rsi[dwm]"
               r"|rsi[dwm] (?:is |are |about to |going to |close to |near(?:ing|by)? |hit(?:ting)? |at |to |its |their |an |the )*"
               r"(?:all[- ]?time|record|historic(?:al)?|lifetime)[- ]lows?")
    if m:
        out.append({"f": "near_record", "frame": _frame(m.group(0))})
    while _take_quarters(t, out):
        pass

    # "Profit up more than 20%" is an amount of growth, not growth every year.
    for item, names in (("profit_growth", r"(?:net )?profits?|earnings"), ("revenue_growth", r"sales|revenues?")):
        m = t.take(r"(?:their |its )?(?:%s) (?:that |which |has |have |is |are )*(?:grew|grown|growing|grows?|up|rose|risen|rising|increased|increasing|jumped)"
                   r"(?: by)? (?:more than|over|above|at least) (\d+(?:\.\d+)?) ?(?:%%|percent)" % names)
        if m:
            out.append({"f": "metric", "metric": item, "op": ">", "value": float(m.group(1))})
    m = t.take(r"(?:within|under|less than) (\d+(?:\.\d+)?) ?(?:%|percent) (?:of|from|below|above|away from) (?:its |their |the )?"
               r"(?:52|fifty[- ]two)[- ]?(?:week|wk)s?[- ](high|low)")
    if m:
        near = float(m.group(1))
        out.append({"f": "metric", "metric": "from_" + m.group(2), "op": ">" if m.group(2) == "high" else "<",
                    "value": -near if m.group(2) == "high" else near})

    # Steady growth over years or quarters.
    what = r"(?:the |their |its |net |yearly |annual |quarterly )*(profits?|earnings|net income|revenues?|sales|turnover)"
    each = r"(?:(?:each|every|per|year on|year over|year after|quarter on|quarter after|each and every)(?: and every)? (year|quarter)|yearly|annually|yoy|qoq|quarterly|consistently|consecutively|(?:for |in |over )?(?:the )?(?:last|past|for) (\d+|two|three|four) (years?|quarters?)|continuously)"
    up = r"(?:is |are |has |have |been |consistently |continuously |steadily )*(?:increas(?:ing|ed|es?)|grow(?:ing|n|s)?|grew|ris(?:ing|es?|en)|improv(?:ing|ed|es?)|higher|up)"
    down = r"(?:is |are |has |have |been )*(?:decreas(?:ing|ed|es?)|fall(?:ing|en|s)?|declin(?:ing|ed|es?)|shrink(?:ing)?|down)"
    for way, verb in (("up", up), ("down", down)):
        for p in (verb + " " + what + "(?: (?:growth )?" + each + ")?", what + " " + verb + "(?: " + each + ")?"):
            m = t.take(p)
            if m:
                word, unit, count, unit2 = m.groups()
                quarterly = "quarter" in (unit or unit2 or "") or "qoq" in m.group(0) or "quarterly" in m.group(0)
                n = (int(count) if count.isdigit() else WORDS[count]) if count else None
                out.append({"f": "steady", "way": way, "item": "revenue" if word[0] in "rst" else "profit",
                            "every": "quarters" if quarterly else "years", "count": n})

    # Returns by name: "1 year return above 20%", "gave more than 20% return in 1 year".
    period = r"(\d+|a|an|one|three|six|twelve)?[- ]?(week|month|quarter|year)(?:s|ly)?"
    size = r"(%s|%s) (-?\d+(?:\.\d+)?) ?(?:%%|percent)?" % (GT, LT)
    for p, order in ((period + r" returns? (?:is |are |of )*" + size, (3, 4, 1, 2)),
                     (r"returns? (?:is |are |of )*" + size + r" (?:in|over|for|during)? ?(?:the )?(?:last |past |this )?" + period, (1, 2, 3, 4)),
                     (r"(?:which |that |have |has )*(?:gave|given|giving|give|gives|returned|with)? ?(?:a )?" + size
                      + r" returns? (?:in|over|for|during)? ?(?:the )?(?:last |past |this )?" + period, (1, 2, 3, 4))):
        m = t.take(p)
        if m:
            sign, amount, count, unit = (m.group(i) for i in order)
            key = _return_key(count, unit)
            if key:
                out.append({"f": "metric", "metric": key, "op": "<" if re.search(LT, sign) else ">", "value": float(amount)})
            else:
                t.t += " return over %s %s" % (count, unit)
    m = t.take(r"(?:has |have |is |are |that |which )*doubled (?:in|over|during)? ?(?:the )?(?:last |past |this )?" + period)
    if m and _return_key(*m.groups()):
        out.append({"f": "metric", "metric": _return_key(*m.groups()), "op": ">", "value": 100.0})
    m = t.take(r"(?:is |are |that |which )*(down|fallen|fell|up|risen)(?: by)?(?: more than| over| at least)? (\d+) ?(?:%|percent) (?:from|below|above) "
               r"(?:its |their |the )?(?:52[- ]?weeks?[- ]|yearly )?(high|low|peak|top|bottom)")
    if m:
        high = m.group(3) in ("high", "peak", "top")
        out.append({"f": "metric", "metric": "from_high" if high else "from_low", "op": "<" if high else ">",
                    "value": -float(m.group(2)) if high else float(m.group(2))})

    # Returns: "up 20% in the last month", "fell more than 10% this year".
    m = t.take(r"(?:has |have |is |are |that |which )*(up|gain(?:ed|ing)?|ris(?:en|ing)|rose|returned|down|fell|fallen|falling|lost|dropped)"
               r"(?: by)?(?: more than| over| above| at least)? (\d+(?:\.\d+)?)\s*(?:%|percent)? (?:in|over|for|during|this)? ?(?:the )?"
               r"(?:last|past|this)? ?(\d+|a|one|three|six)? ?(week|month|quarter|year)s?")
    if m:
        verb, amount, count, unit = m.groups()
        key = _return_key(count, unit)
        if key:
            falling = verb.startswith(("down", "f", "lost", "drop"))
            out.append({"f": "metric", "metric": key, "op": "<" if falling else ">",
                        "value": -float(amount) if falling else float(amount)})
        else:
            t.t += " return over %s %ss" % (count, unit)

    # "Stocks under 100", "shares below Rs 50": a bare amount after "stocks" is the share price.
    for op, sign in ((">", GT), ("<", LT)):
        m = t.take(r"(?:stocks?|shares?|companies|scrips?) (?:which |that |are |is |priced |trading |costing |available |at )*"
                   r"%s ?(?:rs\.?\s*|₹\s*|inr\s*)?(\d+(?:,\d+)*(?:\.\d+)?)(?:\s*(?:rs\.?|rupees?|inr|₹|/-))?"
                   r"(?![\w.,]*\d|\s*(?:%%|percent|crores?\b|cr\b|lakh|x\b|times\b|days?\b|-day|dma\b"
                   r"|(?:of )?(?:%s)\b(?! (?:is |are )?(?:%s|%s|between|\d))))" % (sign, EVERY, GT, LT), keep="stocks")
        if m:
            out.append({"f": "metric", "metric": "price", "op": op, "value": _num(m.group(1), None, "price")})

    # "PE below 20", "more than 15% ROE", "RSI between 40 and 60".
    ratio = r" ?(?:to|/|-)? ?equity"
    for p, filters in [
        (r"(?:debt[- ]free|zero[- ]debt|no debt|without debt|almost debt[- ]free)(?!%s)" % ratio, [("debt_equity", "<", 0.05)]),
        (r"(?:low|little|less) debt(?!%s)" % ratio, [("debt_equity", "<", 0.5)]),
        (r"(?:high|too much|heavy) debt(?!%s)" % ratio, [("debt_equity", ">", 1.5)]),
    ]:
        if t.take(p):
            out += [{"f": "metric", "metric": k, "op": op, "value": v} for k, op, v in filters]

    over_days = r"(?! ?-?(?:days?|weeks?|wks?|[se]?ma|dma)\b)"
    link = r"(?: (?:is|are|was|be|should be|must be|has been|value|ratio|of|currently|now|right now|that|which|at|a))*"
    named = [(key, v[2]) for key, v in METRICS.items() if v[2]]
    for key, words in named:
        m = t.take(r"(?:%s)%s (?:between|from|in between) %s (?:and|to|-) %s" % (words, link, NUM, NUM))
        if m:
            a, ua, b, ub = m.groups()[-4:]
            out.append({"f": "metric", "metric": key, "op": ">", "value": _num(a, ua or ub, key)})
            out.append({"f": "metric", "metric": key, "op": "<", "value": _num(b, ub, key)})
        # "Price above 50 and below 200": the second amount is about the price too.
        for op, first, second in ((">", GT, LT), ("<", LT, GT)):
            m = t.take(r"(?:%s)%s ?%s ?%s,?(?: and| but| &)?(?: is| also)* %s ?%s%s(?! ?(?:%%|percent|crores?\b|cr\b|lakh|-?days?\b|dma\b|sma\b|(?:of )?(?:%s)\b(?! (?:is |are )?(?:%s|%s|between))))" % (
                words, link, first, NUM, second, r"(?!rs\b|₹|inr\b)" if key != "price" else "", NUM, EVERY, GT, LT))
            if m:
                a, ua, b, ub = m.groups()[-4:]
                # "ROE above 15% and below 100" or "RSI above 60 and below 100": the second amount is a price.
                if (ua in ("%", "percent") and not ub) or (key.startswith(("rsi_", "score")) and _num(b, ub, key) >= 100):
                    out.append({"f": "metric", "metric": key, "op": op, "value": _num(a, ua, key)})
                    out.append({"f": "metric", "metric": "price", "op": "<" if op == ">" else ">", "value": _num(b, None, "price")})
                    continue
                out.append({"f": "metric", "metric": key, "op": op, "value": _num(a, ua or ub, key)})
                out.append({"f": "metric", "metric": key, "op": "<" if op == ">" else ">", "value": _num(b, ub, key)})
    # Every "name, then amount" goes first, so that in "price above 500 PE below 20" the 500 stays with the price.
    for form in (r"(?:{name})%s ?{sign} ?{num}" % link + over_days, r"{sign} ?{num} (?:of )?(?:{name})"):
        for key, words in named:
            for op, sign in ((">", GT), ("<", LT)):
                m = t.take(form.format(name=words, sign=sign, num=NUM))
                if m:
                    v, unit = m.groups()[-2:]
                    out.append({"f": "metric", "metric": key, "op": op, "value": _num(v, unit, key)})

    # "RSI around 30" and plain "RSI 30" mean close to that number.
    for key, words in named:
        m = t.take(r"(?:%s)%s (?:around |about |near |nearly |close to |equal to |equals |exactly |approx(?:imately)? )?%s" % (words, link, NUM) + over_days)
        if m:
            v = _num(*m.groups()[-2:], key)
            room = 3 if key.startswith("rsi_") else abs(v) * 0.1
            out += [{"f": "metric", "metric": key, "op": ">", "value": round(v - room, 2)},
                    {"f": "metric", "metric": key, "op": "<", "value": round(v + room, 2)}]
    m = t.take(r"(?:at|around|about|near|for) (?:(?:rs\.?|₹)\s*(\d+(?:,\d+)*)|(\d+(?:,\d+)*)\s*(?:rs\.?|rupees?|₹))")
    if m:
        v = _num(m.group(1) or m.group(2), None, "price")
        out += [{"f": "metric", "metric": "price", "op": ">", "value": round(v * .9, 2)},
                {"f": "metric", "metric": "price", "op": "<", "value": round(v * 1.1, 2)}]

    # Any other amount in rupees, such as "RSI above 40 and under 100 rs".
    for op, sign in ((">", GT), ("<", LT)):
        m = t.take(sign + r" ?(?:(?:rs\.?|₹|inr)\s*(\d+(?:,\d+)*(?:\.\d+)?)|(\d+(?:,\d+)*(?:\.\d+)?)\s*(?:rs\.?|rupees?|inr|₹|/-))"
                   r"(?!\s*(?:crores?|cr|lakh)\b)")
        if m:
            out.append({"f": "metric", "metric": "price", "op": op, "value": _num(m.group(1) or m.group(2), None, "price")})

    presets = [
        (r"low (?:p\s*/\s*e|pe)(?: ratio)?", [("pe", "<", 15)]),
        (r"high (?:p\s*/\s*e|pe)(?: ratio)?", [("pe", ">", 50)]),
        (r"high (?:roe|return on equity)", [("roe", ">", 20)]),
        (r"high (?:profit )?margins?", [("margin", ">", 20)]),
        (r"high dividends?(?: yields?)?|(?:good|best) dividends?(?: yields?)?", [("dividend_yield", ">", 3)]),
        (r"(?:pay(?:s|ing)?|give(?:s)?|giving) (?:a |good |regular )?dividends?|dividend[- ]paying", [("dividend_yield", ">", 0)]),
        (r"fundamentally (?:strong|good|sound|solid)|(?:good|strong|solid|sound) fundamentals?", [("score", ">", 60)]),
        (r"(?:high|good|strong|best) (?:score|rating)s?", [("score", ">", 75)]),
        (r"penny", [("price", "<", 10)]),
        (r"large[- ]?caps?", [("mcap_cr", ">", 100000)]),
        (r"mid[- ]?caps?", [("mcap_cr", ">", 33000), ("mcap_cr", "<", 100000)]),
        (r"small[- ]?caps?", [("mcap_cr", "<", 33000)]),
        (r"(?:near|close to|at|around)(?: its| their| the)? (?:52|fifty[- ]two)[- ]?(?:week|wk)s?[- ]high|(?:52|fifty[- ]two)[- ]?(?:week|wk)s?[- ]high",
         [("from_high", ">", -5)]),
        (r"(?:near|close to|at|around)(?: its| their| the)? (?:52|fifty[- ]two)[- ]?(?:week|wk)s?[- ]low|(?:52|fifty[- ]two)[- ]?(?:week|wk)s?[- ]low",
         [("from_low", "<", 5)]),
    ]
    for f in FRAME_OF:
        presets.append((r"rsi%s (?:is |in |are )*oversold" % f, [("rsi_" + f, "<", 30)]))
        presets.append((r"rsi%s (?:is |in |are )*overbought" % f, [("rsi_" + f, ">", 70)]))
    dma = r"(?:its |their |the )?%s[- ]?(?:(?:days?|d)(?: (?:simple )?(?:moving )?average| dma| s?ma)?|dma|[se]?ma)"
    for n in (200, 50):
        presets.append((r"(?:trading |price )?(?:above|over) " + dma % n, [("vs_dma%d" % n, ">", 0)]))
        presets.append((r"(?:trading |price )?(?:below|under) " + dma % n, [("vs_dma%d" % n, "<", 0)]))
    for p, filters in presets:
        if t.take(p):
            out += [{"f": "metric", "metric": k, "op": op, "value": v} for k, op, v in filters]

    for p, v in ((r"under[- ]?valued|cheap(?:est)?|below (?:their |its )?fair (?:price|value)", "Undervalued"),
                 (r"over[- ]?valued|expensive|above (?:their |its )?fair (?:price|value)", "Overvalued"),
                 (r"fairly (?:priced|valued)", "Fairly priced")):
        if t.take(NOT + r"(?:%s)" % p):
            out.append({"f": "verdict", "value": v, "not": True})
        elif t.take(p):
            out.append({"f": "verdict", "value": v})

    if t.take(NOT + r"(?:in |making )*loss(?:es)?(?:[- ]making)?"):
        out.append({"f": "profitable", "value": True})
    if t.take(NOT + r"(?:in |making )*profit(?:able|s)?(?:[- ]making)?"):
        out.append({"f": "profitable", "value": False})
    if t.take(r"(?:which |that |who )?(?:is |are |were |was )?(?:in |making |make |with )?(?:a |net )?profit(?:able|s)?(?: making)?"
              r"(?: (?:this|last|the|current|in|financial|fiscal|year))*"):
        out.append({"f": "profitable", "value": True})
    if t.take(r"(?:which |that |who )?(?:is |are )?(?:in |making |make |with )?(?:a |net )?loss(?:es)?(?:[- ]making)?(?: (?:this|last|the|year))*"):
        out.append({"f": "profitable", "value": False})

    banned = t.take(LEAVE_OUT + r"(?:the )?(?:%s)(?: (?:sector|stocks?|companies|shares?))*(?:(?:,| and|,? ?&)+ (?:the )?(?:%s)(?: (?:sector|stocks?|companies|shares?))*)*"
                    % (ANY_SECTOR, ANY_SECTOR))
    for text, exclude in ((Text(banned.group(0)) if banned else None, True), (t, False)):
        names = [n for p, found in SECTORS if text and text.take(p) for n in found]
        if names:
            out.append({"f": "sector", "names": names, "exclude": exclude})

    # "RSI above 40 and price under 100 for 3 months": the period is about the RSI.
    now = [f for f in out if f["f"] == "metric" and f["metric"].startswith("rsi_")]
    m = t.take(SPAN) if now else None
    if m:
        for f in now:
            period = _period(t, m.group(1), m.group(2), "rsi%s %s" % (f["metric"][-1], m.group(0)))
            out[out.index(f)] = {"f": "rsi_kept", "op": f["op"], "value": f["value"], **period}

    # An amount with no name, such as "in profit and under 100", can only be a price. It is left
    # alone when there are words nobody understood, since it may belong to them.
    before, found = t.t, []
    m = t.take(r"(?:between|from) %s (?:and|to) %s" % (AMOUNT, AMOUNT))
    if m:
        found = [(">", m.group(1)), ("<", m.group(2))]
    else:
        for op, sign in ((">", GT), ("<", LT)):
            m = t.take(sign + " ?" + AMOUNT)
            if m:
                found.append((op, m.group(1)))
    if found:
        if set(_leftover(t.t)) <= PRICE_HINTS:
            t.t = ""
            out += [{"f": "metric", "metric": "price", "op": op, "value": _num(v, None, "price")} for op, v in found]
        else:
            t.t = before
    return out, _leftover(t.t)


# A bare amount: no percent, crore or period after it.
AMOUNT = (r"(?:rs\.?\s*|₹\s*|inr\s*)?(\d+(?:,\d+)*(?:\.\d+)?)(?:\s*(?:rs\.?|rupees?|inr|₹|/-))?"
          r"(?![\w.,]*\d|\s*(?:%|percent|crores?\b|cr\b|lakh|x\b|times\b|(?:trading )?days?\b|-day|weeks?\b|months?\b|years?\b|dma\b))")
PRICE_HINTS = {"trade", "trades", "cost", "costs", "rate", "rates", "value", "range", "available", "budget"}


def _leftover(text):
    return [w for w in re.findall(r"[^\s|,.;:?!()\"']+", text) if w not in FILLER and w not in {"&", "-", "or"}]


SORTS = [(r"(?:highest|best|top|most|maximum|largest|biggest)", True), (r"(?:lowest|least|smallest|minimum|cheapest)", False)]


HUNDREDS = {"one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}


SPELL = ("price above below under between market dividend profit profitable undervalued overvalued months quarter growth "
         "increasing margin stocks companies score equity yield sector greater oversold overbought crore maintained").split()


def _spell(word):
    """Fixes one wrong, missing, extra or swapped letter in the words that matter most."""
    if len(word) < 4 or not word.isalpha() or word in FILLER or word in NOT_TYPOS:
        return word
    for right in SPELL:
        if word == right or word.startswith(right) or right.startswith(word) or word[0] != right[0] or abs(len(word) - len(right)) > 1 or (len(word) == 4 and len(right) != 5):
            continue
        i = 0
        while i < min(len(word), len(right)) and word[i] == right[i]:
            i += 1
        a, b = word[i:], right[i:]
        if a[1:] == b[1:] or a[1:] == b or a == b[1:] or (a[:2] == b[:2][::-1] and a[2:] == b[2:]):
            return right
    return word


NOT_TYPOS = {"prime", "prize", "scope", "store", "shore", "above", "stock", "month", "greatest", "crores"}


_AMOUNT = r"(?:rs\.? ?|₹ ?)?\d[\d,.]*(?: ?(?:%|percent|(?:lakh )?crores?|(?:lakh )?cr|rs|rupees)(?![a-z]))?"
_SIZE = r"(?:(?:%s|%s) ?%s|between %s (?:to|and) %s)" % (GT, LT, _AMOUNT, _AMOUNT, _AMOUNT)
_EITHER = re.compile(r"(?<![\w])((?:%s) (?:is |are )*)?(%s) or (?:is |are )?(%s|%s to %s)(?![\d.,]*[\d%%]| (?:%s)\b| ?-?(?:dma|day))" % (
    EVERY, _SIZE, _SIZE, _AMOUNT, _AMOUNT, EVERY))


def _alternatives(q):
    """ "Price under 100 and RSI below 30 or above 70": the price goes with both halves of the RSI."""
    m = re.search(r"((?:(?:%s) (?:is |are )*)?%s) orelse ((?:(?:%s) (?:is |are )*)?(?:%s|%s to %s))" % (
        EVERY, _SIZE, EVERY, _SIZE, _AMOUNT, _AMOUNT), q)
    if not m:
        quarter = r"((?:1st|first|2nd|second|3rd|third|4th|fourth)(?: quarter| qtr)?|q[1-4])"
        m = re.search(r"\b((?:in |making )?(?:profit(?:able)?|loss) (?:in |for |during )?(?:the )?)%s or (?:in )?(?:the )?%s\b" % (quarter, quarter), q)
        if m:
            before, after = q[:m.start()], q[m.end():]
            return _alternatives(before + m.group(1) + m.group(2) + after + " or " + before + m.group(1) + m.group(3) + after)
        return q.replace(" orelse ", " or ")
    before, after = q[:m.start()], q[m.end():]
    second = re.sub(r"^((?:%s) )?(?=(?:rs\.? ?|₹ ?)?\d)" % EVERY, lambda x: (x.group(1) or "") + "between ", m.group(2))
    return _alternatives(before + m.group(1) + after + " or " + before + second + after)


def _tidy(q):
    """Brings the many ways of typing the same thing down to one."""
    if "rsi" in q:
        q = re.sub(r"\bhalf (?:a |an )?year\b", "6 months", q)
        q = re.sub(r"\b(\d+\.5) years?\b", lambda m: "%d months" % (float(m.group(1)) * 12), q)
        q = re.sub(r"\b(\d+) ?(?:to|-) ?\d+ (?=weeks?|months?|years?)", r"at least \1 ", q)
        q = re.sub(r" ?, ?(?=\d+ (?:days?|weeks?|months?|years?)\b)", " for ", q)
    q = re.sub(r"(?<![<>]) ?[:=](?!=) ?", " ", q)
    q = re.sub(r"\b(\d+(?:\.\d+)?) ?(?:lakhs?|lacs?)\b(?! ?(?:cr|crores?)\b)", lambda m: "%d" % (float(m.group(1)) * 100000), q)
    q = re.sub(r"\blacs?\b|\blakhs\b", "lakh", q)
    q = re.sub(LEAVE_OUT + r"(?:%s)(?: (?:sector|stocks?))?(?: or (?:%s)\b)+" % (ANY_SECTOR, ANY_SECTOR), lambda m: m.group(0).replace(" or ", " and "), q)
    q = re.sub(r"\b(under|over) (?=valued|priced\b)", r"\1", q).replace("overpriced", "overvalued").replace("underpriced", "undervalued")
    q = " ".join(_spell(w) for w in q.split(" "))
    q = re.sub(r"\bp\.\s?([eb])\b\.?", r"p\1", q)
    q = re.sub(r"\b(price|pe|score|rating|ratio|cap|level|value|rate)s\b", r"\1", q)
    q = re.sub(r"\b(more|less|greater|higher|lower|cheaper|smaller) then\b", r"\1 than", q)
    q = re.sub(r"\bcheaper than\b", "less than", q)
    q = re.sub(r"\bnot (more|less|greater|higher|lower) than\b",
               lambda m: "no more than" if m.group(1) in ("more", "greater", "higher") else "no less than", q)
    q = re.sub(r"\b(?:did|does|do|has|have|was|is)(?:n't| not|nt) (?:go |gone |fall |fallen |drop |dropped |been |come )*(below|under|above|over)\b",
               lambda m: "never below" if m.group(1) in ("below", "under") else "never above", q)
    q = re.sub(r"\b(?:(%s) )?hundred\b" % "|".join(HUNDREDS), lambda m: str(HUNDREDS.get(m.group(1), 1) * 100), q)
    q = re.sub(r"(?<![\w.,])(\d[\d,.]*(?: ?(?:%|cr|crores?))?)\+(?!\w)", r"above \1", q)
    q = re.sub(r"\b(?:up ?to|within) (?=(?:rs\.? ?|₹ ?)?\d[\d,.]*(?![\d,.%]| ?(?:%|percent|day|week|month|year)))", "under ", q)
    q = re.sub(r"(\d) ?(?:/ ?100|out of (?:100|hundred))(?![\w/])", r"\1", q)
    q = re.sub(r"\b(\d+(?:\.\d+)?)k\b", lambda m: "%g" % (float(m.group(1)) * 1000) if float(m.group(1)) < 1000 else m.group(0), q)
    q = re.sub(r"\b(?:in a row|straight|consecutive|back to back) ?|\b(?:continuously|consistently|constantly) (?=for\b)", "", q)
    q = re.sub(r"\bfor (?:more than|over|minimum|atleast) (?=(?:\d+|%s) (?:day|week|month|year))" % "|".join(WORDS), "for at least ", q)
    q = re.sub(r"\b(?:lowest|low) ever\b|\bever lowest\b|\blowest of all time\b", "all time low", q)
    q = re.sub(r"\b(?:quarter|qtr) (1|2|3|4|one|two|three|four)\b", lambda m: "q%d" % (WORDS.get(m.group(1)) or int(m.group(1))), q)
    q = re.sub(r"\b(?:fy ?)?20(\d\d)-(?:20)?(\d\d)\b", lambda m: "fy" + m.group(2) if int(m.group(2)) == int(m.group(1)) + 1 else m.group(0), q)
    q = re.sub(r"\b(?:in |within )?(?:the |a )?range (?:of |between |from )*(?=(?:rs\.? ?|₹ ?)?\d)", "between ", q)
    q = re.sub(r"\b(?!20\d\d-)(\d+) ?- ?(\d+)\b", r"\1 to \2", q)
    q = re.sub(r"\b(%s) (?=\d[\d,.]* to \d)" % EVERY, r"\1 between ", q)
    # "100 or less", "less than or equal to 100", "crossed above 60"
    amount = r"((?:rs\.? ?|₹ ?)?\d[\d,.]*(?: ?(?:%|percent|crores?|cr|rs|rupees)(?![a-z]))?)"
    q = re.sub(r"(?:\b(?:is|of|at) )?(?<![\w.,])" + amount + r" or (?:less|lower|below|under|lesser)\b(?! than| (?:rs|₹)? ?\d)", r"under \1", q)
    q = re.sub(r"(?:\b(?:is|of|at) )?(?<![\w.,])" + amount + r" (?:or (?:more|higher|above|over|greater)\b(?! than| (?:rs|₹)? ?\d)|plus\b)", r"above \1", q)
    q = re.sub(r"\b(than|below|above|under|over)(?: or)? equals?(?: to)?\b", r"\1", q)
    q = re.sub(r"\bequals?(?: to)? or (?=less|more|greater|below|above|under|over)", "", q)
    q = re.sub(r"\bcross(?:ed|ing|es)? (?=above|over|below|under)", "", q)
    q = re.sub(r"\bcrossing\b", "crossed", q)
    # "RSI below 30 or above 70" and "price 10 to 20 or 30 to 40" repeat the name for the second amount.
    q = q.replace(" either ", " ")
    # "IT or pharma stocks": a list of sectors already means any of them.
    q = re.sub(r"\b(%s)((?: (?:sector|stocks?|companies|shares?))?) or (?=(?:%s)\b)" % (ANY_SECTOR, ANY_SECTOR), r"\1\2 and ", q)
    q = _EITHER.sub(lambda m: "%s%s orelse %s%s" % (m.group(1) or "", m.group(2), m.group(1) or "", m.group(3)), q)
    q = re.sub(r"\b(above|over|below|under) 50 and (?=(?:above|over|below|under) 200 ?-?(?:dma|day|ema|sma))", r"\1 50 dma and ", q)
    q = re.sub(r"\bmost (undervalued|overvalued)\b(.*)", lambda m: "%s%s with %s upside" % (
        m.group(1), m.group(2), "highest" if m.group(1) == "undervalued" else "lowest"), q)
    return re.sub(r"\b(\d+) (best|top)\b", r"top \1 \2", q)


_NAME = {"d": r"(?:daily|1[ -]?day|1d)", "w": r"(?:weekly|1[ -]?week|1w)", "m": r"(?:monthly|1[ -]?month)"}
_ONE = "(?:%s)" % "|".join(_NAME.values())
_CHART = r"(?:time ?frames?|tf|charts?|basis|candles?|scale|period|closing)"
_JOIN = r"(?: ?, ?(?:and |or )?| ?& ?| ?\+ ?| ?/ ?| and | or | as well as )(?:the |on |in )*"
_LIST = r"(?:%s(?: %s)?(?:%s%s(?: %s)?)*)" % (_ONE, _CHART, _JOIN, _ONE, _CHART)
_WORD = r"(?:daily|weekly|monthly)"
_WORDS = r"(?:%s(?:%s%s)*)" % (_WORD, _JOIN, _WORD)
_ALL = r"(?:all|every|each|any)(?: of)?(?: the)?(?: (?:3|three))? (?:time ?frames?|tfs?|charts?)"
_LIMIT = r"(?:is |also |stays? |stayed |should be |must be )*(?:above|over|below|under|between|more than|less than|greater than|higher than|lower than|at least|at most|>|<)"


def _letters(words):
    """The timeframes named in a phrase, and whether any one of them is enough."""
    if re.search(_ALL, words):
        return "dwm", "any" in words
    found = "".join(k for k, p in _NAME.items() if re.search(r"(?<!\w)%s(?!\w)" % p, words))
    return found, " or " in words


def _name_rsi(q, frame):
    """Writes each RSI in the question as rsid, rsiw or rsim.

    "Daily and weekly RSI above 60" is asked once per timeframe, so this returns several
    questions, and whether one of them is enough. The last value says if `frame` was needed.
    """
    q = re.sub(r"\brsis\b", "rsi", q)
    q = re.sub(r"\b(?:wekly|weekely|weakly)\b", "weekly", re.sub(r"\b(?:dayly|dialy|daliy)\b", "daily", re.sub(r"\b(?:montly|monthy|monthely)\b", "monthly", q)))
    if not re.search(r"\b(?:rsi|oversold|overbought)\b", q):
        return [q], False, False
    # "Oversold" is about RSI even when that word is missing.
    q = re.sub(r"\brsi (?:(?:is|are|in|at) )*(?=(?:oversold|overbought)\b)", "", q)
    q = re.sub(r"\b(oversold|overbought)(?: rsi)?\b", r"rsi \1", q)
    q = re.sub(r"\brsi (?:all|both|each) ", "rsi ", q)
    q = re.sub(r"\brsi ?\( ?14 ?(?:,|periods?)+ ?(?=[a-z])", "rsi (", q)
    q = re.sub(r"\brsi ?\(? ?14\b(?: ?(?:period|days?|weeks?|months?))?(?! ?(?:to|-) ?\d)\)?(?: ?, ?)?", "rsi ", q)
    q = re.sub(r"\s+", " ", q)
    q = re.sub(r"\brsi ?\(", "rsi (", q)
    q = re.sub(r"\b(\d+) (?:(%s) )(?:candles?|bars?|closes?|sessions?)\b" % _ONE, r"\1 candles on \2 chart", q)
    # "Above 60 on daily and above 50 on weekly" says RSI once for both.
    twice = r"(\b%s(?: %s)?)(?: and| but| &| ?,)+ (%s ?\d[\d.]* (?:on|in) (?:the |a )?%s\b)" % (_WORD, _CHART, _LIMIT, _WORD)
    while re.search(twice, q):
        q = re.sub(twice, r"\1 and rsi \2", q)
    marks, one_enough = [], False

    def mark(words):
        nonlocal one_enough
        found, either = _letters(words)
        one_enough = one_enough or (either and len(found) > 1)
        marks.append(found)
        return "\x00%d\x00" % (len(marks) - 1)

    # "Up 10% in 1 month, RSI above 40" is not about the 1 month RSI.
    into = r"(?<![\w-])(?:(?=[a-z])|(?=1[ -]?\w+ %s)|(?=1)(?<!last )(?<!past )(?<!in )(?<!for )(?<!this ))" % _CHART
    # Said right before RSI: "weekly RSI", "on the daily chart RSI".
    q = re.sub(r"(?:\b(?:on|in|at|using) )?(?:the |a )?%s(%s|%s),? (?:the |its )?rsi\b" % (into, _LIST, _ALL), lambda m: mark(m.group(1)), q)
    # Right after it: "RSI weekly", "RSI (daily)", "RSI on weekly".
    q = re.sub(r"\brsi (?:\((?:on |in )?(?:the )?(%s|%s)\)|(?:on |in |at |of )?(?:the |a )?(%s|%s)(?![\w-])(?! rsi| ?\x00))" % (_LIST, _ALL, _LIST, _ALL),
               lambda m: mark(m.group(1) or m.group(2)), q)
    # "Daily RSI above 60, weekly above 50" leaves the second RSI out.
    q = re.sub(r"(?<![\w-])(daily|weekly|monthly) (?=%s)" % _LIMIT, lambda m: mark(m.group(1)) + " ", q)
    # At a distance: "RSI below 30 and PE below 20 on the weekly chart".
    far = re.compile(r"\(?(?:\b(?:on|in|at|using|for) )?(?<![\w-])(?:the |a |its )*(%s %s|%s)(?!\w)\)?|\b(?:on|in|at|using|for) (?:the |a )?(%s)(?!\w)" % (_LIST, _CHART, _ALL, _WORDS))
    start = 0
    while True:
        m = far.search(q, start)
        if not m:
            break
        plain = [x.span() for x in re.finditer(r"\brsi\b", q)]
        aim = [x for x in plain if x[1] <= m.start()] or [x for x in plain if x[0] >= m.end()]
        if not aim:
            start = m.end()
            continue
        tag = mark(m.group(1) or m.group(2))
        for a, b in sorted(aim + [m.span()], reverse=True):
            q = q[:a] + (" " if (a, b) == m.span() else tag) + q[b:]
        start = 0
    q, unnamed = re.subn(r"\brsi\b", mark(frame), q)
    out = []
    for i in range(max(map(len, marks))):
        out.append(re.sub(r"\x00(\d+)\x00", lambda m: "rsi" + marks[int(m.group(1))][min(i, len(marks[int(m.group(1))]) - 1)], q))
    return [re.sub(r"\s+", " ", x).strip() for x in out], one_enough, bool(unnamed)


COIN_METRICS = {"rsi_d", "rsi_w", "rsi_m", "mcap_cr", "volume_cr", "score", "upside", "ret_1w", "ret_1m", "ret_3m", "ret_6m", "ret_1y",
                "price", "from_high", "from_low", "from_peak", "vs_dma50", "vs_dma200"}
COIN_VERDICTS = {"Below usual": "Undervalued", "Above usual": "Overvalued", "Near usual": "Fairly priced"}
_UNITS = {"t": 1e12, "b": 1e9, "m": 1e6}


def _coin_words(q):
    """A question about coins, reworded the way the same thing is asked about stocks.

    Returns it with any conditions about the all-time high, which only coins have. Amounts in
    millions and billions of dollars become crores (ten millions), the unit sizes are kept in.
    """
    def crore(dollars):
        return ("%.7f" % (dollars / 1e7)).rstrip("0").rstrip(".") + " cr"

    q, extra = " %s " % q.lower().replace("’", "'"), []
    q = re.sub(r"(?<![\d.])\.(?=\d)", "0.", q)
    high = r"(?:the |its |their |an |of |from |below )*(?:all[- ]?time[- ]?highs?|ath|record highs?|peaks?)\b"
    for form, op in ((r"(?:which |that |are |is |trading |have |has )*(?:down|fallen|fell|dropped|lost|below|more than|over|at least)(?: by| more than| over| at least| above)* (\d+(?:\.\d+)?) ?(?:%|percent)(?: or more)? (?:down |off |lower )?(?:from |below |off |than )" + high, "<"),
                     (r"(?:which |that |are |is |trading )*(?:within|less than|under) (\d+(?:\.\d+)?) ?(?:%|percent) (?:of |from |below )" + high, ">"),
                     (r"(?:which |that |are |is |trading )*(?:near(?:ing)?|close to|at|around) " + high, ">")):
        m = re.search(r"\b" + form, q)
        if m and "rsi" not in q[m.end():m.end() + 5]:
            extra.append({"f": "metric", "metric": "from_peak", "op": op, "value": -float(m.group(1)) if m.groups() else -10.0})
            q = q[:m.start()] + " " + q[m.end():]
    q = re.sub(r"\b(?:crypto ?currenc(?:y|ies)|cryptos?|alt ?coins?|coins?|tokens?)\b", "stocks", q)
    q = re.sub(r"\bstocks(?: stocks)+\b", "stocks", q)
    q = re.sub(r"\b(?:(?:24 ?-?(?:h|hr|hrs|hours?)|daily|trading|traded) )*volumes?(?: traded)?\b", "coinvolume", q)
    amount = r"(\d[\d,]*(?:\.\d+)?)"
    q = re.sub(r"\$ ?%s ?(trillion|tn|t|billion|bn|b|million|mln|mn|mil|m)\b(?: (?:dollars?|usd))?|\b%s ?(trillion|tn|billion|bn|million|mln|mn)\b(?: (?:dollars?|usd))?" % (amount, amount),
               lambda m: crore(float((m.group(1) or m.group(3)).replace(",", "")) * _UNITS[(m.group(2) or m.group(4))[0]]), q)
    size = r"((?:market ?cap(?:itali[sz]ation)?|mcap|coinvolume)\b[a-z <>=]*?)(?:\$ ?)?%s( ?[bmt]\b)?(?![\d.,]*\d| ?(?:cr|%%|percent)\b)" % amount

    def sized(m):
        n = float(m.group(2).replace(",", ""))
        return "%s %s" % (m.group(1).rstrip(), crore(n * _UNITS[m.group(3).strip()] if m.group(3) else n if n >= 1e6 else n * 1e6))
    q = re.sub(size, sized, q)
    q = re.sub(r"\$ ?(?=\d)", "rs ", q)
    q = re.sub(r"(?<=\d) ?(?:\$|usd\b|dollars?\b)", " rupees", q)
    q = re.sub(r"\b(?:usd|dollars?)\b", " ", q)
    q = re.sub(r"\bpenny\b", "price under 0.1", q)
    for words, sizes in ((r"large|big", "market cap above 1000 cr"), (r"mid|medium", "market cap above 100 cr market cap below 1000 cr"), (r"small|micro", "market cap below 100 cr")):
        q = re.sub(r"\b(?:%s)(?:[- ]?caps?\b| (?=stocks\b))" % words, sizes + " ", q)
    q = re.sub(r"\b(?:usual|normal|average) price\b", "fair price", q)
    return re.sub(r"\s+", " ", q).strip(), extra


def _for_coins(spec, extra):
    """Takes out what coins do not have, and counts days the way coins trade."""
    groups, gone = [], []
    for g in spec["groups"] or ([[]] if extra else []):
        kept = []
        for f in g:
            if f["f"] == "metric" and f["metric"] not in COIN_METRICS:
                gone.append(METRICS[f["metric"]][0])
            elif f["f"] in ("quarter", "steady", "profitable"):
                gone.append("sales" if f.get("item") == "revenue" else "profit or loss")
            elif f["f"] == "sector":
                gone.append("sector")
            else:
                if f["f"] == "rsi_kept" and f.get("span"):
                    bars, said, note = _span_bars(*f["span"], f["frame"], COIN_BARS_IN)
                    f = {**f, "bars": bars, "said": said, "note": f["note"] if "gave no period" in f["note"] else note}
                kept.append(f)
        if kept or extra:
            groups.append(kept + extra)
    if spec["sort"] and spec["sort"][0] not in COIN_METRICS:
        gone.append(METRICS[spec["sort"][0]][0])
        spec["sort"] = None
    words = {"coinvolume": "volume", "stocks": "coins", "cr": "", "rupees": "dollars"}
    ignored = [words.get(w, w) for w in spec["ignored"]] + ["%s (coins have none)" % g for g in gone]
    return {**spec, "groups": groups, "ignored": [w for w in dict.fromkeys(ignored) if w]}


def parse(question, frame=config.MAIN_FRAME, market="stocks"):
    if market == "crypto":
        words, extra = _coin_words(question)
        return _for_coins(_parse(words, frame), extra)
    return _parse(question, frame)


def _parse(question, frame):
    """Returns {"groups": [[filter, ..], ..], "sort", "limit", "ignored"}. Groups are joined by OR.

    `frame` is the RSI timeframe meant when the question does not name one.
    """
    if question != question.upper():
        question = re.sub(r"\bIT\b", "information technology", question)
    q = re.sub(r"\bit's\b", "its", question.lower().replace("’", "'")).strip()
    q = re.sub(r"(\d)(?=(?:days?|weeks?|months?|years?|yrs?|crores?|rs|rupees?)\b)", r"\1 ", re.sub(r"^\s*\d+[.)]\s+", "", q))
    versions, one_enough, uses_frame = _name_rsi(q, frame)
    specs = [_read(v) for v in versions]
    out = specs[0]
    for more in specs[1:]:
        if one_enough or len(more["groups"]) != len(out["groups"]):
            out["groups"] += [g for g in more["groups"] if g not in out["groups"]]
        else:
            out["groups"] = [g + [f for f in extra if f not in g] for g, extra in zip(out["groups"], more["groups"])]
    out["ignored"] = list(dict.fromkeys(re.sub(r"^rsi[dwm]$", "rsi", w) for w in out["ignored"]))
    out["uses_frame"] = uses_frame
    return out


def _read(q):
    """One question in which every RSI is named."""
    q = _tidy(q)
    # "loss making companies in Q2" reads the same as "in loss in Q2".
    q = re.sub(r"\b(profit(?:able)?|loss)(?:[- ]making)? (?:companies|company|stocks?|firms?) (in|for|during) "
               r"(?=(?:the )?(?:1st|first|2nd|second|3rd|third|4th|fourth|last quarter|latest quarter|q[1-4]))", r"in \1 \2 ", q)
    q = re.sub(r"\bin profitable (?=in|for|during)", "in profit ", q)
    sort = limit = None
    t = Text(q)
    m = t.take(r"(?:the )?(?:top|first|best) (\d+)")
    if m:
        limit = int(m.group(1))
    m = t.take(r"(?:(?:the )?(?:top|biggest|best|worst) )?(gainers?|losers?|performers?)(?: (?:in|of|over|for|from))?(?: (?:the |this |last |past )*"
               r"(?:(\d+|one|three|six) )?(week|month|quarter|year)s?)?(?! today)")
    if m and (not m.group(3) or _return_key(m.group(2), m.group(3))):
        sort = [_return_key(m.group(2), m.group(3) or "month"), not (m.group(1).startswith("loser") or "worst" in m.group(0))]
    names = "|".join("(?P<%s>%s)" % (k, v[2]) for k, v in METRICS.items() if v[2])
    m = t.take(r"(?:(?:sort(?:ed)?|order(?:ed)?|rank(?:ed)?) )?by (?:the )?(?:highest |lowest )?(?:%s)(?: (?:ascending|descending|high to low|low to high))?" % names)
    if m:
        low = re.search(r"lowest|ascending|low to high", m.group(0)) and "descending" not in m.group(0)
        sort = [next(k for k, v in m.groupdict().items() if v), not low]
    elif not sort:
        for p, high in SORTS:
            m = t.take(r"(?:by |with |having )?(?:the )?" + p + r" (?:%s)(?! (?:above|over|below|under|less|more|>|<))" % names)
            if m:
                sort = [next(k for k, v in m.groupdict().items() if v), high]
                break
    if not sort and t.take(r"(?:the )?(?:best|top)(?: rated)?(?= (?:[a-z-]+ ){0,2}(?:stocks?|shares?|companies))"):
        sort = ["score", True]
    rest = t.t.replace("|", " ")
    # "1st quarter or this year" is one idea, not two alternatives.
    rest = re.sub(r"(quarter|qtr|q[1-4]) or (this|the current) year", r"\1 of \2 year", rest)

    rest = _alternatives(rest)

    pieces, held = [], ""
    for piece in re.split(r"\bor\b", rest):
        filters, _ = _parse_group(held + piece)
        if filters:
            pieces.append(held + piece)
            held = ""
        else:
            held += piece + " or "
    if held:
        if pieces:
            pieces[-1] += " or " + held
        else:
            pieces.append(held)
    groups, ignored = [], []
    for piece in pieces:
        filters, left = _parse_group(piece)
        ignored += left
        if filters:
            groups.append(filters)
    # "IT or pharma stocks with ROE above 15": one alternative is only a sector, so merge the sectors.
    if len(groups) > 1 and any(len(g) == 1 and g[0]["f"] == "sector" for g in groups[:-1]):
        sectors = [f for g in groups for f in g if f["f"] == "sector" and not f["exclude"]]
        others = [f for g in groups for f in g if f["f"] != "sector" or f["exclude"]]
        groups = [[{"f": "sector", "names": [n for s in sectors for n in s["names"]], "exclude": False}] + others]
    if limit and not sort and any(f["f"] == "verdict" for g in groups for f in g):
        sort = ["upside", all(f["value"] != "Overvalued" for g in groups for f in g if f["f"] == "verdict")]
    return {"groups": groups, "sort": sort, "limit": limit, "ignored": list(dict.fromkeys(ignored))}


# --- Running filters -------------------------------------------------------

EXTRA_LABELS = {"from_high": ("Below 52-week high", "%"), "from_low": ("Above 52-week low", "%"),
                "from_peak": ("Below its highest price", "%"),
                "vs_dma50": ("Against 50-day average", "%"), "vs_dma200": ("Against 200-day average", "%")}


def _label(metric, coin=False):
    if coin and metric == "upside":
        return "Room up to usual price", "%"
    return METRICS[metric][:2] if metric in METRICS else EXTRA_LABELS[metric]


def _fmt(v, unit, coin=False):
    if coin and unit in ("₹", "cr"):
        market = config.MARKETS["crypto"]
        return config.money(v, market) if unit == "₹" else config.big_money(v * F.CRORE, market)
    n = ("%.2f" % v).rstrip("0").rstrip(".") if v % 1 else "{:,.0f}".format(v)
    return "₹" + n if unit == "₹" else n + (" crore" if unit == "cr" else unit)


def _quarter_end(quarter, year):
    """Last month of a fiscal quarter, as (calendar year, month)."""
    month = [6, 9, 12, 3][quarter - 1]
    return (year if month <= 3 else year - 1), month


def _latest_year(quarter):
    """Fiscal year of the most recent finished quarter with this number."""
    now = F.today()
    fy = F.fiscal_year(now)
    y, m = _quarter_end(quarter, fy)
    return fy if (y, m) < (now.year, now.month) else fy - 1


def describe(f, coin=False):
    kind = f["f"]
    if kind == "metric":
        label, unit = _label(f["metric"], coin)
        special = {("from_peak", "<"): "More than %g%% below its highest price" % abs(f["value"]),
                   ("from_peak", ">"): "Within %g%% of its highest price" % abs(f["value"]),
                   ("from_high", ">"): "Within %g%% of its 52-week high" % abs(f["value"]),
                   ("from_low", "<"): "Within %g%% of its 52-week low" % abs(f["value"]),
                   ("from_high", "<"): "More than %g%% below its 52-week high" % abs(f["value"]),
                   ("from_low", ">"): "More than %g%% above its 52-week low" % abs(f["value"]),
                   ("vs_dma50", ">"): "Price above its 50-day average", ("vs_dma50", "<"): "Price below its 50-day average",
                   ("vs_dma200", ">"): "Price above its 200-day average",
                   ("vs_dma200", "<"): "Price below its 200-day average"}.get((f["metric"], f["op"]))
        if special:
            return special
        return "%s %s %s" % (label, "above" if f["op"] == ">" else "below", _fmt(f["value"], unit, coin))
    if kind == "rsi_kept" and f.get("when") == "any":
        return "%s RSI stayed %s %g for %s in a row, ending any time in the last 12 months%s" % (
            f["frame"].capitalize(), "above" if f["op"] == ">" else "below", f["value"], f["said"], f.get("note", ""))
    if kind == "rsi_kept":
        return "%s RSI stayed %s %g for the whole of the last %s%s" % (
            f["frame"].capitalize(), "above" if f["op"] == ">" else "below", f["value"], f["said"], f.get("note", ""))
    if kind == "near_record":
        return "%s RSI close to, or at, its all-time low" % f["frame"].capitalize()
    if kind == "quarter":
        state = "Made a profit" if f["state"] == "profit" else "Made a loss"
        if f["quarter"] is None:
            return state + " in the latest reported quarter"
        year = f["year"] or _latest_year(f["quarter"])
        y, _ = _quarter_end(f["quarter"], year)
        return "%s in Q%d of the %d-%02d financial year (%s %d)" % (
            state, f["quarter"], year - 1, year % 100, QUARTER_MONTHS[f["quarter"]], y)
    if kind == "steady":
        item = "Profit" if f["item"] == "profit" else "Sales"
        way = "rose" if f["way"] == "up" else "fell"
        span = ("each of the last %d %s" % (f["count"], f["every"]) if f.get("count")
                else "every year on record (up to 4 years of accounts)" if f["every"] == "years"
                else "every one of the last 4 quarters")
        return "%s %s in %s" % (item, way, span)
    if kind == "verdict" and coin:
        return ("Not " if f.get("not") else "") + {"Undervalued": "More than 25% below its usual price", "Overvalued": "More than 25% above its usual price",
                                                   "Fairly priced": "Within 25% of its usual price"}[f["value"]]
    if kind == "verdict":
        return ("Not %s against our fair price" % f["value"].lower()) if f.get("not") else "%s against our fair price" % f["value"]
    if kind == "profitable":
        return "Made a %s over the last 12 months" % ("profit" if f["value"] else "loss")
    if kind == "sector":
        names = ["Banks" if n == "_bank" else n for n in f["names"]]
        return ("Not in " if f["exclude"] else "In ") + " or ".join(dict.fromkeys(names))
    raise ValueError(kind)


def _steady_values(s, f):
    key = f["item"] + "_" + f["every"]
    points = s.get(key) or []
    # Compare only periods that follow each other, since some reports are missing from the data.
    longest, run = (100 if f["every"] == "quarters" else 400), points[-1:]
    for p in reversed(points[:-1]):
        if (date.fromisoformat(run[0][0]) - date.fromisoformat(p[0])).days > longest:
            break
        run.insert(0, p)
    points = run
    if f.get("count"):
        need = f["count"] + 1
        return points[-need:] if len(points) >= need else None
    return points if len(points) >= 3 else None


def _last_stretch(s, f):
    """How many days, weeks or months ago the latest long-enough stretch ended, or None if there was none in the last year."""
    tail = s["frames"][f["frame"]]["tail"]
    run, ended = 0, None
    for i, v in enumerate(tail):
        run = run + 1 if (v > f["value"] if f["op"] == ">" else v < f["value"]) else 0
        if run >= f["bars"]:
            ended = len(tail) - 1 - i
    return ended if ended is not None and ended < (COIN_BARS_IN if s.get("market") == "crypto" else BARS_IN)[f["frame"]]["y"] else None


def _stretch_end(s, f):
    ended = _last_stretch(s, f)
    if ended is None:
        return None
    return "now" if ended == 0 else F.iso_day(s["frames"][f["frame"]]["days"][-1 - ended])


def test(s, f):
    """True, False, or None when the stock has no data to judge by."""
    kind = f["f"]
    if kind == "metric":
        v = s.get(f["metric"])
        if v is None:
            return None
        return v > f["value"] if f["op"] == ">" else v < f["value"]
    if kind == "rsi_kept":
        tail = s["frames"][f["frame"]]["tail"] if s.get("frames") else []
        if len(tail) < f["bars"]:
            return None
        if f.get("when") == "any":
            return _last_stretch(s, f) is not None
        part = tail[-f["bars"]:]
        return min(part) > f["value"] if f["op"] == ">" else max(part) < f["value"]
    if kind == "near_record":
        r = s["frames"][f["frame"]]["record"] if s.get("frames") else None
        return None if not r else r["stage"] != "normal"
    if kind == "quarter":
        points = s.get("profit_quarters") or []
        if f["quarter"] is None:
            v = points[-1][1] if points else None
        else:
            y, m = _quarter_end(f["quarter"], f["year"] or _latest_year(f["quarter"]))
            v = next((p[1] for p in points if p[0].startswith("%d-%02d" % (y, m))), None)
        return None if v is None else (v > 0) == (f["state"] == "profit")
    if kind == "steady":
        points = _steady_values(s, f)
        if not points:
            return None
        pairs = list(zip(points, points[1:]))
        return all((b[1] > a[1]) if f["way"] == "up" else (b[1] < a[1]) for a, b in pairs)
    if kind == "verdict":
        return None if not s.get("fair_verdict") else (COIN_VERDICTS.get(s["fair_verdict"], s["fair_verdict"]) == f["value"]) != bool(f.get("not"))
    if kind == "profitable":
        v = s.get("profit_ttm")
        return None if v is None else (v > 0) == f["value"]
    if kind == "sector":
        # "Bank" is not a sector of its own in the NSE list, so go by the name.
        inside = any((n == "_bank" and s["sector"] == F.FINANCIAL and "bank" in s["name"].lower())
                     or n == s["sector"] for n in f["names"])
        return inside != f["exclude"]
    raise ValueError(kind)


def _columns(filters, coin=False):
    cols = []

    def add(key, label, unit, get):
        if key not in [c[0] for c in cols]:
            cols.append((key, label, unit, get))

    def add_now(frame):
        key = "rsi_" + frame[0]
        add(key, METRICS[key][0], "", lambda s: s.get(key))

    for f in filters:
        kind = f["f"]
        if kind == "metric":
            label, unit = _label(f["metric"], coin)
            add(f["metric"], label, unit, lambda s, k=f["metric"]: s.get(k))
        elif kind == "rsi_kept" and f.get("when") == "any":
            add("until%s%d%s%g" % (f["frame"], f["bars"], f["op"], f["value"]), "%s RSI stayed %s %g until" % (
                f["frame"].capitalize(), "above" if f["op"] == ">" else "below", f["value"]),
                "month" if f["frame"] == "monthly" else "date", lambda s, f=f: _stretch_end(s, f))
            add_now(f["frame"])
        elif kind == "rsi_kept":
            low = f["op"] == ">"
            add("kept%s%d%s" % (f["frame"], f["bars"], f["op"]), "%s %s RSI in %s" % ("Lowest" if low else "Highest", f["frame"], f["said"]), "",
                lambda s, f=f, low=low: (min if low else max)(s["frames"][f["frame"]]["tail"][-f["bars"]:], default=None))
            add_now(f["frame"])
        elif kind == "near_record":
            add_now(f["frame"])
            add("record" + f["frame"], "All-time low %s RSI" % f["frame"], "", lambda s, f=f: (s["frames"][f["frame"]]["record"] or {}).get("record"))
        elif kind == "quarter":
            if f["quarter"] is None:
                add("q_last", "Latest quarter profit", "cr", lambda s: (s["profit_quarters"][-1][1] / F.CRORE
                                                                        if s.get("profit_quarters") else None))
            else:
                y, m = _quarter_end(f["quarter"], f["year"] or _latest_year(f["quarter"]))
                add("q%d%d" % (y, m), "Q%d profit" % f["quarter"], "cr", lambda s, y=y, m=m: next(
                    (p[1] / F.CRORE for p in s.get("profit_quarters") or [] if p[0].startswith("%d-%02d" % (y, m))), None))
        elif kind == "steady":
            name = "Profit" if f["item"] == "profit" else "Sales"
            add("steady" + f["item"] + f["every"], "%s, oldest to newest" % name, "list",
                lambda s, f=f: [[p[0], p[1] / F.CRORE] for p in _steady_values(s, f) or []])
        elif kind == "verdict":
            add("upside", *_label("upside", coin), lambda s: s.get("upside"))
        elif kind == "profitable":
            add("ttm", "Profit, 12 months", "cr", lambda s: s["profit_ttm"] / F.CRORE if s.get("profit_ttm") is not None else None)
    return cols


def run(spec, stocks, coin=False):
    groups = spec["groups"]
    if not groups and not spec.get("sort"):
        return {"understood": [], "sorted_by": "", "ignored": spec.get("ignored") or [], "total": 0,
                "unknown": 0, "checked": len(stocks), "columns": [], "rows": []}
    everything = [f for g in groups for f in g]
    rows, unknown = [], 0
    for s in stocks:
        verdicts = []
        for g in groups or [[]]:
            r = [test(s, f) for f in g]
            verdicts.append(False if False in r else None if None in r else True)
        if True in verdicts:
            rows.append(s)
        elif None in verdicts:
            unknown += 1
    cols = _columns(everything, coin)
    sort = spec.get("sort")
    if sort:
        key, high = sort
        label, unit = _label(key, coin)
        if key not in [c[0] for c in cols]:
            cols.append((key, label, unit, lambda s: s.get(key)))
        have = [s for s in rows if s.get(key) is not None]
        rows = sorted(have, key=lambda s: s[key], reverse=high)
    else:
        rows.sort(key=lambda s: s.get("mcap_cr") or 0, reverse=True)
    total = len(rows)
    if spec.get("limit"):
        rows = rows[:spec["limit"]]
    shown = [c for c in cols if c[0] not in ("score", "price")][:5]
    recent_only = any(f["f"] == "rsi_kept" and f.get("when") != "any" for f in everything)
    return {
        "hint": "To include %s whose RSI did this earlier in the year, ask for “any 3 months”, or whatever period you want." % ("coins" if coin else "stocks")
        if recent_only and not rows else None,
        "understood": [[describe(f, coin) for f in g] for g in groups],
        "sorted_by": ("%s, %s first" % (_label(sort[0], coin)[0], "highest" if sort[1] else "lowest")) if sort
        else "Biggest %s first" % ("coins" if coin else "companies"),
        "ignored": spec.get("ignored") or [], "total": total, "unknown": unknown, "checked": len(stocks),
        "columns": [{"key": c[0], "label": c[1], "unit": c[2]} for c in shown],
        "rows": [{"symbol": s["symbol"], "code": s["code"], "name": s["name"], "sector": s["sector"], "link": s.get("link"),
                  "price": s["price"], "score": s.get("score"), "values": [c[3](s) for c in shown]} for s in rows],
    }


def validate(spec, coin=False):
    """Keeps only filters this file can run. Used on filters written by an AI model."""
    groups = []
    for g in spec.get("groups") or []:
        good = []
        for f in g if isinstance(g, list) else []:
            try:
                f = dict(f)
                f.setdefault("note", "")
                if f["f"] == "metric":
                    f["value"] = float(f["value"])
                    if f["op"] not in "<>":
                        continue
                elif f["f"] == "rsi_kept":
                    count = max(1, min(6000, int(f["count"])))
                    f["bars"], f["said"], f["note"] = _span_bars(str(count), str(f["unit"]), f["frame"], COIN_BARS_IN if coin else BARS_IN)
                    f["value"] = float(f["value"])
                    f["when"] = "any" if f.get("when") == "any" else "now"
                if f["f"] in ("rsi_kept", "near_record") and f["frame"] not in config.FRAMES:
                    continue
                if coin and (f["f"] not in ("metric", "rsi_kept", "near_record", "verdict") or f.get("metric", "price") not in COIN_METRICS):
                    continue
                describe(f)
                test({"sector": "", "name": ""}, f)
                good.append(f)
            except (KeyError, TypeError, ValueError, IndexError):
                continue
        if good:
            groups.append(good)
    sort = spec.get("sort")
    if not (isinstance(sort, list) and len(sort) == 2 and sort[0] in METRICS):
        sort = None
    limit = spec.get("limit")
    return {"groups": groups, "sort": sort, "limit": limit if isinstance(limit, int) and limit > 0 else None,
            "ignored": [str(w) for w in spec.get("ignored") or []]}
