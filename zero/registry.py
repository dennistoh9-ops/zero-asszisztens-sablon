"""Agent-regiszter: az alap csapat + a tulajdonos átnevezései, engedélyei, ki- és bekapcsolása. A megszólítás feloldása névből."""
import re
import threading
import time
import unicodedata

from . import events
from .roster import CAPABILITIES, DUTIES, FORBIDDEN_NAMES, ROSTER
from .store import Store

_STORE = Store("agents.json", {"over": {}})
_STATUS = {}                                          # agent_id -> {"state": "idle|working", "task": str, "since": t, "last": str}
_SLOCK = threading.Lock()
ALIAS = {"agy2": "zero"}        # a régi belső azonosítók: a szlovák Levélíró, illetve Zero nevében dolgoznak
_ENGINE = {"sync": None}                            # a motor automata küldés / válasz kapcsolóit az agentek engedélyéből állítja
ENGINE_CAPS = ("email.send", "reply.handle")


def bind_engine(sync):
    _ENGINE["sync"] = sync


def norm(text):
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", t)


def _view(base, over):
    a = dict(base)
    o = over.get(a["id"], {})
    a["default_name"] = base["name"]
    a["name"] = o.get("name") or base["name"]
    a["aliases"] = list(base.get("aliases", [])) + [x for x in o.get("aliases", []) if x not in base.get("aliases", [])]
    a["enabled"] = o.get("enabled", True) if base["kind"] != "boss" else True
    duties = DUTIES.get(base["id"], {})
    perms = {k: v for k, v in base.get("perms", {}).items() if k in duties}
    perms.update({k: v for k, v in o.get("perms", {}).items() if k in duties and v in duties[k][1]})
    a["perms"] = perms
    a["duties"] = [{"cap": k, "label": CAPABILITIES[k], "text": duties[k][0], "modes": list(duties[k][1])} for k in duties]
    return a


def all_agents():
    over = _STORE.load()["over"]
    out = []
    for base in ROSTER:
        if base.get("hidden"):
            continue
        a = _view(base, over)
        with _SLOCK:
            a["status"] = dict(_STATUS.get(a["id"], {"state": "idle", "task": "", "since": 0, "last": ""}))
        out.append(a)
    return out


def get(agent_id):
    agent_id = ALIAS.get(agent_id, agent_id)
    for a in all_agents():
        if a["id"] == agent_id:
            return a
    return None


def rename(agent_id, new_name):
    """Átnevezés: 2-40 karakter, egyedi (ékezet-, kis- és nagybetű-független), nem foglalt szó. A régi név aliasként megmarad."""
    name = re.sub(r"\s+", " ", str(new_name or "")).strip()
    if not 2 <= len(name) <= 40:
        return {"ok": False, "msg": "A név 2 és 40 karakter között legyen."}
    if not re.fullmatch(r"[\w .\-()ÁÉÍÓÖŐÚÜŰáéíóöőúüű]+", name):
        return {"ok": False, "msg": "A név csak betűt, számot, szóközt, pontot, kötőjelet és zárójelet tartalmazhat."}
    n = norm(name)
    if n in FORBIDDEN_NAMES or not n:
        return {"ok": False, "msg": "Ez a név foglalt, kérem, válasszon másikat."}
    cur = get(agent_id)
    if not cur:
        return {"ok": False, "msg": "Nincs ilyen agent."}
    for a in all_agents():
        if a["id"] != agent_id and (norm(a["name"]) == n or n in [norm(x) for x in a["aliases"]]):
            return {"ok": False, "msg": f"Ezt a nevet már használja: {a['name']}."}
    old = cur["name"]

    def fn(d):
        o = d["over"].setdefault(agent_id, {})
        al = [x for x in o.get("aliases", []) if norm(x) != n]
        if norm(old) != n and old not in al:
            al.append(old)
        o["aliases"], o["name"] = al[-6:], name
    _STORE.update(fn)
    events.emit("info", f"Átneveztem: {old} mostantól {name}.", agent="zero")
    return {"ok": True, "name": name}


def set_enabled(agent_id, enabled):
    a = get(agent_id)
    if not a:
        return {"ok": False, "msg": "Nincs ilyen agent."}
    if a["kind"] == "boss":
        return {"ok": False, "msg": "A főfőnököt nem lehet kikapcsolni."}
    _STORE.update(lambda d: d["over"].setdefault(agent_id, {}).update(enabled=bool(enabled)))
    events.emit("info", f"{a['name']} {'bekapcsolva' if enabled else 'szüneteltetve'}.", agent="zero")
    return {"ok": True}


def set_perm(agent_id, cap, value, mirror=True):
    a = get(agent_id)
    duty = next((x for x in (a or {}).get("duties", []) if x["cap"] == cap), None)
    if not a or not duty:
        return {"ok": False, "msg": "Ez nem ennek az agentnek a feladata, ezért ehhez nem kaphat engedélyt."}
    if value not in duty["modes"]:
        return {"ok": False, "msg": "Ennél a feladatnál ez a beállítás nem választható."}
    agent_id = a["id"]
    _STORE.update(lambda d: d["over"].setdefault(agent_id, {}).setdefault("perms", {}).update({cap: value}))
    if cap in ENGINE_CAPS and _ENGINE["sync"]:
        try:
            _ENGINE["sync"]()
        except Exception:
            pass
    events.emit("info", f"{a['name']}: {CAPABILITIES[cap]} most: " + {"off": "tiltva", "approve": "jóváhagyással", "auto": "önállóan"}[value] + ".", agent="zero")
    if mirror:
        from . import approvals
        approvals.on_perm_changed(cap)
    return {"ok": True}


def can(agent_id, cap):
    """'auto' / 'approve' / 'off'. Kikapcsolt agent mindenre 'off'."""
    a = get(agent_id)
    if not a or not a["enabled"]:
        return "off"
    return a["perms"].get(cap, "off")


def set_status(agent_id, state, task="", last=None):
    agent_id = ALIAS.get(agent_id, agent_id)
    with _SLOCK:
        s = _STATUS.setdefault(agent_id, {"state": "idle", "task": "", "since": 0, "last": ""})
        if s["state"] != state or s["task"] != task:
            s["since"] = time.time()
        s["state"], s["task"] = state, task
        if last is not None:
            s["last"] = last


def resolve(text):
    """Megszólítás feloldása: 'Felderítő, keress...', '@Zero ...', 'felderitonek ...'. Vissza: (agent_dict|None, maradék szöveg).
    Ékezet-független; a magyar toldalékot (-nak, -nek, -t, -tól) levágja, de csak ha pontosan egy agentre illik."""
    raw = str(text or "").strip()
    m = re.match(r"^@?([^\s,:;]{2,40}(?:\s[^\s,:;]{1,10})?)\s*[,:;]\s*(.+)$", raw, re.S) or re.match(r"^@([^\s,:;]{2,40})\s+(.+)$", raw, re.S)
    if not m:
        return None, raw
    head, rest = m.group(1).strip(), m.group(2).strip()
    hn = norm(head)
    agents = [a for a in all_agents() if a["enabled"] or a["kind"] == "boss"]
    exact = [a for a in agents if hn in [norm(a["name"])] + [norm(x) for x in a["aliases"]]]
    if len(exact) == 1:
        return exact[0], rest
    sfx = re.compile(r"(nak|nek|tol|tol|t|val|vel|rol|rol|hoz|hez|ra|re)$")
    stem = sfx.sub("", hn)
    if len(stem) >= 4:
        cand = [a for a in agents if any(norm(n).startswith(stem) or stem.startswith(norm(n)) for n in [a["name"]] + a["aliases"] if len(norm(n)) >= 4)]
        if len(cand) == 1:
            return cand[0], rest
    return None, raw
