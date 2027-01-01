"""Egyesített Kimenő levelek: a magyar (Zero) és a szlovák (AGY motor) levelek egy listában, piaccal, állapottal és iparággal, hogy szűrhetők legyenek."""
import time

from . import hu_writer, mailer, pipeline

STATES = {"checking": "AGY ellenőrzi", "approved": "Jóváhagyva", "sending": "Küldés alatt", "sent": "Elküldve", "delivered": "Kézbesítve",
          "bounced": "Visszapattant", "discarded": "Elvetve", "unsure": "Nem biztos, hogy elment"}


def _lead_category(addr, domain=""):
    a = str(addr or "").lower()
    dom = str(domain or a.split("@")[-1]).lower().removeprefix("www.")
    try:
        for l in pipeline.list_leads(limit=1000):
            if str(l.get("email", "")).lower() == a or (l.get("domain") and str(l["domain"]).lower().removeprefix("www.") == dom):
                return l.get("category", "")
    except Exception:
        pass
    return ""


def _state(status, sent_at, bounced, delivered, approved=False):
    if bounced:
        return "bounced"
    if status == "sent":
        return "delivered" if (delivered or (sent_at and time.time() - sent_at > 480)) else "sent"
    if status == "draft" and approved:
        return "approved"
    return status if status in STATES else ("checking" if status == "draft" else "draft")   # nincs Piszkozat/Tervezett: a megírt levelet az AGY ellenőrzi, csak az ő jóváhagyása után lesz Jóváhagyva


def _wait_label(market, checked=True):
    """Jóváhagyott levélnél: mikor megy el. Napi keret vagy kikapcsolt piac esetén a dátummal."""
    from . import autopilot
    if not autopilot.market_enabled(market):
        return "Jóváhagyva, a piac ki van kapcsolva, bekapcsolásig vár"
    if mailer.sent_today() >= mailer.DAILY_CAP:
        return "Jóváhagyva, elküldés: " + mailer.next_send_label()
    return "Jóváhagyva, küldésre vár"


def _check_label(d):
    """Mi történik most a még nem jóváhagyott levéllel (valós állapot, nem általános szöveg)."""
    rv = d.get("review") or {}
    st = rv.get("status")
    rnd = int(rv.get("round") or 0)
    if st == "rewriting":
        return f"Az író a szabályok szerint javítja (kör {rnd}), utána az AGY újra átnézi"
    if st == "asked":
        return "Önre vár: kérdés a Jóváhagyás fülön, az AGY nem tudta egyedül eldönteni"
    if st == "pending":
        return "Az AGY átnézésre vár a sorban, jóváhagyás után automatikusan ütemezi a küldést"
    return "Az AGY átnézi, jóváhagyás után automatikusan ütemezi a küldést"


def build(host_module=None):
    """Vissza: [{key, market, source, id, company, to, subject, body, state, state_label, category, at, wait, error}] legújabb elöl."""
    bad = set()
    try:
        bad = mailer.bounced_cached()
    except Exception:
        pass
    out = []
    for x in hu_writer.list_outbox():
        to = str(x.get("to", "")).lower()
        bounced = bool(x.get("bounced")) or to in bad
        st = _state(x["status"], x.get("sent_at"), bounced, x.get("delivered"))
        if st == "draft":
            continue
        out.append({"key": "hu:" + x["id"], "market": "HU", "source": "hu", "id": x["id"], "company": x.get("company", ""), "to": x.get("to", ""), "subject": x.get("subject", ""),
                    "body": x.get("body", ""), "status": x["status"], "state": st, "state_label": STATES.get(st, st), "category": _lead_category(x.get("to", "")),
                    "at": x.get("sent_at") or x.get("created", 0), "wait": (x.get("wait", "") if st != "approved" else _wait_label("HU", x["status"] == "approved")), "error": x.get("error", ""), "editable": x["status"] in ("draft", "approved"),
                    "delivered": bool(x.get("delivered")), "bounced": bounced})
    E = host_module
    if E is not None:
        try:
            with E.DRAFT_LOCK:
                data = dict(E._drafts_load())
            for key, d in data.items():
                try:
                    if int(d.get("deal") or 0) >= 900000:           # lánc- és próbalevelek nem a kimenő levelek
                        continue
                except (TypeError, ValueError):
                    pass
                if d.get("status") in ("trashed", "purged"):
                    continue
                to = str(d.get("to", "")).lower()
                bounced = to in bad
                approved = ((d.get("review") or {}).get("status") == "approved")
                st = _state(d.get("status"), d.get("sent_at"), bounced, False, approved)
                if st == "draft":
                    continue
                out.append({"key": "sk:" + str(key), "market": "SK", "source": "sk", "id": str(key), "company": d.get("company") or d.get("name", ""), "to": d.get("to", ""),
                            "subject": d.get("subject", ""), "body": d.get("body", ""), "status": d.get("status", ""), "state": st, "state_label": STATES.get(st, st),
                            "category": _lead_category(d.get("to", ""), d.get("domain", "")), "at": d.get("sent_at") or d.get("created", 0), "wait": (_wait_label("SK") if st == "approved" else (_check_label(d) if st == "checking" else "")),
                            "error": d.get("error", ""), "editable": False, "delivered": st == "delivered", "bounced": bounced})
        except Exception:
            pass
    out.sort(key=lambda m: -(m.get("at") or 0))
    return out
