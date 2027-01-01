"""Feladat-futtató: minden hosszabb munka (keresés, levélírás, fájlfeldolgozás) háttérszálon fut, az agent állapota élőben látszik a dashboardon,
a haladás az eseménybuszra kerül. Egy agent egyszerre egy feladatot végez (a többi sorba áll); hiba esetén a feladat 'failed', a rendszer megy tovább."""
import threading
import time
import traceback
import uuid

from . import events, registry
from .store import Store

_S = Store("tasks.json", {"items": {}})
_LOCKS = {}
_GUARD = threading.Lock()
KEEP = 150


class Task:
    def __init__(self, tid, agent):
        self.id, self.agent = tid, agent

    def say(self, text, kind="task", level="info"):
        events.emit(kind, text, agent=self.agent, level=level, task=self.id)
        registry.set_status(self.agent, "working", text[:90])

    def progress(self, pct, text=""):
        pct = max(0, min(100, int(pct)))
        _S.update(lambda d: d["items"].get(self.id, {}).update(progress=pct, updated=time.time()))
        if text:
            self.say(text)

    def result(self, **data):
        _S.update(lambda d: d["items"].get(self.id, {}).update(result=data))


def _lock(agent):
    with _GUARD:
        return _LOCKS.setdefault(agent, threading.Lock())


class Outcome(str):
    """A feladat eredménye szöveggel és állapottal: state = "failed" (nem sikerült) vagy "waiting" (vár, később újra). A sima szöveg sikert jelent."""
    def __new__(cls, msg, state="done"):
        o = super().__new__(cls, msg)
        o.state = state
        return o


def submit(agent, title, fn, params=None, sync=False, lane=None):
    """Új feladat. fn(task) -> str (rövid emberi eredmény). Vissza: a feladat azonosítója. sync=True: megvárja (tesztekhez)."""
    tid = uuid.uuid4().hex[:10]
    rec = {"id": tid, "agent": agent, "title": title[:120], "status": "queued", "progress": 0, "created": time.time(), "updated": time.time(),
           "result": None, "msg": "", "params": {k: v for k, v in (params or {}).items() if isinstance(v, (str, int, float, bool))}}

    def prune(d):
        d["items"][tid] = rec
        if len(d["items"]) > KEEP:
            for k in sorted(d["items"], key=lambda k: d["items"][k]["created"])[:len(d["items"]) - KEEP]:
                d["items"].pop(k, None)
    _S.update(prune)

    def run():
        t = Task(tid, agent)
        with _lock(lane or agent):                                         # a sáv (lane) külön sor: a magyar és a szlovák levelezés egyszerre halad, mindegyik sorban
            if (_S.load()["items"].get(tid) or {}).get("status") == "canceled":
                return                                                      # közben leállították (pl. a lead-keresést): nem fut le
            _S.update(lambda d: d["items"].get(tid, {}).update(status="running", updated=time.time()))
            registry.set_status(agent, "working", title[:90])
            events.emit("task", f"Elkezdtem: {title}", agent=agent, task=tid)
            try:
                msg = fn(t) or "Kész."
                st = getattr(msg, "state", "done")                           # csak az igazolt siker "Kész": a hiba és a várakozás külön állapot
                st = st if st in ("done", "failed", "waiting") else "done"
                _S.update(lambda d: d["items"].get(tid, {}).update(status=st, progress=100 if st == "done" else 0, msg=str(msg)[:400], updated=time.time()))
                registry.set_status(agent, "idle", "", last=str(msg)[:140])
                events.emit("task", str(msg), agent=agent, level={"done": "success", "failed": "error"}.get(st, "info"), task=tid)
            except Exception as exc:                                         # soha nem állítja meg a rendszert
                traceback.print_exc()
                _S.update(lambda d: d["items"].get(tid, {}).update(status="failed", msg="Hiba történt, a rendszer megy tovább.", updated=time.time()))
                registry.set_status(agent, "idle", "", last="Hiba történt.")
                events.emit("error", f"{title}: hiba történt ({type(exc).__name__}).", agent=agent, level="error", task=tid)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    if sync:
        th.join()
    return tid


def list_recent(n=40):
    items = sorted(_S.load()["items"].values(), key=lambda x: -x["created"])[:n]
    return [dict(x) for x in items]


def get(tid):
    return _S.load()["items"].get(tid)


def recover():
    """Újraindítás után a félbemaradt feladatok ('fut' állapotban ragadtak) lezárása, hogy ne tartsák vissza az újakat. Vissza: hány feladat."""
    holder = {"n": 0}

    def fn(d):
        for t in d["items"].values():
            if t.get("status") in ("queued", "running"):
                t.update(status="failed", msg="Megszakadt az újraindításkor, az autopilot újra elindítja, ha kell.", updated=time.time())
                holder["n"] += 1
    _S.update(fn)
    return holder["n"]


def cancel_queued(agents, msg="Leállítva."):
    """A még el nem indult feladatok törlése a megadott agenteknél. Vissza: hány feladat."""
    holder = {"n": 0}

    def fn(d):
        for t in d["items"].values():
            if t.get("agent") in agents and t.get("status") == "queued":
                t.update(status="canceled", msg=msg, updated=time.time())
                holder["n"] += 1
    _S.update(fn)
    return holder["n"]
