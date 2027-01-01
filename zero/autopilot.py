"""Autopilot: ami engedélyezett, az megy, megállás nélkül. Ha van engedély, semmi nem áll meg; ha engedélyre vár valami, AZONNAL Telegram.

1. Megkeresés: minden leadnél, akinek van (valid) email címe, azonnal indul a levél (magyar: Levélíró HU, szlovák: AGY). Az engedélyt az approvals dönti el.
2. Lead-keresés: egyetlen kapcsoló (indítás / leállítás). Bekapcsolva iparág és város szerint körbejár (magyar és szlovák piac felváltva), és folyamatosan keres.
3. Engedélykérés: minden függő kérésről azonnal Telegram-üzenet megy (gombokkal), akkor is, ha az értesítési kapcsoló ki lenne kapcsolva.
Egy menet egyszerre egy feladatot indít piaconként, hogy a Claude-keret és a küldési védelmek (napi korlát, 3 perc szünet) ne sérüljenek."""
import threading
import time

from . import approvals, boss, events, leads_osm, llm, pipeline, quota, registry, tasks, workflows
from .store import Store

_S = Store("autopilot.json", {"search_on": False, "done": {}, "current": "", "last_search": 0, "outreach_on": True, "markets": ["HU", "SK"], "industry": "", "last": {}, "backoff": {},
                         "stats": {"searches": 0, "outreach": 0}})
_RETRY = {}                                                   # lead -> mikor próbálható újra (hiba után)
_INFLIGHT = set()
_LOCK = threading.Lock()
READY = ("qualified", "email_found", "found")
SEARCH_EVERY = 25                                             # mp: ennyi időnként néz rá, indíthat-e új keresést
REDO_DAYS = 14
N_PER_SEARCH = 40                                             # egy vármegye/kerület keresésénél ennyi leadig dolgozza fel a találatokat


def _migrate():
    """A régebbi mentésből hiányzó kulcsok pótlása (különben a keresés csendben megállna)."""
    def fn(d):
        for k, v in {"markets": ["HU", "SK"], "industry": "", "last": {}, "backoff": {}, "done": {}, "outreach_on": True, "current": "", "last_search": 0}.items():
            d.setdefault(k, v)
        d.setdefault("stats", {"searches": 0, "outreach": 0})
        d["stats"].setdefault("searches", 0)
        d["stats"].setdefault("outreach", 0)
    _S.update(fn)


_migrate()


def public():
    d = _S.load()
    running = [t for t in tasks.list_recent(30) if t["agent"] in ("scout", "scout_sk") and t["status"] in ("queued", "running")]
    mk = [m for m in d.get("markets", ["HU", "SK"]) if m in ("HU", "SK")] or ["HU", "SK"]
    waiting = sum(1 for r in approvals.list_requests("pending") if r["action"] == "lead.search")
    return {"search_on": d["search_on"], "current": (running[0]["title"] if running else d["current"]) if d["search_on"] else "",
            "running": bool(running), "waiting_approval": waiting, "searches": d["stats"]["searches"], "outreach": d["stats"]["outreach"],
            "outreach_on": d["outreach_on"], "ready": len(_ready_leads()), "markets": mk, "industry": d.get("industry", ""), "industries": leads_osm.industries(),
            "running_by": {"HU": any(t["agent"] == "scout" for t in running), "SK": any(t["agent"] == "scout_sk" for t in running)}}


def market_enabled(market):
    """Be van-e kapcsolva a piac (HU / SK) a felső sávban. Kikapcsolt piac hidegleveleit nem küldi ki, a megtalált leadek várnak; a válaszokat ez nem érinti."""
    return market in _S.load().get("markets", ["HU", "SK"])


_SENDING = set()
_SEND_NEXT = {}


def send_now(oid):
    """A jóváhagyott levél a Kiküldő sorába kerül, és azonnal megy (a napi korlátot és a rövid szünetet tartja)."""
    from . import hu_writer, mailer
    if not market_enabled("HU"):
        hu_writer.set_status(oid, "approved", wait="A magyar piac most ki van kapcsolva, a levél vár")
        return False
    with _LOCK:
        if oid in _SENDING:
            return False
        _SENDING.add(oid)
    it = next((x for x in hu_writer.list_outbox() if x["id"] == oid), None)
    name = (it or {}).get("company") or (it or {}).get("to") or "levél"

    def job(t):
        try:
            r = mailer.send(oid)
            if not r.get("ok") and r.get("retry_in"):
                _SEND_NEXT[oid] = time.time() + int(r["retry_in"])
            msg = r.get("msg") or ("Elküldve." if r.get("ok") else "Nem ment el.")
            return msg if r.get("ok") else tasks.Outcome(msg, "waiting" if r.get("retry_in") else "failed")
        finally:
            with _LOCK:
                _SENDING.discard(oid)
    tasks.submit("sender", f"Kiküldés: {name}", job, lane="sender")
    return True


def send_tick():
    """Minden jóváhagyott, de még ki nem küldött magyar levél a Kiküldőhöz kerül (ha engedélyre vár, nem: azt a tulajdonos dönti el)."""
    from . import hu_writer, settings
    _send_sk_tick()                                            # a szlovák (motor) levelek sora, a magyar piactól függetlenül
    if not settings.get()["live_send"] or registry.can("sender", "email.send") == "off" or not market_enabled("HU"):
        return 0
    from . import mailer
    if mailer.sent_today() >= mailer.DAILY_CAP:               # napi korlát: minden várakozó jóváhagyott levélen látszódjon, miért vár
        for it in hu_writer.list_outbox("approved"):
            if not it.get("wait"):
                hu_writer.set_status(it["id"], "approved", wait="Jóváhagyva, elküldés: " + mailer.next_send_label())
        return 0
    queued = {str((r.get("payload") or {}).get("oid")) for r in approvals.list_requests("queued")}
    n = 0
    for it in hu_writer.list_outbox("approved"):
        if it["id"] in queued or _SEND_NEXT.get(it["id"], 0) > time.time():
            continue
        if send_now(it["id"]):
            n += 1
    return n


_SK_NEXT = {}


def _send_sk_tick():
    """A jóváhagyott, még ki nem küldött szlovák levelek (motor) sorban kimennek: napi keretnél megáll, másnap folytatja. Egy kör egy levél, a motor 45 mp szünetet tart."""
    from . import host, mailer, settings
    import os
    E = getattr(host, "E", None)
    if E is None or not settings.get()["live_send"] or registry.can("sender", "email.send") == "off" or not market_enabled("SK"):
        return 0
    if os.environ.get("ZERO_NO_SEND") and not getattr(E, "FAKE", False):
        return 0                                              # a tesztek a valódi motorral soha nem küldhetnek levelet
    if mailer.sent_today() >= mailer.DAILY_CAP:
        return 0
    try:
        with E.DRAFT_LOCK:
            data = dict(E._drafts_load())
    except Exception:
        return 0
    now = time.time()
    for ref, d in data.items():
        if d.get("status") == "draft" and (d.get("review") or {}).get("status") == "approved" and _SK_NEXT.get(ref, 0) <= now:
            _SK_NEXT[ref] = now + 600                         # ugyanarra a levélre legfeljebb 10 percenként próbál újra (hiba esetén sem pörög)
            E._agy_autosend("draft", ref)
            return 1
    return 0


def set_markets(markets):
    """Mely piac(ok) dolgoznak: ['HU'], ['SK'] vagy mindkettő. A keresés és a megkeresés is csak a bekapcsolt piacra megy."""
    mk = [m for m in ("HU", "SK") if m in (markets or [])]
    if not mk:
        return public()
    _S.update(lambda d: d.update(markets=mk))
    names = {"HU": "magyar", "SK": "szlovák"}
    events.emit("info", "Piac beállítva: " + " és ".join(names[m] for m in mk) + ".", agent="zero")
    return public()


def set_industry(label):
    """Melyik iparágat keresse a lead-keresés. Üres = minden iparág. Csak olyan iparág választható, amire a térképes keresés működik."""
    label = str(label or "").strip()
    if label and label not in leads_osm.industries():
        return public()
    _S.update(lambda d: d.update(industry=label))
    events.emit("info", "Keresett iparág: " + (label if label else "minden iparág") + ".", agent="zero")
    return public()


def set_search(on):
    was = _S.load()["search_on"]
    _S.update(lambda d: d.update(search_on=bool(on)))
    d = _S.load()
    mk = " és ".join({"HU": "magyar", "SK": "szlovák"}[m] for m in d.get("markets", ["HU", "SK"]))
    ind = d.get("industry") or "minden iparág"
    if on:
        events.emit("info", f"Lead-keresés elindítva: {mk} piac, {ind}.", agent="zero")
        if not was:
            _tg(f"🔎 Lead-keresés elindult: {mk} piac, {ind}.")
        threading.Thread(target=search_tick, daemon=True).start()
    else:
        dropped = tasks.cancel_queued(("scout", "scout_sk"), "Leállítva: a lead-keresést a tulajdonos leállította.")
        ready = len(_ready_leads())
        events.emit("info", f"Lead-keresés leállítva. {dropped} várakozó keresés törölve. A már megtalált leadek megkeresése folytatódik ({ready} vár).", agent="zero")
        if was:
            _tg(f"⏹ Lead-keresés leállt. A megtalált leadek levelei mennek tovább ({ready} vár).")
        try:
            from . import host
            if host.E is not None:
                host.E.stop_find()
        except Exception:
            pass
    return public()


def _tg(text):
    """Telegram csak a fontosról: keresés indult / leállt és miért, kérdés, engedélyre várás."""
    try:
        from . import notifier
        notifier.say(text)
    except Exception:
        pass


# ---------------- 1. megkeresés ----------------
def _ready_leads():
    out = []
    mk = _S.load().get("markets", ["HU", "SK"])
    for l in pipeline.list_leads(limit=1000, sort="score"):
        mkt = "SK" if workflows.country_of(l) == "SK" else "HU"
        if l.get("email") and l.get("status") in READY and _RETRY.get(l["id"], 0) <= time.time() and mkt in mk:
            out.append(l)
    return out


def outreach_tick(max_start=3):
    """Az emailes, még meg nem keresett leadek azonnali megkeresése. Vissza: elindított feladatok száma."""
    if not _S.load()["outreach_on"]:
        return 0
    started = 0
    for l in _ready_leads():
        if started >= max_start:
            break
        lid = l["id"]
        with _LOCK:
            if lid in _INFLIGHT:
                continue
            _INFLIGHT.add(lid)
        if llm.weekly_used() is not None and not llm.budget_ok():
            with _LOCK:
                _INFLIGHT.discard(lid)
            return started                                      # a Claude-keret védelme: a nullázódás után folytatja
        sk = workflows.country_of(l) == "SK"
        agent = "writer_sk" if sk else "writer_hu"
        if sk:
            if quota.free("SK") - quota.sk_backlog() <= 0:                 # a mai keretre már van elég szlovák célpont: nem írunk előre (token)
                with _LOCK:
                    _INFLIGHT.discard(lid)
                continue
        elif not quota.allow("HU", "lead:" + lid, l.get("email", "")):    # magyar: a mai keretnél több levél nem készül
            with _LOCK:
                _INFLIGHT.discard(lid)
            continue
        if registry.can(agent, "email.draft") == "off":
            with _LOCK:
                _INFLIGHT.discard(lid)
            _RETRY[lid] = time.time() + 1800
            continue

        def job(t, lid=lid):
            try:
                ok, msg = workflows.outreach(lid, t)
                if not ok:
                    _RETRY[lid] = time.time() + (600 if "pár perc" in msg or "nem tudtam ellenőrizni" in msg else 3600)
                else:
                    _S.update(lambda d: d["stats"].__setitem__("outreach", d["stats"]["outreach"] + 1))
                return msg
            finally:
                with _LOCK:
                    _INFLIGHT.discard(lid)
        tasks.submit("agy", f"Megkeresés ({'SK' if sk else 'HU'}, {registry.get(agent)['name']} megbízásából): {l['name']}", job, lane="agy-SK" if sk else "agy-HU")
        started += 1
    return started


# ---------------- 2. lead-keresés ----------------
def _regions(market):
    return [(n, n, market) for n in leads_osm.REGIONS[market]]


def _combos(market=None, industry=None):
    """Iparág x vármegye/kerület kombinációk: a magyar piac egész Magyarországot, a szlovák egész Szlovákiát járja körbe. Magyar és szlovák felváltva."""
    cats = [industry] if industry else leads_osm.industries()
    pools = [m for m in ("HU", "SK") if market in (None, m)]
    out, seen = [], set()
    n = max(len(_regions(m)) for m in pools) * len(cats)
    for i in range(n):
        for m in pools:
            regs = _regions(m)
            city = regs[(i // len(cats)) % len(regs)]
            cat = cats[(i + (0 if m == "HU" else 3)) % len(cats)]
            if (cat, city[0]) not in seen:
                seen.add((cat, city[0]))
                out.append((cat, city))
    return out


def _market_busy(market):
    ag = "scout" if market == "HU" else "scout_sk"
    return any(t["agent"] == ag and t["status"] in ("queued", "running") for t in tasks.list_recent(30))


def _check_failure(market, d):
    """Ha az utolsó keresés nem sikerült (pl. a térképes adatbázis nem válaszolt), a kombinációt nem tekinti késznek, és 5 perc múlva újrapróbálja."""
    last = d.get("last", {}).get(market)
    if not last:
        return
    for t in tasks.list_recent(30):
        if t["title"] == last["title"] and t["status"] in ("done", "failed") and t.get("updated", 0) >= last["at"] and str(t.get("msg", "")).startswith("Nem sikerült"):
            def fail(x, k=last["key"], m=market):
                x["done"].pop(k, None)
                x["backoff"][m] = time.time() + 300
                x["last"].pop(m, None)
            _S.update(fail)
            events.emit("warn", f"A(z) {last['title']} nem sikerült ({str(t.get('msg'))[:90]}), 5 perc múlva újra próbálom.", agent="zero", level="warn")
            return


def search_tick():
    """Piaconként külön dolgozik: ha a magyar és a szlovák piac is be van kapcsolva, MINDKETTŐ keres egyszerre (egy-egy keresés piaconként)."""
    d = _S.load()
    if not d["search_on"]:
        return False
    started = False
    pending_req = {r["agent"] for r in approvals.list_requests("pending") if r["action"] == "lead.search"}
    now = time.time()
    for market in d.get("markets", ["HU", "SK"]):
        ag = "scout" if market == "HU" else "scout_sk"
        _check_failure(market, _S.load())
        d = _S.load()
        if _market_busy(market) or ag in pending_req or d["backoff"].get(market, 0) > now:
            continue
        if registry.can(ag, "leads.search") == "off":
            continue
        ready_m = sum(1 for l in _ready_leads() if ("SK" if workflows.country_of(l) == "SK" else "HU") == market)
        need = quota.free(market) - ready_m - (quota.sk_backlog() if market == "SK" else 0)
        if need <= 0:
            continue                                                       # a mai keretre már van elég lead: nincs keresés (token, Overpass)
        n_search = max(1, min(20, need))                                   # legfeljebb 20 lead egy keresésben, és sosem több, mint ami aznap kimehet
        for cat, city in _combos(market, d.get("industry") or None):
            key = f"{cat}|{city[0]}"
            if now - d["done"].get(key, 0) < REDO_DAYS * 86400:
                continue
            disp, query, country = city[0], city[1], city[2]
            title = f"Lead-keresés ({market}): {cat}, {disp}"
            sub = approvals.submit("lead.search", ag, title, f"{cat}, {disp}, legfeljebb {n_search} lead. A találatokat minősítem, emailt keresek, és a levelek mennek.",
                                   {"cities": [[disp, query, country]], "text": cat, "n": n_search, "title": title, "agent": ag}, "scout.run")

            def mark(x, k=key, t=title, m=market):                 # a Store.update nem-None visszatérést új adatnak venné, ezért külön függvény
                x["done"][k] = now
                x["current"], x["last_search"] = t, now
                x["last"][m] = {"key": k, "title": t, "at": now}
                x["stats"]["searches"] += 1
            _S.update(mark)
            started = started or bool(sub.get("ok"))
            break
    return started


# ---------------- 3. engedélykérés: azonnal Telegram ----------------
def notify_pending():
    from . import notifier
    n = 0
    for r in approvals.list_requests("pending"):
        if r.get("notified"):
            continue
        if notifier.send_approval(r):
            approvals._S.update(lambda d, rid=r["id"]: d["requests"][rid].update(notified=time.time()))
            n += 1
    return n


def _loop():
    tick = 0
    while True:
        time.sleep(10)
        tick += 1
        try:
            if tick % 6 == 0:
                from . import ideas
                ideas.review_pending()                           # az új javaslatokat Zero átnézi és kiegészíti, az Ötletelő Nyitottba teszi
                ideas.notify_new()                               # a Nyitottba került új ötletről Telegram-kártya (Elfogadom, Módosítom, Elvetem)
                try:
                    from . import host
                    host.heal_drafts()                           # ami javításra/átnézésre vár, de nincs mögötte futó feladat, azt újra sorba teszi (semmi nem akadhat be)
                except Exception:
                    pass
                ideas.run_accepted()                             # az elfogadottakhoz Zero tervet ír, az Ötletelő végrehajtja (ha van Claude-keret)
            if tick % 3 == 0:
                approvals.release_pending()                     # ami önállóra van engedélyezve, az nem várhat a tulajdonos döntésére
            notify_pending()
            send_tick()
            if tick % 2 == 0:
                outreach_tick()
            if tick % max(1, SEARCH_EVERY // 10) == 0:
                search_tick()
        except Exception:
            import traceback
            traceback.print_exc()                                # a hiba a naplóba kerül, a ciklus megy tovább


def start():
    from . import health
    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    health.register("autopilot", "zero", "az autopilot (megkeresés és lead-keresés)", t)
