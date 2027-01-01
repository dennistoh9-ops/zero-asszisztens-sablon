"""A dashboard számai: tölcsér, KPI-k, agent-csapat, élő tevékenység, motor-állapot, keret. Egyetlen hívás, hogy a felület gyorsan frissüljön.

Amit a rendszer nem tud (nincs adat), azt None-nal adja, és a felület "–"-t mutat: soha nem találunk ki számot."""
import time

from . import approvals, engine, events, hu_writer, meetings, notes, pipeline, registry, settings, tasks


def funnel(c, eng):
    """Egyesített tölcsér: Zero új leadjei + a meglévő Ügynök-tér (AGY) eddigi leadjei. Egyedi cégek/címek, nem levélszámok."""
    by = c["by"]["status"]
    zero_email = sum(by.get(s, 0) for s in ("email_found", "drafted", "handed", "contacted", "replied", "meeting", "customer"))
    zero_sent = len({(x.get("to") or "").lower() for x in hu_writer.list_outbox("sent")})
    found = c["counters"].get("found", 0) + (eng.get("leadek") or 0)
    qualified = c["total"] + (eng.get("leadek") or 0)
    with_email = zero_email + (eng.get("leadek_email") or 0)
    sent = zero_sent + (eng.get("megkeresett") or 0)
    replied = eng.get("valaszolt_egyedi") or 0
    meets = len([m for m in meetings.list_all() if m["status"] in ("booked", "done")])
    cust = settings.public()["customers"]
    return [
        {"key": "found", "label": "Megtalált", "value": found},
        {"key": "qualified", "label": "Jó esélyű", "value": qualified},
        {"key": "email", "label": "Email megvan", "value": with_email},
        {"key": "sent", "label": "Megkeresve", "value": sent},
        {"key": "replied", "label": "Válaszolt", "value": replied},
        {"key": "meeting", "label": "Meeting", "value": meets},
        {"key": "customer", "label": "Ügyfél", "value": cust},
    ]


def dashboard():
    c = pipeline.counts()
    eng = engine.summary()
    st = settings.public()
    outbox = hu_writer.list_outbox()
    now = time.time()
    day0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    leads_today = sum(1 for d, n in c["per_day"].items() if d == time.strftime("%Y-%m-%d"))
    agents = []
    for a in registry.all_agents():
        agents.append({"id": a["id"], "name": a["name"], "title": a["title"], "kind": a["kind"], "color": a["color"], "icon": a["icon"], "about": a["about"],
                       "enabled": a["enabled"], "state": a["status"]["state"], "task": a["status"]["task"], "last": a["status"]["last"],
                       "since": a["status"]["since"], "perms": a["perms"], "aliases": a["aliases"]})
    if eng.get("online"):                                   # a motor sávjai: ha vár feladat, dolgozik
        busy = eng.get("fuggo_feladat", 0) > 0
        for a in agents:
            if a["id"] == "agy" and busy and a["state"] == "idle":
                a["task"] = f"Szabad. {eng['fuggo_feladat']} feladat vár a sorban (levélírás vagy átnézés)"     # a sorban álló feladatot a megfelelő agent veszi fel; ez nem a napi keretre váró jóváhagyott levelek száma
    else:
        for a in agents:
            if a["id"] in ("agy", "agy2"):
                a["state"] = "offline"
    try:
        from . import health
        for i in health.check()["issues"]:
            for a in agents:
                if a["id"] == i["agent_id"]:
                    a["state"], a["task"] = "offline", i["reason"]
    except Exception:
        pass
    meets = meetings.list_all()
    upcoming = [m for m in meets if m["status"] in ("booked", "requested", "proposed")][:8]
    return {
        "now": now, "settings": st, "engine": eng, "autopilot": __import__("zero.autopilot", fromlist=["public"]).public(), "health": __import__("zero.health", fromlist=["check"]).check(),
        "kpi": {"leads": c["total"] + (eng.get("leadek") or 0), "leads_today": leads_today,
                "emails": sum(v for k, v in c["by"]["status"].items() if k in ("email_found", "drafted", "handed", "contacted", "replied", "meeting", "customer")) + (eng.get("leadek_email") or 0),
                "sent_today": __import__("zero.mailer", fromlist=["sent_today"]).sent_today(),          # magyar + szlovák, a visszapattant levelek nélkül (a napi 20-as korlát ezt számolja)
                "outbox": sum(1 for x in outbox if x["status"] == "draft"), "meetings": len([m for m in meets if m["status"] in ("booked", "requested", "proposed")]),
                "replies": eng.get("valaszok"), "customers": st["customers"], "revenue": st["revenue"], "approvals": approvals.pending_count(), "notes": notes.open_count(), "questions": __import__("zero.questions", fromlist=["open_count"]).open_count()},
        "pending": [{k: r[k] for k in ("id", "label", "title", "agent", "created")} for r in approvals.list_requests("pending")[:4]],
        "notes": [n for n in notes.list_notes("open")[:5]],
        "funnel": funnel(c, eng), "by": c["by"], "per_day": c["per_day"], "agents": agents, "meetings": upcoming,
        "tasks": [{k: t[k] for k in ("id", "agent", "title", "status", "progress", "msg", "created")} for t in tasks.list_recent(12)],
        "events": events.since(max(0, events.last_seq() - 40)), "seq": events.last_seq(),
    }


def speech_summary():
    """Rövid, kimondható összefoglaló (a főfőnök válasza és a hang). Csak valós számok."""
    d = dashboard()
    k, e = d["kpi"], d["engine"]
    parts = [f"A rendszerben {k['leads']} lead van, ebből {k['emails']}-nak megvan az emailje."]
    if e.get("online"):
        parts.append(f"Ma {e.get('kuldve_ma', 0)} szlovák levél ment ki az AGY-n át, összesen {e.get('kuldve_osszes', 0)}, {e.get('valaszok', 0)} válasz érkezett.")
    else:
        parts.append("Az AGY most nem érhető el.")
    if k["outbox"]:
        parts.append(f"{k['outbox']} magyar levél vár jóváhagyásra.")
    if k["meetings"]:
        parts.append(f"{k['meetings']} meeting van a naptárban.")
    parts.append(f"Ügyfél: {k['customers']}, a cél {d['settings']['goal_customers']}. Ma a(z) {d['settings']['day']}. nap.")
    return " ".join(parts)
