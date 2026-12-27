"""Recent headlines for one company from Google News' free feed, sorted into good, bad and neutral."""
import re
import time
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import requests

from . import ai, config, db

MAX_AGE = 3 * 3600
DAYS = 30

GOOD = re.compile(r"\b(?:profit (?:rises|jumps|surges|up|grows|soars|doubles|climbs)|(?:rises?|jumps?|surges?|soars?|rall(?:y|ies)|gains?|"
                  r"zooms?|climbs?|spikes?)\b|upgrad\w+|beats?|record (?:high|profit|sales|revenue)|bags?|wins?|won|secures?|order win|"
                  r"outperform\w*|buy (?:rating|call)|raises? target|target (?:raised|hiked)|strong|robust|expan\w+|approv\w+|"
                  r"partnership|dividend|bonus issue|buyback|turnaround|52-week high|all-time high|doubles?|multibagger|inflows?)\b", re.I)
BAD = re.compile(r"\b(?:profit (?:falls|drops|declines|down|slips|slumps|plunges)|(?:falls?|drops?|declines?|slips?|slumps?|plunges?|tumbles?|"
                 r"crash\w*|sinks?|tanks?|slides?|cracks?|dips?)\b|downgrad\w+|miss(?:es|ed)?|loss(?:es)?|fraud|probe|raids?|penalty|fined?|"
                 r"lawsuit|default\w*|sell (?:rating|call)|cuts? target|target cut|weak|warn\w*|resign\w*|quits|strike|recall\w*|ban(?:ned)?|"
                 r"debt (?:woes|concern)|underperform\w*|52-week low|layoffs?|hack(?:ed|s)?|exploit(?:ed|s)?|delist\w*|outflows?|insolvency|scam|tax (?:demand|notice)|show[- ]cause)\b", re.I)


def tone(title):
    good, bad = len(GOOD.findall(title)), len(BAD.findall(title))
    return "good" if good > bad else "bad" if bad > good else "neutral"


# Quote pages and list articles that say nothing about the company's fortunes.
NOISE = re.compile(r"share price (?:today|live|history|target)|stock price,|price, news|live (?:updates|chart)|stock analysis$|"
                   r"share price$|stocks? (?:to watch|in news|to buy)|shares? .{0,40}(?:rises?|falls?|declines?|gains?|up|down) "
                   r"(?:by )?[0-2](?:\.\d+)?%", re.I)


def about(title, name, code):
    """Is this headline about the company or coin itself?"""
    if code.endswith("-USD"):  # many coins are named after ordinary words, so capitals must match
        return bool(re.search(r"(?<![\w-])(?:%s%s)(?![\w-])" % (
            re.escape(name), "|" + re.escape(code[:-4]) if len(code) > 6 else ""), title))
    t = title.lower()
    first = name.lower().split()
    short = " ".join(first[:2]) if len(first) > 1 else first[0]
    return code.lower() in re.findall(r"[a-z0-9&-]+", t) or short in t


def parse_feed(xml, now=None, name=None, code=None):
    now = now or time.time()
    out, seen = [], set()
    for item in ElementTree.fromstring(xml).iter("item"):
        source = item.findtext("source") or ""
        title = (item.findtext("title") or "").strip()
        if source and title.endswith(" - " + source):
            title = title[:-len(source) - 3]
        link = item.findtext("link") or ""
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            continue
        key = re.sub(r"\W+", "", title.lower())[:60]
        if not title or key in seen or now - when > DAYS * 86400 or not link.startswith("https://"):
            continue
        if NOISE.search(title) or (name and not about(title, name, code)):
            continue
        seen.add(key)
        out.append({"title": title, "source": source, "link": link, "when": when, "tone": tone(title)})
    out.sort(key=lambda n: -n["when"])
    return out[:25]


def judge(items):
    good, bad = (sum(n["tone"] == t for n in items) for t in ("good", "bad"))
    # A few neutral votes are mixed in so one or two headlines cannot swing the score.
    return {"count": len(items), "good": good, "bad": bad,
            "score": round(50 + 50 * (good - bad) / (good + bad + 4)), "items": items}


def fetch(symbol, name):
    name = re.sub(r"\s*[(\[].*", "", name) or name  # such as "Gram (prev. Toncoin)"
    coin = config.market_of(symbol).key == "crypto"
    cached = db.get("news", symbol, MAX_AGE)
    if cached:
        return cached
    try:
        r = requests.get("https://news.google.com/rss/search", timeout=15, params={
            "q": '"%s" %s when:%dd' % (name, "crypto" if coin else "share", DAYS), "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
        r.raise_for_status()
        items = parse_feed(r.content, name=name, code=symbol if coin else symbol.split(".")[0])
    except (requests.RequestException, ElementTree.ParseError):
        return {"count": 0, "good": 0, "bad": 0, "score": None, "items": [], "failed": True}
    judged = judge(items)
    if items and ai.ready():
        tones = ai.headline_tones(name, [n["title"] for n in items])
        if tones:
            for n, t in zip(items, tones):
                n["tone"] = t
            judged = judge(items)
            judged["by_ai"] = True
    db.put("news", symbol, judged)
    return judged
