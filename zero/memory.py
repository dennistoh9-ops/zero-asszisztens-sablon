"""Zero memóriája: cégadatok, playbook, szabályok, stílus, engedélyek, döntések és nyitott kérdések. Minden bejegyzés címkézett, szerkeszthető,
verziózott (a régi érték visszanézhető), és minden mentés után azonnal megjelenik olvasható fájlként is a memory/ mappában.

A bejegyzés a levélíró szabályait is vezérli: a stílus (köszöntés, zárószó) és a tiltott kifejezések itt módosíthatók, a szabályellenőr ezekből dolgozik.
"""
import re
import time
import uuid
from pathlib import Path

from . import config
from .store import Store

KINDS = {"company": "Cégadatok", "product": "Termék", "price": "Ár, tarifa, akció", "template": "Levélminta", "rule": "Szabály", "fact": "Tény és tanulság",
         "playbook": "Munkafolyamat", "style": "Stílus és megszólítás", "permission": "Engedély", "decision": "Döntés", "question": "Nyitott kérdés"}
KNOWLEDGE_KINDS = ("company", "product", "price", "template", "rule", "fact", "playbook", "style")      # ezek mennek a levélíró és a bot promptjába
_S = Store("memory.json", {"items": {}, "seeded": False})
MIRROR = config.MEMORY_DIR
_STYLE_DEFAULT = {"greetings": [], "cta_word": "", "formal": True, "sender": "", "closing_hint": ""}


def _slug(t):
    import unicodedata
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()).strip("-")[:40] or "bejegyzes"


def _mirror(e):
    """Olvasható másolat a memory/ mappában (az AGY és én is olvashatjuk). Hiba esetén nem akasztja meg a mentést."""
    try:
        d = MIRROR / e["kind"]
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob(f"*{e['id']}.md"):
            old.unlink()
        if e.get("archived"):
            return
        fm = f"---\nid: {e['id']}\nkind: {e['kind']}\ntitle: {e['title']}\ntags: [{', '.join(e['tags'])}]\nenabled: {str(e['enabled']).lower()}\nversion: {e['version']}\n---\n\n"
        (d / f"{_slug(e['title'])}-{e['id']}.md").write_text(fm + e["body"] + "\n", encoding="utf-8")
        idx = ["# Zero memória (automatikusan készül, a dashboardon szerkeszthető)", ""]
        for it in sorted(_S.load()["items"].values(), key=lambda x: (x["kind"], x["title"])):
            if not it.get("archived"):
                idx.append(f"- [{KINDS.get(it['kind'], it['kind'])}] {it['title']} ({', '.join(it['tags'])})" + ("" if it["enabled"] else " [kikapcsolva]"))
        (MIRROR / "MEMORY.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    except OSError:
        pass


def _clean_tags(tags):
    out = []
    for t in (tags if isinstance(tags, list) else str(tags or "").split(",")):
        t = re.sub(r"\s+", " ", str(t)).strip().lower()[:30]
        if t and t not in out:
            out.append(t)
    return out[:12]


def upsert(kind, title, body, tags=None, data=None, id=None, author="owner", enabled=True, base_version=None, system=False):
    """Új vagy módosított bejegyzés. base_version: ha megadva, és közben más módosította, ütközést jelez. Vissza: {"ok", "entry"} vagy {"ok": False, "msg"}."""
    if kind not in KINDS:
        return {"ok": False, "msg": "Ismeretlen típus."}
    if kind == "rule" and author != "owner" and not system:          # szabályt csak ő (vagy az ő parancsára) hozhat létre, az AI magától soha
        return {"ok": False, "msg": "Szabályt csak a tulajdonos hozhat létre."}
    title, body = re.sub(r"\s+", " ", str(title or "")).strip()[:120], str(body or "").strip()[:8000]
    if len(title) < 2:
        return {"ok": False, "msg": "A cím legalább 2 karakter legyen."}
    holder = {}

    def fn(d):
        now = time.time()
        it = d["items"].get(id) if id else None
        if id and not it:
            holder["err"] = "Ez a bejegyzés már nem létezik."
            return
        if it:
            if base_version is not None and it["version"] != base_version:
                holder["err"] = f"Ezt közben módosították ({it['author']}, {time.strftime('%H:%M', time.localtime(it['updated']))}). Töltse újra, és nézze át a változást."
                holder["conflict"] = True
                return
            it.setdefault("history", []).append({"v": it["version"], "t": it["updated"], "title": it["title"], "body": it["body"], "tags": it["tags"], "by": it["author"]})
            it["history"] = it["history"][-20:]
            it.update(title=title, body=body, tags=_clean_tags(tags), enabled=bool(enabled), updated=now, author=author, version=it["version"] + 1)
            if data is not None:
                it["data"] = data
        else:
            it = {"id": uuid.uuid4().hex[:10], "kind": kind, "title": title, "body": body, "tags": _clean_tags(tags), "data": data or {}, "enabled": bool(enabled),
                  "archived": False, "version": 1, "created": now, "updated": now, "author": author, "history": [], "status": "open" if kind == "question" else ""}
            d["items"][it["id"]] = it
        holder["it"] = dict(it)
    _S.update(fn)
    if "err" in holder:
        return {"ok": False, "msg": holder["err"], "conflict": holder.get("conflict", False)}
    _mirror(holder["it"])
    return {"ok": True, "entry": holder["it"]}


def get(eid):
    it = _S.load()["items"].get(eid)
    return dict(it) if it else None


def list_items(kind="", tag="", q="", archived=False):
    seed()
    ql, tg = (q or "").strip().lower(), (tag or "").strip().lower()
    out = []
    for it in _S.load()["items"].values():
        if kind and it["kind"] != kind:
            continue
        if bool(it.get("archived")) != bool(archived):
            continue
        if tg and tg not in it["tags"]:
            continue
        if ql and ql not in (it["title"] + " " + it["body"] + " " + " ".join(it["tags"])).lower():
            continue
        out.append({k: v for k, v in it.items() if k != "history"} | {"history_count": len(it.get("history", []))})
    out.sort(key=lambda x: (x["kind"], x["title"].lower()))
    return out


def kind_counts():
    seed()
    cnt = {k: 0 for k in KINDS}
    for it in _S.load()["items"].values():
        if not it.get("archived") and it["kind"] in cnt:
            cnt[it["kind"]] += 1
    return cnt


def all_tags():
    seed()
    cnt = {}
    for it in _S.load()["items"].values():
        if not it.get("archived"):
            for t in it["tags"]:
                cnt[t] = cnt.get(t, 0) + 1
    return dict(sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])))


def history(eid):
    it = _S.load()["items"].get(eid)
    return list(reversed(it.get("history", []))) if it else []


def set_enabled(eid, on):
    holder = {}

    def fn(d):
        it = d["items"].get(eid)
        if it:
            it["enabled"], it["updated"], it["version"] = bool(on), time.time(), it["version"] + 1
            holder["it"] = dict(it)
    _S.update(fn)
    if holder.get("it"):
        _mirror(holder["it"])
    return holder.get("it")


def archive(eid, on=True):
    holder = {}

    def fn(d):
        it = d["items"].get(eid)
        if it:
            it["archived"], it["updated"] = bool(on), time.time()
            holder["it"] = dict(it)
    _S.update(fn)
    if holder.get("it"):
        _mirror(holder["it"])
    return holder.get("it")


def answer_question(eid, answer, make_rule=True):
    """Nyitott kérdés megválaszolása: a válasz a kérdés bejegyzésébe és egy új szabály-bejegyzésbe is kerül (így tartós tudás lesz)."""
    q = get(eid)
    if not q or q["kind"] != "question":
        return {"ok": False, "msg": "Nincs ilyen kérdés."}
    answer = str(answer or "").strip()[:2000]
    if not answer:
        return {"ok": False, "msg": "A válasz üres."}

    def fn(d):
        it = d["items"][eid]
        it["status"], it["answer"], it["updated"] = "answered", answer, time.time()
    _S.update(fn)
    if make_rule:
        upsert("decision", q["title"], f"{q['body']}\n\nOwner válasza: {answer}", tags=q["tags"] + ["válasz"], author="owner")
    _mirror(get(eid))
    return {"ok": True}


def log(kind, title, body, tags=None):
    """Automatikus bejegyzés (engedély-változás, döntés). Ugyanazt a címet frissíti, nem duplikál."""
    for it in _S.load()["items"].values():
        if it["kind"] == kind and it["title"] == title and not it.get("archived"):
            return upsert(kind, title, body, tags=tags or it["tags"], id=it["id"], author="zero", enabled=it["enabled"], data=it.get("data"))
    return upsert(kind, title, body, tags=tags, author="zero")


# ---- a rendszer ezeket olvassa ----

def style():
    seed()
    for it in _S.load()["items"].values():
        if it["kind"] == "style" and it["enabled"] and not it.get("archived"):
            return dict(_STYLE_DEFAULT, **{k: v for k, v in (it.get("data") or {}).items() if v not in (None, "", [])})
    return dict(_STYLE_DEFAULT)


def banned_phrases():
    """A szabály-bejegyzésekben 'tiltott:' sorokkal megadott, szó szerinti kifejezések (kis- és nagybetű nélkül ellenőrizve)."""
    seed()
    out = []
    for it in _S.load()["items"].values():
        if it["kind"] == "rule" and it["enabled"] and not it.get("archived"):
            for line in it["body"].splitlines():
                m = re.match(r"\s*tiltott\s*:\s*(.+)$", line, re.I)
                if m:
                    raw = m.group(1)
                    parts = raw.split(";") if ";" in raw else raw.split(",")       # ';' esetén a vessző a mondat része lehet
                    out += [p.strip().rstrip(".") for p in parts if len(p.strip()) >= 3]
    return out


def prompt_block(kinds=KNOWLEDGE_KINDS):
    """A bekapcsolt bejegyzések szövege, amit az agent-promptokba teszünk (a módosított szabály azonnal érvényes)."""
    seed()
    parts = []
    for k in kinds:
        rows = [it for it in _S.load()["items"].values() if it["kind"] == k and it["enabled"] and not it.get("archived")]
        if rows:
            parts.append(f"## {KINDS[k]}\n" + "\n".join(f"### {it['title']} [{', '.join(it['tags'])}]\n{it['body']}" for it in sorted(rows, key=lambda x: x["title"])))
    return "\n\n".join(parts)


def _words(text):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return set(w for w in re.findall(r"[a-z0-9]{4,}", t))


def relevant_block(query, budget=30000, kinds=KNOWLEDGE_KINDS + ("decision",)):
    """A Telegram-beszélgetéshez: a magtudás mindig bent van, az üzenethez illő bejegyzések teljes szöveggel, a többi tudás címe katalógusként
    (így minden információ elérhető, de nem kell mind az 80 ezer karaktert minden üzenettel elküldeni)."""
    seed()
    CORE = {"levél", "hang", "megszólítás", "biztonság", "cég", "kapcsolat", "tiltás", "tartalom", "küldés"}                  # ezek mindig teljes szöveggel bent vannak
    q = _words(query)
    rows = []
    for it in _S.load()["items"].values():
        if it["kind"] not in kinds or not it["enabled"] or it.get("archived"):
            continue
        head = _words(it["title"] + " " + " ".join(it["tags"]))
        body = _words(it["body"])
        score = 3 * len(q & head) + len(q & body) + (6 if CORE & set(it["tags"]) else 0) + (4 if "owner" in it["title"].lower() else 0) + (30 if "árlista" in it["tags"] else 0)      # az árlista és a terméklista mindig az élen, teljes szöveggel
        rows.append((score, it))
    rows.sort(key=lambda r: (-r[0], r[1]["title"]))
    full, rest, used = [], [], 0
    for score, it in rows:
        block = f"### [{KINDS[it['kind']]}] {it['title']} [{', '.join(it['tags'])}]\n{it['body']}"
        if used + len(block) <= budget and (score > 0 or used < budget // 3):
            full.append(block)
            used += len(block)
        else:
            rest.append(it["title"])
    out = "\n\n".join(full)
    if rest:
        out += "\n\n### További tudás (csak a címek; ha kell a részlet, kérdezd meg a tulajdonost vagy mondd ki, hogy nincs előtted)\n" + "\n".join("- " + t for t in rest[:120])
    return out


def seed():
    """Első indítás: csak a beállításhoz szükséges kérdések. Cégadat, termék, ár és szabály nincs: ezeket a használó adja meg."""
    d = _S.load()
    if d.get("seeded"):
        return

    def mark(x):
        x["seeded"] = True
    _S.update(mark)
    upsert("style", "Megszólítás és zárás (magyar levelek)", "Adja meg, hogyan kezdődjenek és záruljanak a levelei. Az alábbi mezők üresen nem írnak elő semmit.",
           tags=["megszólítás", "levél"], data=dict(_STYLE_DEFAULT), author="zero", system=True)
    for t, b, tags in (("Mi a cége, és mit csinál?", "Név, székhely, elérhetőség, szerep. A beallitas.json fájlban is töltse ki.", ["cég"]),
                       ("Milyen termékeket vagy szolgáltatásokat ajánl?", "Pontos nevek, tulajdonságok, kinek való. Az árakat is itt adja meg, ha a rendszer tudhat róluk.", ["termék", "ár"]),
                       ("Milyen szabályok vonatkozzanak a levelekre?", "Hangnem, kötelező elemek, tiltott szavak. A Tudás és szabályok oldalon vegye fel őket.", ["levél"]),
                       ("Melyik naptárat használja?", "A meeting-foglaláshoz kell: Google Naptár (kapcsolható az Integrációknál) vagy emailes meghívó.", ["naptár", "meeting"]),
                       ("Milyen hosszú legyen egy meeting, és mikor érhető el?", "Például: 30 perc, hétköznap 9:00 és 17:00 között.", ["naptár", "meeting"]),
                       ("Hány levél mehet ki naponta?", "Adja meg a napi korlátot.", ["küldés", "korlát"])):
        upsert("question", t, b, tags=tags, author="zero", system=True)
