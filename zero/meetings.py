"""Meeting-kérések és foglalások: rögzítés, időpont-javaslat, naptár-fájl (.ics). Időzóna: Europe/Budapest (CET/CEST), az .ics UTC-ben megy."""
import re
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone

from . import events
from .store import Store

_S = Store("meetings.json", {"items": {}})
STATUS = {"requested": "Kérés", "proposed": "Javasolva", "booked": "Lefoglalva", "done": "Megtartva", "canceled": "Lemondva"}
_DAYS = {"hetfo": 0, "kedd": 1, "szerda": 2, "csutortok": 3, "pentek": 4, "szombat": 5, "vasarnap": 6}


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def _local_offset_hours(dt):
    """Budapest: CEST (UTC+2) március utolsó vasárnapjától október utolsó vasárnapjáig, egyébként CET (UTC+1)."""
    def last_sunday(y, m):
        d = datetime(y, m + 1, 1) - timedelta(days=1) if m < 12 else datetime(y, 12, 31)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    y = dt.year
    start = last_sunday(y, 3).replace(hour=1)
    end = last_sunday(y, 10).replace(hour=1)
    return 2 if start <= dt.replace(tzinfo=None) < end else 1


def parse_when(text, now=None):
    """Szövegből időpont (helyi idő, naive datetime) vagy None. Értett: 2026-11-20 10:00, ma/holnap/holnapután, hétfő..vasárnap, 10:00 / 10 óra / 14h."""
    t = _n(text)
    now = now or datetime.now()
    day = None
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", t)
    if m:
        try:
            day = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    elif "holnapután" in text.lower() or "holnaputan" in t:
        day = now + timedelta(days=2)
    elif "holnap" in t:
        day = now + timedelta(days=1)
    elif re.search(r"\bma\b", t):
        day = now
    else:
        for name, wd in _DAYS.items():
            if name in t:
                delta = (wd - now.weekday()) % 7 or 7
                day = now + timedelta(days=delta)
                break
    if day is None:
        return None
    hm = re.search(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b", t) or re.search(r"\b([01]?\d|2[0-3])\s*(?:ora|h)\b", t)
    hour, minute = (int(hm.group(1)), int(hm.group(2)) if hm.lastindex and hm.lastindex >= 2 else 0) if hm else (10, 0)
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0)


def propose_slots(now=None, n=3):
    """Az első n munkanapi szabad időpont-javaslat (10:00 és 14:00, a következő munkanapoktól)."""
    now = now or datetime.now()
    out, d = [], now + timedelta(days=1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.replace(hour=10 if len(out) % 2 == 0 else 14, minute=0, second=0, microsecond=0))
        d += timedelta(days=1)
    return out


def add(company, contact="", email="", when=None, notes="", lead_id="", status=None):
    company = str(company or "").strip()[:120]
    if not company:
        return {"ok": False, "msg": "A cég neve kell a meetinghez."}
    if when is not None and when < datetime.now() - timedelta(minutes=5):
        return {"ok": False, "msg": "Ez az időpont már elmúlt."}
    mid = uuid.uuid4().hex[:10]
    st = status or ("booked" if when else "requested")
    if st == "proposed" and not when:
        st = "requested"
    slots = [] if when else [s.timestamp() for s in propose_slots()]
    rec = {"id": mid, "company": company, "contact": str(contact)[:80], "email": str(email)[:120], "when": when.timestamp() if when else None,
           "slots": slots, "status": st, "notes": str(notes)[:500], "lead_id": lead_id, "created": time.time(), "updated": time.time()}
    _S.update(lambda d: d["items"].__setitem__(mid, rec))
    txt = f"Meeting: {company}, " + (datetime.fromtimestamp(rec["when"]).strftime("%m.%d. %H:%M") if when else "időpontot javasolok")
    events.emit("meeting", txt, agent="meeting")
    return {"ok": True, "meeting": rec}


def update(mid, **f):
    holder = {}

    def fn(d):
        it = d["items"].get(mid)
        if not it:
            return
        if f.get("status") in STATUS:
            it["status"] = f["status"]
        if "when" in f and (f["when"] is None or isinstance(f["when"], (int, float))):
            it["when"] = f["when"]
            if f["when"] and it["status"] in ("requested", "proposed"):
                it["status"] = "booked"
        if "notes" in f:
            it["notes"] = str(f["notes"])[:500]
        for k, n in (("company", 120), ("contact", 80), ("email", 120)):
            if k in f and (k != "company" or str(f[k]).strip()):
                it[k] = str(f[k]).strip()[:n]
        it["updated"] = time.time()
        holder["it"] = dict(it)
    _S.update(fn)
    if holder.get("it") and ("when" in f or "company" in f):
        events.emit("meeting", f"Meeting módosítva: {holder['it']['company']}" + (", " + datetime.fromtimestamp(holder['it']['when']).strftime("%m.%d. %H:%M") if holder["it"].get("when") else ""), agent="meeting")
    return holder.get("it")


def delete(mid):
    holder = {}

    def fn(d):
        holder["it"] = d["items"].pop(mid, None)
    _S.update(fn)
    if holder.get("it"):
        events.emit("meeting", f"Meeting törölve: {holder['it']['company']}", agent="meeting")
    return bool(holder.get("it"))


def parse_exact(text):
    """A dashboard dátum-mezőjéből ('2026-11-20T10:00' vagy '2026-11-20 10:00') pontos időpont, vagy None."""
    try:
        return datetime.fromisoformat(str(text).strip().replace(" ", "T")[:16])
    except ValueError:
        return parse_when(text)


def list_all(status=""):
    items = [dict(x) for x in _S.load()["items"].values() if not status or x["status"] == status]
    items.sort(key=lambda x: (x["when"] or 9e12, -x["created"]))
    return items


def ics(mid):
    it = _S.load()["items"].get(mid)
    if not it or not it.get("when"):
        return None
    start = datetime.fromtimestamp(it["when"])
    off = _local_offset_hours(start)
    utc = (start - timedelta(hours=off)).replace(tzinfo=timezone.utc)
    end = utc + timedelta(minutes=30)
    esc = lambda s: str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Zero Asszisztens//HU\r\nBEGIN:VEVENT\r\n"
            f"UID:{mid}@zero-asszisztens\r\nDTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}\r\n"
            f"DTSTART:{utc.strftime('%Y%m%dT%H%M%SZ')}\r\nDTEND:{end.strftime('%Y%m%dT%H%M%SZ')}\r\n"
            f"SUMMARY:{esc('Meeting: ' + it['company'])}\r\nDESCRIPTION:{esc(it.get('notes') or '')}\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
