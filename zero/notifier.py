"""Telegram-értesítések a tulajdonosnak: engedélykérés, új jegyzet-javaslat, jelentés. A meglévő Telegram-bot adatait az Ügynök-térből olvassa (ertesites.json),
ezért nem kell új botot létrehozni. A bot fogadását (a tulajdonos üzenetei) továbbra is az AGY 2 intézi: két program nem figyelheti ugyanazt a botot.

Biztonság: a token és a chat azonosító soha nem megy ki a felületre, a küldött szöveg tisztított (nincs API-útvonal, JSON, fájlútvonal).
"""
import json
import time
import urllib.parse
import urllib.request

from . import config, events
from .store import Store

_S = Store("notifier.json", {"enabled": True, "events": {"approval": True, "note": False, "report": False}})
_RECENT = {}


def _quiet_once():
    """A tulajdonos: új lead-találatról és ötlet-jegyzetről NE menjen Telegram (spam). Egyszeri átállítás: a jegyzet-értesítés kikapcsolva."""
    def fn(d):
        if not d.get("quiet_v1"):
            d["events"]["note"] = False
            d["quiet_v1"] = True
    _S.update(fn)


_quiet_once()
EVENTS = {"approval": "Engedélykérések", "note": "Új jegyzet-javaslatok", "report": "Napi összefoglaló"}


def _engine_cfg():
    try:
        d = json.loads(config.TELEGRAM_FILE.read_text(encoding="utf-8"))
        return {"token": str(d.get("token") or ""), "chat": str(d.get("chat_id") or ""), "engine_enabled": bool(d.get("enabled"))}
    except (OSError, ValueError):
        return {"token": "", "chat": "", "engine_enabled": False}


def public():
    c, d = _engine_cfg(), _S.load()
    return {"configured": bool(c["token"] and c["chat"]), "enabled": d["enabled"], "events": d["events"], "labels": EVENTS}


def configure(enabled=None, events_map=None):
    def fn(d):
        if enabled is not None:
            d["enabled"] = bool(enabled)
        for k, v in (events_map or {}).items():
            if k in EVENTS:
                d["events"][k] = bool(v)
    _S.update(fn)
    return {"ok": True}


def _post(token, chat, text):
    from . import leakguard
    text = leakguard.polish(text)
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:3500], "disable_web_page_preview": "true"}).encode()
    with urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data), timeout=12) as r:
        return bool(json.loads(r.read().decode()).get("ok"))


def send(event, text, force=False):
    """Üzenet Telegramra. Vissza: True, ha elment. Kikapcsolt eseményt, ismétlést (90 mp) és óránként 6-nál több üzenetet eseményenként eldob."""
    d, c = _S.load(), _engine_cfg()
    if not force and (not d["enabled"] or not d["events"].get(event)):
        return False
    if not (c["token"] and c["chat"]):
        return False
    text = events.scrub(text)
    now = time.time()
    key = (event, text[:80])
    recent = [t for t in _RECENT.get(event, []) if now - t < 3600]
    if not force and (now - _RECENT.get(key, 0) < 90 or len(recent) >= 6):
        return False
    _RECENT[key] = now
    _RECENT[event] = recent + [now]
    try:
        return _post(c["token"], c["chat"], "Zero: " + text)
    except Exception:
        return False


_ONCE = Store("tg_once.json", {"day": "", "keys": []})


def once_today(key):
    """True, ha ez a kulcs ma még nem ment Telegramra (naponta egyszer). A nap váltásakor a lista kiürül."""
    day = time.strftime("%Y-%m-%d")
    holder = {"first": False}

    def fn(d):
        if d.get("day") != day:
            d["day"], d["keys"] = day, []
        if key not in d["keys"]:
            d["keys"].append(key)
            holder["first"] = True
    _ONCE.update(fn)
    return holder["first"]


def say(text):
    """Közvetlen, fontos üzenet a tulajdonosnak (keresés indult/leállt, offline agent). Ugyanaz a szöveg 10 percen belül csak egyszer megy."""
    c = _engine_cfg()
    if not (c["token"] and c["chat"]):
        return False
    now = time.time()
    key = ("say", text[:80])
    if now - _RECENT.get(key, 0) < 600:
        return False
    _RECENT[key] = now
    try:
        return _post(c["token"], c["chat"], events.scrub(text))
    except Exception:
        return False


def send_approval(req):
    """Engedélykérés Telegramra, két gombbal (Jóváhagyom, Elutasítom). A gombnyomást a Zero Telegram-kezelője fogadja (host._tg_button)."""
    c = _engine_cfg()
    if not (c["token"] and c["chat"]):                       # engedélyre váró dologról AZONNAL Telegram, nincs külön kapcsoló
        return False
    text = events.scrub(f"Engedélyt kér: {req['title']}\n{req.get('label', '')}\n\n{req.get('detail', '')[:700]}")
    markup = json.dumps({"inline_keyboard": [[{"text": "Jóváhagyom", "callback_data": f"zap:{req['id']}:ok"}, {"text": "Elutasítom", "callback_data": f"zap:{req['id']}:no"}]]}, ensure_ascii=False)
    data = urllib.parse.urlencode({"chat_id": c["chat"], "text": "Zero: " + text[:3500], "reply_markup": markup, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{c['token']}/sendMessage", data=data), timeout=12) as r:
            return bool(json.loads(r.read().decode()).get("ok"))
    except Exception:
        return False


def send_buttons(text, rows):
    """Üzenet Telegramra inline gombokkal. rows: [[(felirat, callback_data), ...], ...]. Vissza: elment-e."""
    c = _engine_cfg()
    if not (c["token"] and c["chat"]):
        return False
    markup = json.dumps({"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}, ensure_ascii=False)
    data = urllib.parse.urlencode({"chat_id": c["chat"], "text": "Zero: " + events.scrub(text)[:3500], "reply_markup": markup, "disable_web_page_preview": "true"}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{c['token']}/sendMessage", data=data), timeout=12) as r:
            return bool(json.loads(r.read().decode()).get("ok"))
    except Exception:
        return False


def test():
    c = _engine_cfg()
    if not (c["token"] and c["chat"]):
        return {"ok": False, "msg": "A Telegram-bot adatai nem találhatók."}
    ok = send("approval", "Teszt: az értesítések működnek.", force=True)
    return {"ok": ok, "msg": "A teszt üzenet elment." if ok else "A Telegram nem fogadta el az üzenetet."}
