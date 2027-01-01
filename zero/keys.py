"""API-kulcsok kezelése a dashboardról, mint az Ügynök-térben: állapot (az utolsó 4 karakterrel), kulcs cseréje ellenőrzéssel.
A teljes kulcs SOHA nem megy ki a felületre, és nem kerül naplóba. Rossz kulcsot nem ment el: mentés előtt kipróbálja a szolgáltatónál.
A Claude- és BetterContact-kulcsot a beágyazott motor tárolja (ugyanaz a hely, amit az Ügynök-tér használt), a Telegram-token a Zero Telegram-beállításában van."""
import json
import re
import urllib.error
import urllib.request

from . import cal, events, host

TG_TOKEN = re.compile(r"^\d{6,12}:[A-Za-z0-9_\-]{30,60}$")


def _E():
    return host.E


def _tail(v):
    v = str(v or "")
    return v[-4:] if len(v) >= 8 else ""


def status():
    """Minden kulcs állapota. Vissza: {items: [{id, name, ok, text, tail, ...}]}. A kulcsok értéke nincs benne."""
    E = _E()
    items = []
    if E is not None:
        try:
            mon = E.monitor()
        except Exception:
            mon = {}
        for key, name, note in (("anthropic", "Claude (Anthropic) API-kulcs", "Az AGY élő funkcióihoz (API-hívás). A levélírás és a javítás a Claude-sessionben megy, nem fogyaszt API-kreditet."),
                                ("bettercontact", "BetterContact API-kulcs", "Email-cím keresés lead-ekhez. Egy keresés kreditet fogyaszt.")):
            m = mon.get(key) or {}
            row = {"id": key, "name": name, "note": note, "ok": m.get("ok"), "text": str(m.get("text") or "ellenőrzés…"), "tail": m.get("key_tail", "")}
            if key == "anthropic":
                row["model"] = m.get("model_full") or m.get("model") or ""
            if key == "bettercontact" and m.get("balance") is not None:
                row["balance"] = m.get("balance")
            items.append(row)
        mb = mon.get("mailbox") or {}
        items.append({"id": "mailbox", "name": "Levelezés (SMTP/IMAP)", "note": "A postafiók jelszavát a motor adatbázisa tárolja, itt csak az állapota látszik.",
                      "ok": mb.get("ok"), "text": str(mb.get("text") or ""), "tail": "", "address": mb.get("address", ""), "readonly": True})
    tg =E.notify.public() if E is not None and hasattr(E, "notify") else {}
    items.append({"id": "telegram", "name": "Telegram-bot token", "note": "A bot, amin Zero Önnel beszél. Csere előtt a Telegram megerősíti a tokent.",
                  "ok": bool(tg.get("token_set")), "text": "beállítva" if tg.get("token_set") else "nincs token", "tail": tg.get("token_tail", ""), "chat_id": tg.get("chat_id", "")})
    g = cal.public()["google"]
    items.append({"id": "google", "name": "Google Naptár (OAuth-ügyfél)", "note": "Az Integrációknál állítható és kapcsolható össze.", "ok": g["connected"],
                  "text": "összekötve" if g["connected"] else ("kulcs megvan, nincs összekötve" if g["has_client"] else "nincs megadva"), "tail": g["client_id_hint"], "readonly": True})
    return {"items": items}


def _check_telegram(token):
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=12) as r:
            d = json.loads(r.read().decode("utf-8"))
        return bool(d.get("ok")), (d.get("result") or {}).get("username", "")
    except urllib.error.HTTPError:
        return False, ""
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return None, ""


def change(which, key, model="", chat_id=""):
    """Kulcs cseréje. Vissza: {ok, msg}. Mentés előtt a szolgáltatónál kipróbálja; hiba esetén a régi marad."""
    E = _E()
    which, key = str(which or ""), str(key or "").strip()
    if E is None:
        return {"ok": False, "msg": "Az AGY motorja nem fut, ezért a kulcsot most nem tudom cserélni."}
    if which in ("anthropic", "bettercontact"):
        r = E.change_key(which, key, model)
        if r.get("ok"):
            events.emit("info", "API-kulcs módosítva: " + ("Claude" if which == "anthropic" else "BetterContact"), agent="zero")
        return r
    if which == "telegram":
        if not TG_TOKEN.match(key):
            return {"ok": False, "msg": "A token formátuma nem jó. A BotFatherben kapott token így néz ki: 123456789:ABC... (kettősponttal)."}
        ok, name = _check_telegram(key)
        if ok is False:
            return {"ok": False, "msg": "Nem mentettem el: a Telegram nem fogadta el ezt a tokent."}
        if ok is None:
            return {"ok": False, "msg": "Nem mentettem el: a Telegram most nem érhető el, a tokent nem tudtam ellenőrizni. Próbálja újra."}
        cur = E.notify.load()
        E.notify.save(cur["enabled"], key, str(chat_id or "").strip() or cur["chat_id"])
        events.emit("info", f"A Telegram-bot tokenje módosítva ({name}).", agent="zero")
        return {"ok": True, "msg": f"Elmentve. A bot: @{name}. Ha új botot használ, írjon neki egyet, hogy a chat azonosító rendben legyen."}
    return {"ok": False, "msg": "Ezt a kulcsot itt nem lehet cserélni."}
