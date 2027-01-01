"""Engedélykérések és engedélyek. Minden olyan művelet, amit egy agent nem tehet meg magától (levélküldés, új címzett, válasz, naptár-foglalás, jegyzet-javaslat),
ide kerül kérésként. A tulajdonos jóváhagyja, elutasítja (indokkal), vagy tartós engedélyt ad (korlátlan vagy időre, agentenként).

Három szint műveletenként: kérdez (ask), önállóan (auto), tiltva (off). Az agent saját engedélye (registry) csak szigoríthat. Minden változás és döntés
automatikusan bekerül a memóriába (memory.py), ezért visszakereshető és módosítható.
"""
import hashlib
import json
import time
import uuid

from . import events, memory, registry
from .store import Store

ACTIONS = {
    "email.send_new": ("Új levél küldése leadnek", "email.send"),
    "email.new_recipient": ("Új címzett megkeresése", "email.send"),
    "email.send_reply": ("Válasz küldése", "reply.handle"),
    "calendar.book": ("Meeting foglalása a naptárba", "meeting.book"),
    "note.act": ("Jegyzet-javaslat végrehajtása", "crm.write"),
    "lead.search": ("Lead-keresés indítása", "leads.search"),
    "telegram.notify": ("Telegram-értesítés küldése", None),
    "phone.call": ("Telefonhívás (tervezett)", None),
}
DEFAULT = {"email.send_new": "ask", "email.new_recipient": "ask", "email.send_reply": "ask", "calendar.book": "ask", "note.act": "ask",
           "lead.search": "auto", "telegram.notify": "auto", "phone.call": "off"}
LEVELS = {"off": "tiltva", "ask": "engedélyt kér", "auto": "önállóan"}
_S = Store("approvals.json", {"policy": {}, "grants": [], "requests": {}})
EXEC = {}


def register(key, fn):
    EXEC[key] = fn


def policy(action):
    return _S.load()["policy"].get(action) or DEFAULT.get(action, "ask")


def policies():
    return [{"action": a, "label": ACTIONS[a][0], "level": policy(a), "default": DEFAULT.get(a, "ask")} for a in ACTIONS]


def set_policy(action, level):
    if action not in ACTIONS or level not in LEVELS:
        return {"ok": False, "msg": "Érvénytelen beállítás."}
    if action == "phone.call" and level != "off":
        return {"ok": False, "msg": "A telefonhívás még nincs kész, ezért tiltva marad."}
    _S.update(lambda d: d["policy"].__setitem__(action, level))
    _mirror_to_agents(action, level)
    memory.log("permission", f"Engedély: {ACTIONS[action][0]}", f"Állapot: {LEVELS[level]}. Módosítva: {time.strftime('%Y-%m-%d %H:%M')}.", tags=["engedély", action])
    events.emit("info", f"Engedély módosítva: {ACTIONS[action][0]}: {LEVELS[level]}.", agent="zero")
    release_pending()
    return {"ok": True}


def holders(cap):
    """Azok a bekapcsolt agentek, akiknek ez a saját feladata."""
    return [a for a in registry.all_agents() if a["enabled"] and any(d["cap"] == cap for d in a.get("duties", []))]


def _mirror_to_agents(action, level):
    """A globális beállítás a felelős agentek saját engedélyére is átmegy, hogy a két réteg ne mondjon ellent egymásnak."""
    cap = ACTIONS[action][1]
    if not cap:
        return
    val = {"off": "off", "ask": "approve", "auto": "auto"}[level]
    for a in holders(cap):
        duty = next(d for d in a["duties"] if d["cap"] == cap)
        if val in duty["modes"] and a["perms"].get(cap) != val:
            registry.set_perm(a["id"], cap, val, mirror=False)


def on_perm_changed(cap):
    """Ha egy agent engedélye változott: a hozzá tartozó globális szint követi (mind önálló: önállóan; mind tiltva: tiltva; vegyes: engedélyt kér)."""
    for action, (_, c) in ACTIONS.items():
        if c != cap:
            continue
        hs = holders(cap)
        if not hs or not all("approve" in next(d for d in h["duties"] if d["cap"] == cap)["modes"] for h in hs):
            continue
        vals = {h["perms"].get(cap, "off") for h in hs}
        lvl = "auto" if vals == {"auto"} else ("off" if vals == {"off"} else "ask")
        _S.update(lambda d, a=action, l=lvl: d["policy"].__setitem__(a, l))
    release_pending()


_RETRY = {"t": None}


def _start_retry_loop():
    import threading
    if _RETRY["t"] and _RETRY["t"].is_alive():
        return

    def loop():
        while True:
            time.sleep(15)
            now = time.time()
            due = [r for r in _S.load()["requests"].values() if r["status"] == "queued" and r.get("retry_at", 0) <= now]
            for r in sorted(due, key=lambda x: x.get("retry_at", 0))[:1]:          # egyszerre egy levél: a küldési szünet így sem sérül
                if mode(r["action"], r["agent"]) == "auto":
                    _execute(r["id"], "önállóan (újrapróbálva a küldési szünet után)")
                else:
                    _S.update(lambda d, rid=r["id"]: d["requests"][rid].update(status="pending", result=""))
            if not [r for r in _S.load()["requests"].values() if r["status"] == "queued"]:
                return
    _RETRY["t"] = threading.Thread(target=loop, daemon=True)
    _RETRY["t"].start()


def _reassign_orphans():
    """Ha egy függő kérés agentjének már nincs köze a művelethez (pl. a levélküldés a Kiküldőhöz költözött), a kérés a felelős agenthez kerül."""
    for r in _S.load()["requests"].values():
        if r["status"] != "pending":
            continue
        cap = ACTIONS.get(r["action"], (None, None))[1]
        if not cap:
            continue
        ag = registry.get(r["agent"])
        if ag and any(d["cap"] == cap for d in ag.get("duties", [])):
            continue
        hs = holders(cap)
        if hs:
            _S.update(lambda d, rid=r["id"], a=hs[0]["id"]: d["requests"][rid].update(agent=a))


def release_pending():
    """A függő kérések közül azokat, amik időközben önállóra lettek állítva, végrehajtja (háttérszálon), hogy ne maradjanak feleslegesen döntésre várva."""
    _reassign_orphans()
    ids = [r["id"] for r in _S.load()["requests"].values() if r["status"] == "pending" and mode(r["action"], r["agent"]) == "auto"]
    if not ids:
        return 0
    import threading

    def run():
        for rid in ids:
            r = _S.load()["requests"].get(rid)
            if r and r["status"] == "pending":
                _execute(rid, "önállóan (az engedély időközben megadva)")
    threading.Thread(target=run, daemon=True).start()
    return len(ids)


def sync_from_policy():
    """Egyszeri összehangolás indításkor: amit a tulajdonos a globális táblán beállított, az a felelős agentekre is érvényes."""
    d = _S.load()
    if any(r["status"] == "queued" for r in d["requests"].values()):
        _start_retry_loop()
    if not d.get("requeue_v1"):                                  # a küldési szünet miatt elbukott kérések nem végleges hibák: sorba kerülnek
        def rq(x):
            for r in x["requests"].values():
                if r["status"] == "failed" and "szünet van" in str(r.get("result", "")) and "gmail.com" not in r["title"] and time.time() - r["created"] < 3 * 86400:
                    r.update(status="queued", retry_at=time.time() + 20, result="Sorban, magától kimegy.")
            x["requeue_v1"] = True
        _S.update(rq)
        _start_retry_loop()
    if d.get("synced_v3"):
        return
    for action, level in list(d["policy"].items()):
        if action in ACTIONS:
            _mirror_to_agents(action, level)
    _S.update(lambda x: x.__setitem__("synced_v3", True))
    release_pending()
    if any(r["status"] == "queued" for r in _S.load()["requests"].values()):
        _start_retry_loop()


def grants(active_only=True):
    now = time.time()
    return [g for g in _S.load()["grants"] if not active_only or (not g.get("revoked") and (not g.get("until") or g["until"] > now))]


def grant(action, agent=None, hours=None, note=""):
    """Tartós engedély: a művelet az adott agentnek (vagy mindenkinek) kérdés nélkül mehet, a megadott ideig (None = visszavonásig)."""
    if action not in ACTIONS or action == "phone.call":
        return {"ok": False, "msg": "Erre a műveletre nem adható tartós engedély."}
    cap = ACTIONS[action][1]
    ag = registry.get(agent) if agent else None
    if not ag:
        return {"ok": False, "msg": "Válassza ki, melyik agent kapja az engedélyt. Mindenkinek nem adható."}
    if cap and not any(x["cap"] == cap for x in ag.get("duties", [])):
        return {"ok": False, "msg": f"{ag['name']}-nak ez nem a feladata, ezért ehhez nem kaphat engedélyt."}
    if hours is not None and not (isinstance(hours, (int, float)) and 0 < hours <= 24 * 365):
        return {"ok": False, "msg": "Az időtartam 1 óra és 1 év között legyen."}
    g = {"id": uuid.uuid4().hex[:8], "action": action, "agent": agent or None, "until": time.time() + hours * 3600 if hours else None, "note": str(note)[:200], "created": time.time()}
    _S.update(lambda d: d["grants"].append(g))
    who = registry.get(agent)["name"] if agent and registry.get(agent) else "minden agent"
    memory.log("permission", f"Tartós engedély: {ACTIONS[action][0]} ({who})", f"Önállóan mehet. Lejár: {'visszavonásig' if not hours else time.strftime('%Y-%m-%d %H:%M', time.localtime(g['until']))}. {g['note']}",
               tags=["engedély", "tartós", action])
    events.emit("warn", f"Tartós engedély: {who}: {ACTIONS[action][0]}.", agent="zero", level="warn")
    return {"ok": True, "grant": g}


def revoke(gid):
    holder = {}

    def fn(d):
        for g in d["grants"]:
            if g["id"] == gid and not g.get("revoked"):
                g["revoked"] = time.time()
                holder["g"] = dict(g)
    _S.update(fn)
    if not holder.get("g"):
        return {"ok": False, "msg": "Nincs ilyen engedély."}
    memory.log("permission", f"Visszavont engedély: {ACTIONS[holder['g']['action']][0]}", f"Visszavonva: {time.strftime('%Y-%m-%d %H:%M')}.", tags=["engedély", "visszavont"])
    return {"ok": True}


def mode(action, agent_id=None):
    """Ki kell-e kérdezni? Vissza: 'off' | 'ask' | 'auto'. A szigorúbb nyer: policy, agent-engedély, tartós engedély (csak 'ask'-ot enyhít 'auto'-ra)."""
    pol = policy(action)
    if pol == "off":
        return "off"
    cap = ACTIONS.get(action, (None, None))[1]
    base = pol
    if agent_id and cap:
        p = registry.can(agent_id, cap)
        if p == "off":
            return "off"
        base = {"auto": "auto", "approve": "ask"}.get(p, "off")        # az agent saját engedélye dönt, nem keresztezi a globális szint
        ag = registry.get(agent_id) or {}
        duty = next((x for x in ag.get("duties", []) if x["cap"] == cap), None)
        if pol == "ask" and base == "auto" and duty and "approve" not in duty["modes"]:
            base = "ask"                                                # ahol az agent nem tud 'engedélyt kér' módot, a globális 'engedélyt kér' érvényes
    if base == "ask":
        for g in grants():
            if g["action"] == action and g["agent"] and g["agent"] == agent_id:
                return "auto"
    return base


def _sig(action, payload):
    return hashlib.sha1((action + json.dumps(payload, sort_keys=True, default=str)).encode()).hexdigest()[:16]


def submit(action, agent, title, detail, payload, exec_key):
    """A fő belépési pont. 'off': elutasítja, 'auto': azonnal végrehajtja (naplózva), 'ask': kérést tesz a sorba. Vissza: {"ok", "mode", "request", "msg"}."""
    if action not in ACTIONS:
        return {"ok": False, "mode": "off", "msg": "Ismeretlen művelet."}
    m = mode(action, agent)
    if m == "off":
        events.emit("warn", f"Nem engedélyezett: {ACTIONS[action][0]} ({registry.get(agent)['name'] if registry.get(agent) else agent}).", agent=agent, level="warn")
        return {"ok": False, "mode": "off", "msg": f"Ez a művelet tiltva van: {ACTIONS[action][0]}. Az Engedélyek oldalon átállítható."}
    sig = _sig(action, payload)
    for r in _S.load()["requests"].values():
        if r["status"] == "pending" and r["sig"] == sig:
            return {"ok": True, "mode": "ask", "request": r, "msg": "Ez a kérés már várakozik az Engedélyeknél."}
    req = {"id": uuid.uuid4().hex[:10], "action": action, "label": ACTIONS[action][0], "agent": agent, "title": str(title)[:140], "detail": str(detail)[:1200], "payload": payload,
           "exec": exec_key, "sig": sig, "status": "pending", "created": time.time(), "decided": None, "note": "", "result": ""}
    _S.update(lambda d: d["requests"].__setitem__(req["id"], req))
    if m == "auto":
        return _execute(req["id"], "önállóan (tartós engedély vagy automata beállítás)")
    events.emit("task", f"Engedélyt kér: {req['title']}", agent=agent, kind_hint="approval")
    try:
        from . import notifier
        if notifier.send_approval(req):
            _S.update(lambda d: d["requests"][req["id"]].update(notified=time.time()))
    except Exception:
        pass
    return {"ok": True, "mode": "ask", "request": req, "msg": "Az engedélykérés az Engedélyek oldalon vár."}


def _execute(rid, how):
    req = _S.load()["requests"].get(rid)
    fn = EXEC.get(req["exec"]) if req else None
    if not fn:
        _S.update(lambda d: d["requests"][rid].update(status="failed", result="Nincs végrehajtó."))
        return {"ok": False, "mode": "ask", "msg": "A művelet nem hajtható végre."}
    try:
        res = fn(req["payload"]) or {}
        ok, msg = bool(res.get("ok", True)), str(res.get("msg", "Kész."))[:300]
    except Exception as exc:
        import traceback
        traceback.print_exc()
        res, ok, msg = {}, False, "A művelet most nem sikerült. A részleteket naplóztam, később újra megpróbálhatja."
    if not ok and res.get("retry_in"):                          # ideiglenes akadály (pl. küldési szünet): a kérés sorban vár, és magától újrapróbálja
        _S.update(lambda d: d["requests"][rid].update(status="queued", retry_at=time.time() + int(res["retry_in"]), result=msg, how=how))
        _start_retry_loop()
        return {"ok": True, "mode": "auto", "queued": True, "msg": msg, "request": _S.load()["requests"][rid]}
    _S.update(lambda d: d["requests"][rid].update(status="done" if ok else "failed", decided=time.time(), result=msg, how=how))
    events.emit("success" if ok else "error", f"{req['title']}: {msg}", agent=req["agent"], level="success" if ok else "error")
    return {"ok": ok, "mode": "auto", "msg": msg, "request": _S.load()["requests"][rid]}


def approve(rid, note=""):
    r = _S.load()["requests"].get(rid)
    if not r or r["status"] != "pending":
        return {"ok": False, "msg": "Ez a kérés már nem vár döntésre."}
    _S.update(lambda d: d["requests"][rid].update(note=str(note)[:300]))
    out = _execute(rid, "jóváhagyva")
    memory.log("decision", "Engedélykérések döntései", _decision_log(), tags=["engedély", "döntés"])
    return out


def deny(rid, reason=""):
    r = _S.load()["requests"].get(rid)
    if not r or r["status"] != "pending":
        return {"ok": False, "msg": "Ez a kérés már nem vár döntésre."}
    _S.update(lambda d: d["requests"][rid].update(status="denied", decided=time.time(), note=str(reason)[:300]))
    events.emit("info", f"Elutasítva: {r['title']}", agent=r["agent"])
    memory.log("decision", "Engedélykérések döntései", _decision_log(), tags=["engedély", "döntés"])
    return {"ok": True}


def _decision_log():
    rows = sorted([r for r in _S.load()["requests"].values() if r["status"] in ("done", "denied", "failed")], key=lambda r: -(r["decided"] or 0))[:25]
    lines = []
    for r in rows:
        lines.append(f"- {time.strftime('%m.%d %H:%M', time.localtime(r['decided'] or r['created']))} {r['label']}: {r['title']} → "
                     + {"done": "jóváhagyva", "denied": "elutasítva", "failed": "nem sikerült"}[r["status"]] + (f" ({r['note']})" if r.get("note") else ""))
    return "Az utolsó döntések (az agentek ebből tanulnak):\n" + "\n".join(lines)


def close_matching(exec_key, field, value, status, note=""):
    """Ha a döntés máshol született (pl. a Kimenő levelek fülön), a hozzá tartozó függő kérést lezárja, hogy ne maradjon kétszer."""
    def fn(d):
        for r in d["requests"].values():
            if r["status"] == "pending" and r["exec"] == exec_key and r["payload"].get(field) == value:
                r.update(status=status, decided=time.time(), note=note, result="Máshol döntöttek róla.")
    _S.update(fn)


def list_requests(status=""):
    now = time.time()
    for r in _S.load()["requests"].values():                   # 7 napnál régebbi függő kérés lejár
        if r["status"] == "pending" and now - r["created"] > 7 * 86400:
            _S.update(lambda d, rid=r["id"]: d["requests"][rid].update(status="expired", decided=now))
    rows = [dict(r) for r in _S.load()["requests"].values() if not status or r["status"] == status]
    rows.sort(key=lambda r: -r["created"])
    return rows[:200]


def pending_count():
    return sum(1 for r in _S.load()["requests"].values() if r["status"] == "pending")
