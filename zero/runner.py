"""Az agentek tényleges munkája: minden agent a saját agency-agents promptjával, a Zero-memóriával (cégadatok, szabályok, stílus, playbook) és a feladattal fut,
és JSON-t ad vissza. A Claude-hívás a llm.py-n át megy (eszköz nélkül, keretvédelemmel). A kimenet soha nem hajt végre semmit: javaslat, jegyzet vagy engedélykérés lesz.

Írásstílus (minden agentnek): rövid, konkrét mondatok, nincs töltelék és üres frázis, nincs gondolatjel, nincs "nem X, hanem Y" szerkezet, nincs felesleges határozószó.
"""
import json
import re

from . import approvals, engine, library, llm, memory, notes, pipeline, registry, settings, stats
from .roster import ROSTER

STYLE = ("ÍRÁSSTÍLUS: rövid, konkrét mondatok. Nincs töltelék, nincs üres frázis, nincs gondolatjel (— –), nincs 'nem X, hanem Y' szerkezet, nincs sablonos nyitás. "
         "Magázd a tulajdonost. Ne találj ki adatot: ha valami nincs a megadott anyagban, mondd ki, hogy nincs.")


def _lib(agent_id, chars=3000):
    base = next((a for a in ROSTER if a["id"] == agent_id), None)
    return "\n".join(library.prompt_for(f, chars) for f in (base["lib"] if base else []))[:chars * 2]


def run(agent_id, task, context="", timeout=240):
    """Vissza: {"ok": True, "data": {...}} vagy {"ok": False, "msg"}. A feladat a megadott JSON-sémát adja vissza (a task szövege írja le)."""
    a = registry.get(agent_id)
    if not a or not a["enabled"]:
        return {"ok": False, "msg": "Ez az agent szünetel."}
    registry.set_status(agent_id, "working", task[:80])
    try:
        prompt = (f"Te {a['name']} vagy ({a['title']}), a tulajdonos üzleti asszisztens rendszerének tagja. {a['about']}\n\n"
                  f"SZAKMAI ALAP (módszertan, a Zero-szabályok mindig előbbre valók):\n{_lib(agent_id)}\n\n"
                  f"ZERO-MEMÓRIA (a cég adatai, szabályok, playbook, stílus):\n{memory.prompt_block()[:6000]}\n\n{STYLE}\n\n"
                  f"HELYZET:\n{context[:4000]}\n\nFELADAT:\n{task}\n\nKizárólag egy JSON objektumot adj vissza.")
        return llm.ask_json(prompt, timeout=timeout)
    finally:
        registry.set_status(agent_id, "idle", "")


def snapshot():
    d = stats.dashboard()
    return json.dumps({"kpi": d["kpi"], "tölcsér": {f["label"]: f["value"] for f in d["funnel"]}, "nap": d["settings"]["day"], "cél_ügyfél": d["settings"]["goal_customers"],
                       "iparágak": pipeline.counts()["by"]["category"], "országok": pipeline.counts()["by"]["country"]}, ensure_ascii=False)


def ideas(n=4):
    """Növekedés-agent: új ötletek az ügyfélszerzéshez és a skálázáshoz. Jegyzetként kerülnek a falra (javaslat, a tulajdonos dönt)."""
    r = run("zero", f"Adj legfeljebb {n} konkrét, végrehajtható ötletet az ügyfélszerzés és az üzlet skálázása érdekében (új település, új iparág, új ajánlat, jobb levél, új csatorna). "
                      'Minden ötlethez írj egy rövid indoklást a számokból, és ha Zero parancsként ki tudja adni, a parancsot is. '
                      'Formátum: {"ideas": [{"text": "...", "action": "Zero-parancs vagy üres"}]}', snapshot())
    if not r["ok"]:
        return r
    added = 0
    for it in (r["data"].get("ideas") or [])[:n]:
        res = notes.add(str(it.get("text", "")), "idea", author="zero", agent="zero", key="idea:" + re.sub(r"\W+", "", str(it.get("text", ""))[:40].lower()), action=it.get("action"))
        added += 1 if res.get("ok") and not res.get("duplicate") else 0
    return {"ok": True, "added": added}


def insights():
    """Elemző-agent: mit lát hibásnak vagy lassúnak a számokban (jegyzet: hiba vagy teendő)."""
    r = run("analyst", "Nézd át a számokat, és írj legfeljebb 3 észrevételt arról, ami hibás, lassú vagy kihasználatlan a rendszerben. "
                       'Formátum: {"items": [{"text": "...", "kind": "bug|todo|idea"}]}', snapshot())
    if not r["ok"]:
        return r
    added = 0
    for it in (r["data"].get("items") or [])[:3]:
        k = it.get("kind") if it.get("kind") in ("bug", "todo", "idea") else "idea"
        res = notes.add(str(it.get("text", "")), k, author="analyst", agent="analyst", key="ins:" + re.sub(r"\W+", "", str(it.get("text", ""))[:40].lower()))
        added += 1 if res.get("ok") and not res.get("duplicate") else 0
    return {"ok": True, "added": added}


def research(lead_id):
    """Kutató-agent: rövid cégkép a weboldal alapján (mivel foglalkoznak, mire lehet szükségük, mire érdemes építeni a levélben)."""
    lead = pipeline.get(lead_id)
    if not lead:
        return {"ok": False, "msg": "Nincs ilyen lead."}
    from . import web_email
    site = web_email.site_summary(lead.get("website") or lead.get("domain") or "")
    r = run("researcher", 'Írj rövid cégképet (legfeljebb 6 mondat): mivel foglalkoznak, kik a vendégeik, melyik termék vagy szolgáltatás illik hozzájuk a tudás alapján, és mit érdemes említeni a levélben. '
                          'Csak a megadott weboldal-kivonatra támaszkodj. Formátum: {"brief": "..."}',
            json.dumps({"lead": {k: lead.get(k) for k in ("name", "city", "category", "website")}, "weboldal": {k: site.get(k) for k in ("title", "description", "headings", "text")}}, ensure_ascii=False))
    if not r["ok"]:
        return r
    brief = str(r["data"].get("brief", "")).strip()[:1200]
    pipeline.update(lead_id, notes=brief)
    return {"ok": True, "brief": brief}


# ---- Válaszok ----

def lang_of(text):
    t = (text or "").lower()
    if re.search(r"[őű]|\b(?:köszön\w*|üdv\w*|tisztelt|kérem|szeretném|nincs|igen|nem|jó napot|szia|ajánlat\w*|levél\w*|érdekel\w*|szívesen|kedves|megkaptam|fizet\w*|köszi)\b", t):
        return "hu"
    if re.search(r"\b(?:the|and|thank|please|hello|we|you|your)\b", t) and not re.search(r"[áäčďéíĺľňóôŕšťúýž]", t):
        return "en"
    return "sk"


def replies_list(limit=30):
    d = engine.get("/api/replies", ttl=5.0)
    out = []
    for r in (d.get("items") or []):
        if r.get("kind") != "reply" or r.get("purged"):
            continue
        out.append({"id": r.get("id"), "from": r.get("from"), "addr": r.get("from_addr"), "subject": r.get("subject"), "at": r.get("at"), "body": (r.get("body") or "")[:1500],
                    "answered": bool(r.get("answers")), "decline": bool(r.get("decline")), "lang": lang_of(r.get("body")),
                    "intent": ((r.get("review") or {}).get("intent") or "")[:120]})
    out.sort(key=lambda x: -(x["at"] or 0))
    return out[:limit]


def agent_for(reply_id):
    from . import markets
    rep = next((r for r in replies_list(100) if r["id"] == reply_id), None)
    return markets.reply_agent(markets.of_email(rep["addr"], rep["body"])) if rep else "replier"


def reply_proposal(reply_id):
    """Válaszoló-agent: válaszjavaslat a levél nyelvén. A javaslat engedélykérésként jelenik meg, a küldést a meglévő motor végzi (késleltetéssel, védelmekkel)."""
    rep = next((r for r in replies_list(100) if r["id"] == reply_id), None)
    if not rep:
        return {"ok": False, "msg": "Nincs ilyen levél."}
    lang = {"hu": "magyarul", "sk": "szlovákul", "en": "angolul"}[rep["lang"]]
    ag = agent_for(reply_id)
    r = run(ag, f"Írj választ erre az ügyfél-levélre {lang}, magázó formában. Reagálj az ügyfél saját szavaira, kérdésre konkrét választ adj. Ha érdeklődik: köszönd meg, és kérd el az egyéni ajánlathoz kellő adatokat "
                       "(amit a tudás szerint kérni kell). Árat, tarifát, százalékot ne írj; ha az ügyfél ezt kéri, "
                       'a válasz szerint a tulajdonos dolgozza ki az egyéni ajánlatot. Aláírás nélkül. Formátum: {"intent": "érdeklődő|kérdés|nem most|nem kér|egyéb", "body": "..."}',
            json.dumps({"feladó": rep["from"], "tárgy": rep["subject"], "levél": rep["body"]}, ensure_ascii=False))
    if not r["ok"]:
        return r
    body = str(r["data"].get("body", "")).strip()
    if len(body) < 20:
        return {"ok": False, "msg": "A javaslat túl rövid lett, próbálja újra."}
    sub = approvals.submit("email.send_reply", ag, f"Válasz: {rep['from'] or rep['addr']}", f"Tárgy: {rep['subject']}\n\n{body}", {"reply_id": reply_id, "body": body}, "reply.send")
    return {"ok": sub["ok"], "msg": sub["msg"], "intent": r["data"].get("intent", "")}


def _send_reply(p):
    r = engine.post("/api/reply/send", {"id": p["reply_id"], "body": p["body"], "confirm": True})
    return {"ok": bool(r.get("ok")), "msg": r.get("msg") or ("A válasz ütemezve, a motor a megszokott késleltetéssel küldi." if r.get("ok") else "A motor nem fogadta el a választ.")}


approvals.register("reply.send", _send_reply)
