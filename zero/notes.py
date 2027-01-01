"""Jegyzetek (ragasztós cetlik): A tulajdonos saját jegyzetei és az agentek javaslatai (hiba, ötlet, teendő). Az agent-jegyzet csak javaslat: A tulajdonos elfogadja, elveti vagy késznek jelöli.

Az Őrszem (scan) költség nélkül figyeli a rendszert (nincs Claude-hívás), és jegyzetet ír, ha hibát vagy kihasználatlan lehetőséget lát. Ugyanazt a javaslatot
nem írja újra, amíg nyitva van, és az elvetettet 7 napig nem hozza vissza.
"""
import time
import uuid

from . import engine, events, memory, pipeline, settings
from .store import Store

_S = Store("notes.json", {"items": {}})
COLORS = ("amber", "orange", "mint", "sky", "rose", "grey")
KINDS = {"idea": "Ötlet", "bug": "Hiba", "todo": "Teendő", "own": "Saját"}
STATUS = {"open": "Nyitott", "accepted": "Elfogadva", "done": "Kész", "dismissed": "Elvetve"}
_KIND_COLOR = {"idea": "amber", "bug": "rose", "todo": "sky", "own": "mint"}


def add(text, kind="own", author="owner", color=None, key=None, action=None, agent="zero"):
    text = str(text or "").strip()[:600]
    if len(text) < 3:
        return {"ok": False, "msg": "A jegyzet legalább 3 karakter legyen."}
    kind = kind if kind in KINDS else "own"
    holder = {}

    def fn(d):
        if key:
            for n in d["items"].values():
                if n.get("key") == key and (n["status"] in ("open", "accepted") or time.time() - n["updated"] < 7 * 86400):
                    holder["dup"] = n["id"]
                    return
        n = {"id": uuid.uuid4().hex[:10], "text": text, "kind": kind, "author": author, "agent": agent, "color": color if color in COLORS else _KIND_COLOR[kind], "key": key,
             "action": str(action or "")[:300], "status": "open", "pinned": False, "created": time.time(), "updated": time.time(),
             "stage": "" if author == "owner" else "review", "tg_notified": False}
        d["items"][n["id"]] = n
        holder["n"] = dict(n)
    _S.update(fn)
    if holder.get("dup"):
        return {"ok": True, "duplicate": True}
    if author != "owner":
        events.emit("info", f"Új jegyzet: {text[:80]}", agent=agent, note=holder["n"]["id"])
        try:
            from . import notifier
            notifier.send("note", f"Új javaslat ({KINDS[kind].lower()}): {text[:140]}")
        except Exception:
            pass
    return {"ok": True, "note": holder["n"]}


def list_notes(status=""):
    from .ideas import STAGES
    rows = [dict(n, stage_label=STAGES.get(n.get("stage", ""), "")) for n in _S.load()["items"].values() if (n["status"] == status if status else n["status"] != "dismissed")]
    rows.sort(key=lambda n: (not n["pinned"], -n["created"]))
    return rows[:200]


def update(nid, text=None, color=None, pinned=None, status=None):
    holder = {}

    def fn(d):
        n = d["items"].get(nid)
        if not n:
            return
        if text is not None and len(str(text).strip()) >= 3:
            n["text"] = str(text).strip()[:600]
        if color in COLORS:
            n["color"] = color
        if pinned is not None:
            n["pinned"] = bool(pinned)
        if status in STATUS:
            n["status"] = status
        n["updated"] = time.time()
        holder["n"] = dict(n)
    _S.update(fn)
    n = holder.get("n")
    if n and status in ("accepted", "dismissed", "done") and n["author"] != "owner":
        memory.log("decision", "Jegyzet-javaslatok döntései", _log(), tags=["jegyzet", "döntés"])
    return n


def _log():
    rows = sorted([n for n in _S.load()["items"].values() if n["author"] != "owner" and n["status"] != "open"], key=lambda n: -n["updated"])[:20]
    return "Az agentek javaslatai és a tulajdonos döntése (a jövőbeli javaslatok ebből tanulnak):\n" + "\n".join(
        f"- {n['text'][:100]} → {STATUS[n['status']].lower()}" for n in rows)


def delete(nid):
    return update(nid, status="dismissed")


def open_count():
    return sum(1 for n in _S.load()["items"].values() if n["status"] == "open" and n["author"] != "owner")


# ---- Őrszem ----

def scan():
    """Költség nélküli rendszerellenőrzés. Vissza: az újonnan írt jegyzetek száma."""
    new = 0

    def n(text, kind, key, action=None, agent="analyst"):
        nonlocal new
        r = add(text, kind, author=agent, key=key, action=action, agent=agent)
        new += 1 if r.get("ok") and not r.get("duplicate") else 0
    eng = engine.summary()
    st = settings.public()
    c = pipeline.counts()
    if not eng.get("online"):
        n("Az AGY motor nem érhető el. A levelezés és a Telegram addig áll. Indítsa újra a Zerót (START_ZERO).", "bug", "engine_offline")
    else:
        d7 = (eng.get("claude") or {}).get("d7")
        if isinstance(d7, (int, float)) and d7 >= 85:
            n(f"A heti Claude-keret {round(d7)}%-on áll. A levélírás és a válaszok lassulnak, a nullázódásig kevesebb új keresést érdemes indítani.", "bug", "budget_high")
        if eng.get("nyitott_kerdes"):
            n(f"{eng['nyitott_kerdes']} kérdés vár az AGY-nál az Ön döntésére.", "todo", "engine_questions")
    import time as _t
    old = [x for x in __import__("zero.hu_writer", fromlist=["x"]).list_outbox("draft") if _t.time() - x["created"] > 86400]
    if old:
        n(f"{len(old)} magyar levél több mint egy napja vár jóváhagyásra a Kimenő levelek fülön.", "todo", "outbox_old", agent="writer_hu")
    from . import approvals
    pend = [r for r in approvals.list_requests("pending") if _t.time() - r["created"] > 2 * 86400]
    if pend:
        n(f"{len(pend)} engedélykérés két napja várakozik. A 7. napon lejár.", "todo", "approvals_old")
    ready = [l for l in pipeline.list_leads(status="email_found", limit=1000)]
    if len(ready) >= 5 and False:                                  # az autopilot magától megkeresi őket, ötlet-jegyzet nem kell
        n(f"{len(ready)} leadnek megvan az emailje, de még nem kapott levelet. A Leadek fülön indíthatja a megkeresést.", "idea", "ready_leads", action="Mutasd a leadeket", agent="scout")
    if c["total"] >= 10:
        rate = sum(v for k, v in c["by"]["status"].items() if k != "qualified" and k != "no_email" and k != "found") / max(1, c["total"])
        if rate < 0.3:
            n(f"A zero-s leadeknek csak {round(rate * 100)}%-ához találtunk emailt. Érdemes olyan iparágat is keresni, ahol a cégek kiírják a címüket (pl. szálláshely, étterem).", "idea", "low_email_rate", agent="analyst")
    if not pipeline.list_leads(country="HU", limit=1):
        n("Még nincs magyar lead. Indíthatjuk egy várossal és egy iparággal, például Győr és fodrász.", "idea", "no_hu_leads", action="Keress fodrászt Győrben", agent="scout")
    if st["day"] >= 3 and st["customers"] == 0:
        n(f"A(z) {st['day']}. napon még nincs megnyert ügyfél. Bővítsük a keresést új településsel vagy iparággal, és nézzük át, mi akadályozza a válaszokat.", "idea", f"slow_{min(st['day'] // 3, 10)}", agent="growth")
    from . import memory as mem
    openq = [q for q in mem.list_items("question") if q.get("status") == "open"]
    if openq:
        n(f"{len(openq)} nyitott kérdés vár az Ön válaszára (Kérdések fül). A válaszokat megjegyzem, de szabályt nem hozok létre belőlük.", "todo", "open_questions", agent="zero")
    return new


# ---- Elfogadott javaslat: Zero tervet ír, az Ötletelő végrehajtja (zero/ideas.py), ha van Claude-keret ----

def reply(nid, text, by="owner"):
    """Hozzászólás egy jegyzethez (ötlethez). A tulajdonos válasza visszaadja Zerónak átnézésre, hogy beépítse vagy megválaszolja; Zero válasza csak a beszélgetésbe kerül."""
    text = str(text or "").strip()[:600]
    if len(text) < 2:
        return None
    holder = {}

    def fn(d):
        n = d["items"].get(nid)
        if not n:
            return
        n.setdefault("replies", []).append({"by": by, "text": text, "t": time.time()})
        if by == "owner":
            n["status"], n["stage"], n["reply_pending"] = "open", "review", True
        n["updated"] = time.time()
        holder["n"] = dict(n)
    _S.update(fn)
    return holder.get("n")


def set_stage(nid, stage, **fields):
    def fn(d):
        n = d["items"].get(nid)
        if n:
            n["stage"] = stage
            n.update({k: v for k, v in fields.items()})
            n["updated"] = time.time()
    _S.update(fn)


def finish(nid, stage, result, done=True):
    def fn(d):
        n = d["items"].get(nid)
        if n:
            n["stage"], n["result"], n["exec"] = stage, str(result)[:600], "done"
            if done:
                n["status"] = "done"
            n["updated"] = time.time()
    _S.update(fn)


def accept(nid):
    """Elfogadás: Zero tervet ír, az Ötletelő végrehajtja. Ha most nincs Claude-keret, vár, és a keret visszatérésekor magától megy tovább. Vissza: (jegyzet, azonnal_futhat)."""
    from . import llm
    n = update(nid, status="accepted")
    if not n:
        return None, False
    set_stage(nid, "executing" if n["kind"] in ("todo", "own") else "planning", exec="pending", fix_attempts=0)
    return n, llm.budget_ok()


def retry(nid):
    """Sikertelen (failed) ötlet újraindítása: a javítási körök nullázódnak, az Ötletelő folytatja az utolsó terv szerint."""
    n = next((x for x in _S.load()["items"].values() if x["id"] == nid), None)
    if not n or n.get("stage") != "failed":
        return None
    set_stage(nid, "executing", exec="pending", fix_attempts=0, result="")
    return n


def run_pending(limit=1):
    from . import ideas
    return ideas.run_accepted(limit)


def _migrate():
    """A régi, szakasz nélküli agent-javaslatok Nyitottba kerülnek (nem indítunk rájuk átnézést: ne fogyjon token)."""
    def fn(d):
        for n in d["items"].values():
            n.setdefault("tg_notified", True)                      # a már meglévő javaslatokról nem megy Telegram (ne legyen áradat)
            if "stage" not in n:
                n["stage"] = "ready" if (n["status"] == "open" and n["author"] != "owner") else ""
    _S.update(fn)


_migrate()
