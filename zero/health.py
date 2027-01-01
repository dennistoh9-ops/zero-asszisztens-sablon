"""Zero állapotjelző: ONLINE (zöld), ha minden fut; OFFLINE (piros), ha bármelyik agent vagy folyamat leállt vagy hibás. Ilyenkor a jelző felett
az érintett agent neve és az ok látszik, hogy azonnal kiderüljön, hol a gond. A kijelzés szava mindig Online vagy Offline, nem 'működik'."""
import threading
import time

from . import registry

_THREADS = {}                 # kulcs -> (agent azonosító, emberi név, szál, egyszeri?)
_LOCK = threading.Lock()
_CACHE = {"t": 0, "v": None}
SCOUT_FAIL_WINDOW = 1800


def register(key, agent_id, label, thread, oneshot=False):
    with _LOCK:
        _THREADS[key] = (agent_id, label, thread, oneshot)


_LAST = {"keys": None}


def _announce(issues):
    """Állapotváltozáskor élő esemény az érintett agent nevében: offline (piros) vagy újra online (zöld). Induláskor az első mérés csak alapállapot."""
    from . import events
    cur = {(i["agent_id"], i["reason"]) for i in issues}
    prev = _LAST["keys"]
    _LAST["keys"] = cur
    if prev is None:
        prev = set()
    from . import notifier
    first = _LAST.get("first", True)
    _LAST["first"] = False
    for aid, reason in sorted(cur - prev):
        events.emit("error", f"{_name(aid)} offline: {reason}", agent=aid, level="error")
        if not first:
            notifier.say(f"⚠️ {_name(aid)} offline: {reason}." + ("" ))
    for aid, reason in sorted(prev - cur):
        if not any(a == aid for a, _ in cur):
            events.emit("success", f"{_name(aid)} újra online.", agent=aid, level="success")
            if not first:
                notifier.say(f"✅ {_name(aid)} újra online.")


def _name(agent_id):
    a = registry.get(agent_id)
    return a["name"] if a else agent_id


def _scout_issue(agent_id):
    """A keresőt akkor jelöljük leállnak, ha az utolsó két feladata nem sikerült az elmúlt 30 percben (pl. a térképes adatbázis nem érhető el)."""
    from . import tasks
    rows = [t for t in tasks.list_recent(40) if t["agent"] == agent_id and t["status"] in ("done", "failed") and not str(t.get("msg", "")).startswith("Megszakadt")]   # az újraindítás miatt megszakadt feladat nem hiba
    rows = rows[:2]
    now = time.time()
    if len(rows) == 2 and all(now - r.get("updated", 0) < SCOUT_FAIL_WINDOW and (r["status"] == "failed" or str(r.get("msg", "")).startswith("Nem sikerült")) for r in rows):
        return "a térképes keresés most nem érhető el, újrapróbálom"
    return ""


def check(force=False):
    """Vissza: {"online": bool, "issues": [{"agent": név, "reason": szöveg}], "at": idő}. 5 másodpercig gyorsítótárazott."""
    now = time.time()
    if not force and _CACHE["v"] is not None and now - _CACHE["t"] < 5:
        return _CACHE["v"]
    issues = []
    from . import host, llm
    with _LOCK:
        threads = dict(_THREADS)
    for key, (agent_id, label, th, oneshot) in threads.items():
        if not oneshot and th is not None and not th.is_alive():
            issues.append({"agent": _name(agent_id), "agent_id": agent_id, "reason": f"{label} leállt"})
    if host.E is None:
        issues.append({"agent": _name("agy"), "agent_id": "agy", "reason": "a levelező motor nincs betöltve"})
    else:
        try:
            mb = (host.E.monitor() or {}).get("mailbox") or {}
            if mb.get("ok") is False:
                why = "a postafiók jelszava nincs beállítva (Integrációk fül)" if "jelszó" in str(mb.get("text") or "") else "a postafiók nem érhető el"
                issues.append({"agent": _name("agy"), "agent_id": "agy", "reason": why})
        except Exception:
            pass
    try:
        if not llm.budget_ok():
            issues.append({"agent": _name("zero"), "agent_id": "zero", "reason": "a Claude-keret elfogyott, a levélírás és a válaszok várnak"})
    except Exception:
        pass
    for aid in ("scout", "scout_sk"):
        r = _scout_issue(aid)
        if r:
            issues.append({"agent": _name(aid), "agent_id": aid, "reason": r})
    out = {"online": not issues, "issues": issues, "at": now}
    _CACHE.update(t=now, v=out)
    _announce(issues)
    return out
