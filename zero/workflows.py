"""A munkások tényleges feladatai: lead-keresés (Felderítő), minősítés (Minősítő), email-keresés, levél-előkészítés (Levélíró HU / AGY), fájl-import (Iratkezelő)."""
import re

from . import approvals, engine, events, files, hu_rules, hu_writer, leads_osm, llm, mailer, pipeline, registry, settings
from .tasks import Task

AUTO_OUTREACH_MAX_D7 = 99                              # e fölött a keresés nem ír magától leveleket (a tulajdonos: a keretet a végéig használjuk)
DRAFT_LIMIT = 100                                      # keresésenként legfeljebb ennyi levelet ír meg automatikusan (a Claude-keret védelme)
MAX_LEADS = 100


def country_of(lead):
    """A lead országa: a megadott, különben az email- vagy weboldal-végződés, a telefon előhívó."""
    if lead.get("country") in ("HU", "SK"):
        return lead["country"]
    blob = (lead.get("website", "") + " " + lead.get("email", "")).lower()
    if re.search(r"\.hu\b", blob):
        return "HU"
    if re.search(r"\.sk\b", blob):
        return "SK"
    ph = re.sub(r"[^\d+]", "", lead.get("phone", ""))
    if ph.startswith(("+36", "0036")):
        return "HU"
    if ph.startswith(("+421", "00421")):
        return "SK"
    return ""


def outreach(lead_id, task=None, force_send=False):
    """Egy lead megkeresése. SK: átadás a motornak (AGY írja, az Ügynök-tér ellenőrzi és küldi); HU: Zero magyar levele a Kimenő fülre.
    Vissza: (siker, emberi üzenet)."""
    lead = pipeline.get(lead_id)
    if not lead:
        return False, "Nincs ilyen lead."
    if not lead.get("email"):
        return False, f"{lead['name']}: nincs email cím, ezért nem tudom megkeresni."
    from . import emailcheck
    chk = emailcheck.check(lead["email"])
    if chk["state"] == "invalid":
        pipeline.update(lead_id, status="bad_email", email="", email_source=f"hibás cím volt: {lead['email']} ({chk['reason']})")
        events.emit("warn", f"{lead['name']}: nem küldök levelet, mert {chk['reason']}. A leadet jelöltem, új emailt kell keresni.", agent="compliance", level="warn")
        return False, f"{lead['name']}: {chk['reason']}."
    if chk["state"] == "unknown":
        return False, f"{lead['name']}: {chk['reason']}. Próbálja meg pár perc múlva."
    country = country_of(lead)
    if country == "SK":
        sub = approvals.submit("email.send_new", "sender", f"Levél: {lead['name']} ({lead['email']})",
                               f"Szlovák levél az AGY-val: {lead['name']}, {lead.get('category', '')}, {lead.get('city', '')}. Pontszám: {lead.get('score')}.",
                               {"lead_id": lead_id, "web": lead.get("website", ""), "email": lead["email"], "company": lead["name"],
                                "note": f"Zero lead ({lead.get('category', '')}, {lead.get('city', '')}). Elemezd a weboldalt, személyes, problémamegoldó levél."}, "engine.handoff")
        if not sub["ok"]:
            return False, f"{lead['name']}: {sub['msg']}"
        return True, f"{lead['name']}: " + ("engedélykérés az Engedélyeknél." if sub["mode"] == "ask" else sub["msg"])
    if country == "HU" or not country:
        if registry.can("writer_hu", "email.draft") == "off":
            return False, "A magyar Levélíró ki van kapcsolva."
        if task:
            task.say(f"{lead['name']}: átnézem a weboldalát, és magyar levelet írok.")
        d = hu_writer.draft_for(lead)
        if not d["ok"]:
            return False, f"{lead['name']}: {d['msg']}"
        rec = hu_writer.save_draft(lead, d["subject"], d["body"], d.get("plan"))
        pipeline.update(lead_id, status="drafted")
        sub = approvals.submit("email.send_new", "sender", f"Magyar levél: {lead['name']} ({lead['email']})", f"Tárgy: {d['subject']}\n\n{d['body']}",
                               {"oid": rec["id"], "lead_id": lead_id}, "mail.hu_send")
        if not sub["ok"]:
            return False, f"{lead['name']}: {sub['msg']}"
        return True, f"{lead['name']}: a magyar levél kész, " + ("az Engedélyeknél és a Kimenő fülön vár jóváhagyásra." if sub["mode"] == "ask" else sub["msg"])
    return False, f"{lead['name']}: nem tudom az országot."


def scout(task: Task, cities, category_text, n=30, auto_outreach=True):
    """cities: [(megjelenített név, keresett név, ország)]. Keresés, minősítés, email-keresés, levél-előkészítés."""
    totals = {"found": 0, "added": 0, "emails": 0, "mailed": 0}
    failures = []
    cat = leads_osm.find_category(category_text)
    cat_label = cat[0] if cat else category_text
    known, blocked = engine.known_contacts()
    for ci, (disp, query, country) in enumerate(cities):
        task.progress(5 + 70 * ci // max(1, len(cities)), f"Keresek: {disp}, {cat_label}.")
        res = leads_osm.search(query, category_text, country, limit=n)
        if not res["ok"]:
            task.say(res["msg"], level="warn")
            failures.append(res["msg"])
            continue
        totals["found"] += len(res["leads"])
        r = pipeline.add_many(res["leads"], known=known, blocked=blocked)
        totals["added"] += r["added"]
        events.emit("lead", f"{disp}: {len(res['leads'])} találat, {r['added']} jó esélyű lead bekerült ({r['rejected']} kizárva).", agent="scout" if country == "HU" else "scout_sk")
        ids = r["ids"][:n]
        need = [i for i in ids if not pipeline.get(i).get("email")]
        if need:
            task.say(f"{disp}: emailt keresek {len(need)} cég weboldalán.", kind="task")
            got = pipeline.enrich_emails(need, progress=lambda a, b, c: task.progress(5 + 70 * ci // max(1, len(cities)) + 20 * a // max(1, b)))
            totals["emails"] += got
        have = [i for i in ids if pipeline.get(i).get("email")]
        used = llm.weekly_used()
        if auto_outreach and have and used is not None and used >= AUTO_OUTREACH_MAX_D7:
            events.emit("warn", f"A heti Claude-keret {round(used)}%-on áll, ezért a leveleket nem írom meg magamtól (az üzlet keretét védem). "
                               f"A leadek elmentve, a Leadek fülön a Megkeresés gombbal indíthatja, vagy a nullázódás után.", agent="zero", level="warn")
            auto_outreach_now = False
        else:
            auto_outreach_now = auto_outreach
        if auto_outreach_now and have:
            have.sort(key=lambda i: -pipeline.get(i).get("score", 0))
            for lid in have[:DRAFT_LIMIT]:
                ok, msg = outreach(lid, task)
                totals["mailed"] += 1 if ok else 0
                events.emit("mail" if ok else "warn", msg, agent="writer_hu" if country_of(pipeline.get(lid)) != "SK" else "writer_sk")
    if failures and not totals["found"]:
        return "Nem sikerült: " + failures[0]
    return (f"Kész: {totals['found']} találat, {totals['added']} jó esélyű új lead, {totals['emails']} új email. "
            + (f"{totals['mailed']} levél előkészítve/átadva." if auto_outreach else "Az emailes leadek az AGY sorába kerültek, ő sorban megírja és kiküldi a leveleket."))


def import_file(task: Task, name, data):
    task.say(f"Elolvasom a fájlt: {name}")
    r = files.read_bytes(name, data)
    if not r["ok"]:
        raise_msg = r["msg"]
        events.emit("warn", f"{name}: {raise_msg}", agent="files", level="warn")
        return raise_msg
    task.result(kind=r["kind"], chars=len(r["text"]), meta=r.get("meta", {}))
    if r.get("rows"):
        found, why = files.leads_from_rows(r["rows"])
        if not found:
            return why or "Nem találtam benne leadet."
        for l in found:
            l.setdefault("source", "fájl")
            l["country"] = country_of(l)
        known, blocked = engine.known_contacts()
        res = pipeline.add_many(found, min_score=0, known=known, blocked=blocked)
        return f"{name}: {len(found)} sor, {res['added']} új lead bekerült, {res['duplicate']} már megvolt, {res['rejected']} kizárva."
    return f"{name}: elolvastam ({len(r['text'])} karakter). Kérdezzen róla, vagy mondja meg, mit kezdjek vele."


# ---- Végrehajtók (az engedélykérések jóváhagyása után futnak) ----

def _exec_handoff(p):
    from . import emailcheck
    if p.get("email"):
        chk = emailcheck.check(p["email"])
        if not chk["ok"]:
            return {"ok": False, "msg": f"Nem adom át: {chk['reason']}."}
    live = settings.get()["live_send"]
    r = engine.send_target(web=p.get("web", ""), email=p.get("email", ""), company=p.get("company", ""), note=p.get("note", ""), send=live)
    if r.get("offline"):
        return {"ok": False, "msg": "Az AGY most nem érhető el, a kérés nem ment át."}
    if not r.get("ok"):
        return {"ok": False, "msg": r.get("msg") or "Az AGY nem fogadta el."}
    if p.get("lead_id"):
        pipeline.update(p["lead_id"], status="handed")
    return {"ok": True, "msg": "Átadtam az AGY-nak" + (": megírja és kiküldi, ha minden ellenőrzés rendben." if live else ": megírja, és jóváhagyásra vár (az élő küldés ki van kapcsolva).")}


def _exec_hu_send(p):
    item = next((x for x in hu_writer.list_outbox() if x["id"] == p.get("oid")), None)
    if not item or item["status"] in ("sent", "discarded"):
        return {"ok": False, "msg": "A levél már nincs a sorban."}
    pr = hu_rules.problems(item["subject"], item["body"], plan=item.get("offer"))
    if pr:
        return {"ok": False, "msg": "A levél még nem felel meg a szabályoknak: " + pr[0]}
    hu_writer.set_status(item["id"], "approved")
    if not settings.get()["live_send"]:
        return {"ok": True, "msg": "Jóváhagyva. Az élő küldés ki van kapcsolva, ezért a levél a Kimenő fülön vár a kapcsoló bekapcsolására."}
    from . import autopilot
    autopilot.send_now(item["id"])                            # egyetlen út: a jóváhagyott levelet a Kiküldő azonnal küldi (szünet / napi korlát esetén ő próbálja újra)
    return {"ok": True, "msg": "Jóváhagyva, a Kiküldő azonnal küldi."}


def _exec_scout(p):
    from . import tasks
    cities = [tuple(c) for c in p["cities"]]
    tasks.submit(p.get("agent") or ("scout" if (cities and cities[0][2] == "HU") else "scout_sk"), p.get("title", "Lead-keresés"), lambda t: scout(t, cities, p["text"], int(p.get("n", 30)), auto_outreach=False), params={"n": int(p.get("n", 30))})
    return {"ok": True, "msg": "A keresés elindult."}


approvals.register("engine.handoff", _exec_handoff)
approvals.register("mail.hu_send", _exec_hu_send)
approvals.register("scout.run", _exec_scout)
