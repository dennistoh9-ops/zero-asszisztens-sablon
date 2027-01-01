"""A meglévő Ügynök-tér (AGY, AGY 2) kliense. Zero NEM írja át azt: csak a HTTP API-ján át olvas és parancsol,
így a levélküldés védelmei, a napi korlát, az Agy-ellenőrzés és a Telegram változatlanul működnek.

Ha a motor nem fut, minden hívás érthető "offline" választ ad, a dashboard pedig ezt jelzi (nem esik össze).
"""
import json
import time
import urllib.error
import urllib.request

from . import config

_CACHE = {}


def _call(method, path, body=None, timeout=15):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(config.ENGINE_URL + path, data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-Agent-Ter": "1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"ok": False, "msg": "Az AGY most nem tudta elvégezni a kérést. Próbálja újra pár perc múlva."}
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        return {"ok": False, "offline": True, "msg": "Az AGY most nem érhető el."}


def _embedded_call(method, path, body):
    """Beágyazott mód: az Ügynök-tér függvényeit közvetlenül hívja (nincs HTTP). Ugyanazok az útvonalak, mint az API-ban."""
    from . import host
    E = host.E
    b = body or {}
    try:
        if method == "GET":
            table = {"/api/jobs": lambda: E.jobs_summary(), "/api/drafts": lambda: E.drafts_list(), "/api/replies": lambda: E.replies_list(),
                     "/api/claude_usage": lambda: {"data": E.claude_usage(), "text": E.claude_usage_text()}, "/api/agy": lambda: E.agy_state(), "/api/dnc": lambda: E.dnc_list(),
                     "/api/chain": lambda: {"lines": E._chain_log(400)}, "/api/find_log": lambda: {"lines": [str(x)[:300] for x in list(E.LOG)[-60:]], "running": E.is_running()}, "/api/state": lambda: E.snapshot()}
            fn = table.get(path)
            return fn() if fn else {"ok": False, "msg": "Nem támogatott."}
        if path == "/api/cel/add":
            return E.cel_add(b.get("web", ""), b.get("email", ""), b.get("name", ""), b.get("company", ""), b.get("note", ""), send=b.get("send", True) is not False, confirm=b.get("confirm") is True)
        if path == "/api/cel/list":
            return E.cel_list()
        if path == "/api/cel/remove":
            return E.cel_remove(b.get("id"))
        if path == "/api/reply/send":
            return E.send_reply(b.get("id"), b.get("body"), b.get("confirm") is True, force=bool(b.get("now")), after_min=b.get("after_min"))
        if path == "/api/claude/command":
            task = str(b.get("task") or "")[:800]
            jid = E.job_add("agy_task", {"task": task, "from": "Zero", "at": time.time(), "kozos_agy": E.shared_brain()}, key="zero-" + str(time.time()))
            return {"ok": True, "job": jid}
        if path == "/api/agy/send_approved":
            ts = b.get("then_search")
            return {"ok": True, "msg": E._tg_send_approved(int(ts) if str(ts or "").isdigit() else None)}
        if path == "/api/find":
            fs = E.find_settings()
            mode = "emails" if str(b.get("mode") or "") == "emails" else "auto"      # a tulajdonos: a lead-keresés mindig végigmegy (kosár, email-keresés, levél)
            try:
                n = max(1, min(50, int(b.get("n") or (fs["email_goal"] if mode == "emails" else fs["leads"]))))
            except (TypeError, ValueError):
                n = fs["leads"]
            ok, msg = E.start_find(n, mode, use_api=b.get("api") is True, email_goal=None, source="zero")
            return {"ok": ok, "msg": msg, "n": n}
        if path == "/api/stop":
            return {"ok": E.stop_find()}
        if path == "/api/dnc/add":
            return E.dnc_add(b.get("email", ""), b.get("company", ""), b.get("domain", ""), b.get("reason", "Zero"), "zero")
        return {"ok": False, "msg": "Nem támogatott."}
    except Exception as exc:
        import traceback
        traceback.print_exc()
        return {"ok": False, "msg": "Az AGY most nem tudta elvégezni a kérést. A részleteket naplóztam."}


def get(path, ttl=3.0):
    """GET rövid gyorsítótárral (a dashboard sűrű frissítése ne terhelje a motort)."""
    now = time.time()
    hit = _CACHE.get(path)
    if hit and now - hit[0] < ttl:
        return hit[1]
    from . import host
    res = _embedded_call("GET", path, None) if host.embedded() else _call("GET", path)
    _CACHE[path] = (now, res)
    return res


def post(path, body=None, timeout=30):
    from . import host
    _CACHE.clear()
    if host.embedded():
        return _embedded_call("POST", path, body or {})
    return _call("POST", path, body or {}, timeout=timeout)


def online():
    return not get("/api/jobs", ttl=5.0).get("offline")


def summary():
    """A motor helyzetképe a dashboardnak: tervezetek, ma kiment, válaszok, függő feladatok, Claude-keret, nyitott kérdések."""
    jobs = get("/api/jobs")
    if jobs.get("offline"):
        return {"online": False}
    drafts = get("/api/drafts").get("drafts") or []
    replies = (get("/api/replies").get("items") or [])
    usage = (get("/api/claude_usage").get("data") or {})
    agy = get("/api/agy")
    today0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    status = {}
    for d in drafts:
        status[d.get("status")] = status.get(d.get("status"), 0) + 1
    sent_today = sum(1 for d in drafts if d.get("status") == "sent" and (d.get("sent_at") or d.get("updated") or 0) >= today0)
    real = [r for r in replies if r.get("kind") == "reply" and not r.get("purged")]
    leads = get("/api/state", ttl=30).get("leads") or []
    sent_to = {(d.get("to") or "").lower() for d in drafts if d.get("status") == "sent" and d.get("to")}
    repliers = {(r.get("from_addr") or "").lower() for r in real if r.get("from_addr")}
    return {"online": True, "leadek": len(leads), "leadek_email": sum(1 for l in leads if l.get("email")), "megkeresett": len(sent_to),
            "valaszolt_egyedi": len(repliers), "tervezet": status, "kuldve_ma": sent_today, "kuldve_osszes": status.get("sent", 0),
            "jovahagyasra_var": sum(1 for d in drafts if d.get("status") == "draft" and (d.get("review") or {}).get("status") == "approved"),
            "valaszok": len(real), "megvalaszolt": sum(1 for r in real if r.get("answers")),
            "fuggo_feladat": len(jobs.get("pending") or []), "nyitott_kerdes": len(agy.get("open") or []),
            "auto_kuldes": bool((agy.get("settings") or {}).get("auto_send")),
            "claude": {"h5": usage.get("h5"), "d7": usage.get("d7"), "today": usage.get("today"), "d7_reset": usage.get("d7_reset"), "h5_reset": usage.get("h5_reset")}}


def known_contacts():
    """A már megkeresett vagy tiltott címek és tartományok (hogy Zero ne keresse meg újra őket). Vissza: (known:set, blocked:set)."""
    known, blocked = set(), set()
    for d in get("/api/drafts", ttl=30).get("drafts") or []:
        if d.get("status") in ("sent", "sending", "draft"):
            if d.get("to"):
                known.add(d["to"].lower())
            if d.get("domain"):
                known.add(d["domain"].lower().removeprefix("www."))
    for e in get("/api/dnc", ttl=30).get("entries") or []:
        for k in ("email", "domain"):
            if e.get(k):
                blocked.add(e[k].lower().removeprefix("www."))
    return known, blocked


def chain_lines(n=40):
    return (get("/api/chain", ttl=2.0).get("lines") or [])[-n:]


def send_target(web="", email="", note="", company="", send=False):
    """Szlovák célpont átadása a motornak: az AGY megírja, az Ügynök-tér ellenőrzi, és (send=True esetén) kiküldi. A motor védelmei élnek."""
    body = {"web": web, "email": email, "note": note, "company": company, "send": bool(send), "confirm": True}
    return post("/api/cel/add", {k: v for k, v in body.items() if v != ""})


def command_agy(task):
    """Szabad parancs az AGY-nak (AGY 2-n át)."""
    return post("/api/claude/command", {"task": str(task)[:800]})
