"""Lead-tár és tölcsér. Minden lead egy rekord, az állapota előre halad: found -> qualified -> email_found -> drafted/handed -> contacted -> replied -> meeting -> customer.

Duplikáció-védelem: ugyanaz a weboldal, email, OSM-azonosító vagy (név + város) nem kerül be kétszer.
"""
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import events, qualify, web_email
from .store import Store

STATUSES = ["found", "qualified", "email_found", "no_email", "drafted", "handed", "contacted", "replied", "meeting", "customer", "lost", "rejected"]
LABELS = {"found": "Megtalálva", "qualified": "Minősítve", "email_found": "Email megvan", "no_email": "Nincs email", "drafted": "Levél kész",
          "handed": "Átadva az AGY-nak", "contacted": "Megkeresve", "replied": "Válaszolt", "meeting": "Meeting", "customer": "Ügyfél",
          "lost": "Elveszett", "rejected": "Kizárva"}
_S = Store("leads.json", {"items": {}, "counters": {}})
_LOCK = threading.RLock()


def _key_set(l):
    keys = set()
    d = qualify.domain_of(l.get("website", ""))
    if d and not any(d.endswith(x) for x in qualify.SOCIAL):
        keys.add("d:" + d)
    if l.get("email"):
        keys.add("e:" + l["email"].lower())
    if l.get("osm_id"):
        keys.add("o:" + l["osm_id"])
    if l.get("name") and l.get("city"):
        keys.add("n:" + re.sub(r"\W+", "", l["name"].lower()) + "|" + re.sub(r"\W+", "", l["city"].lower()))
    return keys


def _index(items):
    idx = {}
    for lid, it in items.items():
        for k in _key_set(it):
            idx[k] = lid
    return idx


def bump(counter, n=1):
    _S.update(lambda d: d["counters"].__setitem__(counter, d["counters"].get(counter, 0) + n))


def add_many(leads, min_score=45, known=(), blocked=()):
    """Minősíti és bevesz egy lead-listát. Vissza: {"added", "rejected", "duplicate", "ids": [...]}"""
    chains = qualify.chain_domains_in(leads)
    added, rejected, dup, ids = 0, 0, 0, []
    with _LOCK:
        data = _S.load()
        idx = _index(data["items"])
        for l in leads:
            q = qualify.score(l, blocked_domains=blocked, blocked_emails=blocked, known=known, chain_domains=chains)
            if q["reject"] or q["score"] < min_score:
                rejected += 1
                continue
            if _key_set(l) & set(idx):
                dup += 1
                continue
            lid = uuid.uuid4().hex[:12]
            rec = dict(l, id=lid, score=q["score"], tier=q["tier"], reasons=q["reasons"], created=time.time(), updated=time.time(), notes="", history=[],
                       domain=qualify.domain_of(l.get("website", "")), status="email_found" if l.get("email") else "qualified",
                       email_source="osm" if l.get("email") else "")
            data["items"][lid] = rec
            for k in _key_set(rec):
                idx[k] = lid
            added += 1
            ids.append(lid)
        data["counters"]["rejected"] = data["counters"].get("rejected", 0) + rejected
        data["counters"]["found"] = data["counters"].get("found", 0) + len(leads)
        _S.save(data)
    return {"added": added, "rejected": rejected, "duplicate": dup, "ids": ids}


def get(lid):
    return _S.load()["items"].get(lid)


def update(lid, **fields):
    with _LOCK:
        data = _S.load()
        it = data["items"].get(lid)
        if not it:
            return None
        if "status" in fields and fields["status"] != it.get("status"):
            it.setdefault("history", []).append({"t": time.time(), "from": it.get("status"), "to": fields["status"]})
            it["history"] = it["history"][-30:]
        it.update(fields)
        it["updated"] = time.time()
        _S.save(data)
        return dict(it)


def _public(it):
    keys = ("id", "name", "website", "domain", "email", "phone", "address", "city", "country", "category", "score", "tier", "status", "reasons",
            "created", "updated", "notes", "email_source", "contact")
    return {k: it.get(k) for k in keys if k in it}


def list_leads(country="", tier="", status="", category="", q="", sort="score", limit=300):
    out = []
    ql = (q or "").strip().lower()
    for it in _S.load()["items"].values():
        if country and it.get("country") != country:
            continue
        if tier and it.get("tier") != tier:
            continue
        if status and it.get("status") != status:
            continue
        if category and it.get("category") != category:
            continue
        if ql and ql not in " ".join(str(it.get(k, "")) for k in ("name", "email", "website", "city", "category", "phone")).lower():
            continue
        out.append(it)
    keyf = {"score": lambda x: -x.get("score", 0), "new": lambda x: -x.get("created", 0), "name": lambda x: x.get("name", "").lower()}.get(sort, lambda x: -x.get("score", 0))
    out.sort(key=keyf)
    return [_public(x) for x in out[:max(1, min(int(limit), 1000))]]


def counts():
    data = _S.load()
    by = {"status": {}, "country": {}, "tier": {}, "category": {}}
    try:
        from . import leads_osm
        by["category"] = {c: 0 for c in leads_osm.all_category_labels()}          # minden ismert iparág szerepel a szűrőben, a darabszámmal
    except Exception:
        pass
    perday = {}
    for it in data["items"].values():
        for k in by:
            v = it.get(k) or "-"
            by[k][v] = by[k].get(v, 0) + 1
        day = time.strftime("%Y-%m-%d", time.localtime(it.get("created", 0)))
        perday[day] = perday.get(day, 0) + 1
    return {"total": len(data["items"]), "by": by, "per_day": perday, "counters": dict(data["counters"])}


def enrich_emails(ids, workers=4, progress=None):
    """A weboldalról email keresése azoknak, akiknek nincs. Csak a cég saját tartományán kiírt címet fogadja el, kitalálni nem próbál."""
    todo = [i for i in ids if (get(i) or {}).get("website") and not (get(i) or {}).get("email")]
    found = 0

    def one(lid):
        it = get(lid)
        try:
            r = web_email.scan(it["website"], allow_foreign=False, max_pages=10)
        except Exception:
            return lid, None
        from . import emailcheck
        own = [e["email"] for e in r.get("emails", []) if e.get("own")]
        good = [e for e in own if emailcheck.check(e)["state"] != "invalid"]        # a nem létező tartományú vagy hibás alakú címet eldobjuk
        return lid, (good[0] if good else None)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for n, (lid, em) in enumerate(ex.map(one, todo), 1):
            if em:
                update(lid, email=em, email_source="weboldal", status="email_found")
                found += 1
            else:
                update(lid, status="no_email")
            if progress:
                progress(n, len(todo), found)
    return found
