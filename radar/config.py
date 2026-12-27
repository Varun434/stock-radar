"""Settings that define the market and how things are measured."""
import os
from collections import namedtuple
from datetime import timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("RADAR_DATA", HERE.parent / "my-data"))
DB_PATH = DATA_DIR / "radar.sqlite"
UNIVERSE_CSV = HERE / "data" / "nifty500.csv"
GROWW_PAGES = HERE / "data" / "groww.json"  # NSE code to Groww's page name, from groww.in/indices/nifty-500
STATIC_DIR = HERE / "static"

# To follow another market, replace the CSV and these values.
SYMBOL_SUFFIX = ".NS"
CURRENCY = "INR"
MARKET_TZ = timezone(timedelta(hours=5, minutes=30))
MARKET_OPEN = (9, 15)
MARKET_CLOSE = (15, 30)
FISCAL_YEAR_START_MONTH = 4  # April to March

RSI_PERIOD = 14  # days, weeks or months
# Every number counts bars, which are days, weeks or months. The first RSI values after a listing swing
# wildly, so those in the warm-up never count as records. "settled" is how many are needed after that
# before a lowest value means anything. "after" is how far 1, 3, 6 and 12 months are.
Frame = namedtuple("Frame", "bar warmup settled spacing lookback longest_gap after")
FRAMES = {
    "daily": Frame("trading day", 100, 150, 30, 20, 15, (21, 63, 126, 252)),
    "weekly": Frame("week", 50, 52, 13, 4, 21, (4, 13, 26, 52)),
    "monthly": Frame("month", 24, 12, 12, 1, 45, (1, 3, 6, 12)),
}
MAIN_FRAME = "monthly"  # used until another is picked, and always for the score

# The two sides of the switch at the top of the dashboard. `days` is how many daily prices make a week,
# month, quarter, half year and year. `index` is what dummy trades are compared with.
Market = namedtuple("Market", "key sign one many days index index_name")
MARKETS = {
    "stocks": Market("stocks", "₹", "stock", "stocks", (5, 21, 63, 126, 252), "^CRSLDX", "Nifty 500"),
    "crypto": Market("crypto", "$", "coin", "coins", (7, 30, 91, 182, 365), "BTC-USD", "Bitcoin"),
}


def market_of(symbol):
    return MARKETS["crypto" if symbol.endswith("-USD") else "stocks"]


def money(v, market):
    """A price in words, with enough decimals for coins that cost a fraction of a cent."""
    if abs(v) >= 1 or not v or market.key == "stocks":
        return "%s%s" % (market.sign, "{:,.2f}".format(v))
    return "%s%s" % (market.sign, ("%.12f" % float("%.4g" % v)).rstrip("0").rstrip("."))


def big_money(v, market):
    for size, name in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if v >= size:
            return "%s%.3g %s" % (market.sign, v / size, name)
    return "%s%s" % (market.sign, "{:,.0f}".format(v))

PORT = int(os.environ.get("RADAR_PORT", "8787"))

DEFAULT_SETTINGS = {
    "telegram_token": "",
    "telegram_chat_id": "",
    "telegram_name": "",
    "alerts_on": True,
    "near_points": 3.0,      # alert when RSI is this close to its record low
    "alert_frames": [MAIN_FRAME],
    "scan_minutes": 15,
    "gemini_key": "",
    "buy_amount": 10000,     # rupees one click on Buy spends on a dummy trade
}
# These can differ between stocks and crypto. The rest are shared.
OWN_SETTINGS = ("alerts_on", "near_points", "alert_frames", "scan_minutes", "buy_amount")
CRYPTO_SETTINGS = {"buy_amount": 100}  # dollars
