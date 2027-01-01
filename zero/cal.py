"""Naptár-kezelés. Két módon foglal, mindkettő működik:

1. Google Naptár: egyszeri összekötés (OAuth), utána Zero ütközést ellenőriz és eseményt hoz létre, a résztvevő meghívót kap.
2. Meghívó emailben (.ics): bármelyik naptár (Google, Outlook, Apple) elfogadja. Ez akkor megy, ha a Google nincs összekötve.

Mindkettő csak engedélykérés jóváhagyása után fut (approvals, 'calendar.book'). A Google-kulcsok csak a helyi data mappában vannak, a felületre nem kerülnek ki.
"""
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import beallitas, approvals, config, events, mailer, meetings
from .store import Store

_S = Store("calendar.json", {"google": {}, "minutes": 30, "from": "09:00", "to": "17:00", "tz": "Europe/Budapest"})
_PENDING = {}
SCOPE = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/calendar.readonly"
REDIRECT = f"http://127.0.0.1:{config.PORT}/oauth/google/callback"
_TOKEN = {"v": "", "exp": 0}


def public():
    d = _S.load()
    g = d["google"]
    return {"minutes": d["minutes"], "from": d["from"], "to": d["to"], "redirect": REDIRECT,
            "google": {"has_client": bool(g.get("client_id") and g.get("client_secret")), "connected": bool(g.get("refresh_token")), "email": g.get("email", ""),
                       "client_id_hint": (g.get("client_id", "")[:12] + "…") if g.get("client_id") else ""}}


def save_client(client_id, client_secret):
    cid, sec = str(client_id or "").strip(), str(client_secret or "").strip()
    if not cid.endswith(".apps.googleusercontent.com") or len(sec) < 10:
        return {"ok": False, "msg": "Az ügyfél-azonosító '.apps.googleusercontent.com'-ra végződik, a titok legalább 10 karakter."}
    _S.update(lambda d: d["google"].update(client_id=cid, client_secret=sec, refresh_token="", email=""))
    return {"ok": True}


def save_defaults(minutes, frm, to):
    import re
    if not (isinstance(minutes, int) and 10 <= minutes <= 240) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(frm)) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(to)) or frm >= to:
        return {"ok": False, "msg": "A hossz 10 és 240 perc között legyen, az idősáv 'ÓÓ:PP' formában, és a kezdet előbb legyen a végnél."}
    _S.update(lambda d: d.update(minutes=minutes, **{"from": frm, "to": to}))
    return {"ok": True}


def auth_url():
    g = _S.load()["google"]
    if not (g.get("client_id") and g.get("client_secret")):
        return None
    st = secrets.token_urlsafe(24)
    _PENDING[st] = time.time() + 600
    q = urllib.parse.urlencode({"client_id": g["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPE, "access_type": "offline",
                                "prompt": "consent", "state": st})
    return "https://accounts.google.com/o/oauth2/v2/auth?" + q


def _post_form(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def finish_auth(code, state):
    """A Google visszairányítása után: a kódot tokenre cseréli. Vissza: (ok, üzenet)."""
    exp = _PENDING.pop(state, 0)
    if not exp or exp < time.time():
        return False, "A bejelentkezés lejárt vagy érvénytelen, indítsa újra."
    g = _S.load()["google"]
    try:
        t = _post_form("https://oauth2.googleapis.com/token", {"code": code, "client_id": g["client_id"], "client_secret": g["client_secret"], "redirect_uri": REDIRECT, "grant_type": "authorization_code"})
    except (urllib.error.URLError, OSError, ValueError):
        return False, "A Google nem fogadta el a kódot. Ellenőrizze az ügyfél-azonosítót és a titkot."
    if not t.get("refresh_token"):
        return False, "A Google nem adott tartós hozzáférést. Távolítsa el a hozzáférést a Google-fiókjában, és kapcsolja össze újra."
    _TOKEN.update(v=t.get("access_token", ""), exp=time.time() + int(t.get("expires_in", 3000)) - 60)
    email = ""
    try:
        email = _api("GET", "https://www.googleapis.com/calendar/v3/calendars/primary").get("id", "")
    except Exception:
        pass
    _S.update(lambda d: d["google"].update(refresh_token=t["refresh_token"], email=email, connected=time.time()))
    events.emit("info", "A Google Naptár összekötve.", agent="meeting")
    return True, "Összekötve."


def disconnect():
    _S.update(lambda d: d["google"].update(refresh_token="", email=""))
    _TOKEN.update(v="", exp=0)
    return {"ok": True}


def _access():
    g = _S.load()["google"]
    if not g.get("refresh_token"):
        raise RuntimeError("nincs összekötve")
    if _TOKEN["v"] and _TOKEN["exp"] > time.time():
        return _TOKEN["v"]
    t = _post_form("https://oauth2.googleapis.com/token", {"client_id": g["client_id"], "client_secret": g["client_secret"], "refresh_token": g["refresh_token"], "grant_type": "refresh_token"})
    _TOKEN.update(v=t["access_token"], exp=time.time() + int(t.get("expires_in", 3000)) - 60)
    return _TOKEN["v"]


def _api(method, url, body=None):
    if not url.startswith("https://www.googleapis.com/"):
        raise ValueError("nem engedélyezett cím")
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Authorization": "Bearer " + _access(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode() or "{}")


def busy(start, end):
    """A [start, end) idősávban foglalt-e a tulajdonos naptára. Google nélkül: None (nem tudjuk)."""
    if not public()["google"]["connected"]:
        return None
    tz = _S.load()["tz"]
    r = _api("POST", "https://www.googleapis.com/calendar/v3/freeBusy", {"timeMin": _rfc(start), "timeMax": _rfc(end), "timeZone": tz, "items": [{"id": "primary"}]})
    return bool(r.get("calendars", {}).get("primary", {}).get("busy"))


def _offset(dt):
    return meetings._local_offset_hours(dt)


def _rfc(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:00") + f"+0{_offset(dt)}:00"


def within_hours(dt):
    d = _S.load()
    t = dt.strftime("%H:%M")
    return dt.weekday() < 5 and d["from"] <= t < d["to"]


def free_slots(after=None, n=3):
    """A következő n szabad időpont a beállított idősávban (Google-ütközés ellenőrzéssel, ha összekötött)."""
    d = _S.load()
    now = after or (datetime.now() + timedelta(hours=2))
    out, day = [], now.replace(minute=0, second=0, microsecond=0)
    for _ in range(14 * 24):
        day += timedelta(hours=1)
        if day < now or not within_hours(day) or (day + timedelta(minutes=d["minutes"])).strftime("%H:%M") > d["to"]:
            continue
        try:
            b = busy(day, day + timedelta(minutes=d["minutes"]))
        except Exception:
            b = None
        if b:
            continue
        out.append(day)
        if len(out) >= n:
            break
    return out


def _own(prefix=""):
    name = str(beallitas.load()["ceg"]).strip()
    return prefix + name if name else ""


def _invite_ics(company, start, minutes, attendee, organizer, notes, uid):
    off = _offset(start)
    s = (start - timedelta(hours=off)).replace(tzinfo=timezone.utc)
    e = s + timedelta(minutes=minutes)
    esc = lambda t: str(t).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Zero Asszisztens//HU\r\nMETHOD:REQUEST\r\nBEGIN:VEVENT\r\n"
            f"UID:{uid}@zero-asszisztens\r\nDTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}\r\n"
            f"DTSTART:{s.strftime('%Y%m%dT%H%M%SZ')}\r\nDTEND:{e.strftime('%Y%m%dT%H%M%SZ')}\r\nSUMMARY:{esc('Meeting: ' + company + _own(' és '))}\r\n"
            f"ORGANIZER;CN={_own() or 'Zero'}:mailto:{organizer}\r\nATTENDEE;ROLE=REQ-PARTICIPANT;RSVP=TRUE:mailto:{attendee}\r\nDESCRIPTION:{esc(notes or '')}\r\n"
            "STATUS:CONFIRMED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")


def book(p):
    """Végrehajtó (jóváhagyás után). p: {company, email, when (ts), minutes, notes, contact, meeting_id}. Vissza: {"ok", "msg"}."""
    company, email = str(p.get("company", "")).strip(), str(p.get("email", "")).strip()
    try:
        start = datetime.fromtimestamp(float(p["when"]))
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "msg": "Hiányzik az időpont."}
    minutes = int(p.get("minutes") or _S.load()["minutes"])
    if start < datetime.now():
        return {"ok": False, "msg": "Ez az időpont már elmúlt."}
    end = start + timedelta(minutes=minutes)
    g = public()["google"]
    where = ""
    if g["connected"]:
        try:
            if busy(start, end):
                alt = ", ".join(s.strftime("%m.%d. %H:%M") for s in free_slots(start, 3))
                return {"ok": False, "msg": f"Ebben az időpontban már van foglalás a naptárban. Szabad időpontok: {alt or 'nincs a közeljövőben'}."}
            ev = {"summary": f"Meeting: {company}{_own(' és ')}", "description": str(p.get("notes", ""))[:1000],
                  "start": {"dateTime": _rfc(start), "timeZone": _S.load()["tz"]}, "end": {"dateTime": _rfc(end), "timeZone": _S.load()["tz"]}}
            if email:
                ev["attendees"] = [{"email": email}]
            _api("POST", "https://www.googleapis.com/calendar/v3/calendars/primary/events?sendUpdates=all", ev)
            where = "a Google Naptárba" + (f", a meghívó ment: {email}" if email else "")
        except (urllib.error.URLError, OSError, ValueError, RuntimeError, KeyError):
            return {"ok": False, "msg": "A Google Naptár most nem fogadta el a foglalást. Próbálja újra, vagy ellenőrizze az összekötést az Integrációknál."}
    elif email:
        r = mailer.send_invite(email, f"Meeting: {company}{_own(' és ')}, {start.strftime('%Y.%m.%d. %H:%M')}",
                               f"Tisztelt {p.get('contact') or 'Partnerünk'}!\n\nMeghívom egy rövid beszélgetésre: {start.strftime('%Y.%m.%d. %H:%M')}-kor, {minutes} percre. "
                               "A mellékelt naptár-meghívót elfogadva az időpont bekerül a naptárába.\n\nÜdvözlettel",
                               lambda org: _invite_ics(company, start, minutes, email, org, p.get("notes", ""), str(p.get("meeting_id") or int(time.time()))))
        if not r["ok"]:
            return r
        where = f"meghívóval emailben ({email})"
    else:
        where = "a Zero naptárába (nincs megadva email, és a Google nincs összekötve)"
    mid = p.get("meeting_id")
    if mid:
        meetings.update(mid, status="booked", when=start.timestamp())
    else:
        meetings.add(company, p.get("contact", ""), email, start, p.get("notes", ""))
    return {"ok": True, "msg": f"Lefoglaltam: {company}, {start.strftime('%m.%d. %H:%M')}, {where}."}


approvals.register("calendar.book", book)


def request_booking(company, when, email="", contact="", notes="", agent="meeting", meeting_id=None):
    """Foglalás engedélykéréssel. Vissza: az approvals.submit eredménye."""
    minutes = _S.load()["minutes"]
    return approvals.submit("calendar.book", agent, f"Meeting: {company}, {when.strftime('%m.%d. %H:%M')}",
                            f"{company}, {when.strftime('%Y.%m.%d. %H:%M')}, {minutes} perc" + (f", meghívó: {email}" if email else ", meghívó nélkül"),
                            {"company": company, "email": email, "contact": contact, "notes": notes, "when": when.timestamp(), "minutes": minutes, "meeting_id": meeting_id}, "calendar.book")
