"""Telegram bot messages. Free, and set up from the Alerts page."""
import requests

API = "https://api.telegram.org/bot%s/%s"


class TelegramError(Exception):
    """The message is written for the person using the app."""


def _call(token, method, payload=None):
    try:
        r = requests.post(API % (token, method), json=payload or {}, timeout=20)
        data = r.json()
    except (requests.RequestException, ValueError):
        # The exception text would contain the token, so it is not passed on.
        raise TelegramError("Telegram could not be reached. Check the internet connection.") from None
    if not data.get("ok"):
        code, text = data.get("error_code"), data.get("description", "")
        if code in (401, 404):
            raise TelegramError("Telegram does not recognise this bot token. Copy it again from BotFather.")
        if code == 403:
            raise TelegramError("The bot is blocked. Open its chat in Telegram and press Start.")
        raise TelegramError("Telegram said: " + text)
    return data["result"]


def connect(token):
    """Finds who pressed Start. Returns (bot username, chat id, person's name), chat id None if nobody has."""
    bot = _call(token, "getMe")["username"]
    updates = _call(token, "getUpdates", {"allowed_updates": ["message"]})
    for u in reversed(updates):
        chat = (u.get("message") or {}).get("chat") or {}
        if chat.get("type") == "private":
            return bot, str(chat["id"]), chat.get("first_name") or chat.get("username") or "you"
    return bot, None, None


def send(token, chat_id, text):
    _call(token, "sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                 "disable_web_page_preview": True})
