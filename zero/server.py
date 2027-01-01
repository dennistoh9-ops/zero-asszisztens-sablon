"""Zero HTTP szerver: dashboard, JSON API és élő (SSE) eseményfolyam. Csak 127.0.0.1-en hallgat.

Védelem: minden írás POST + X-Zero fejléc + Host/Origin ellenőrzés (DNS-rebinding és idegen oldalak ellen), kérés-méretkorlát, szigorú CSP és
biztonsági fejlécek, statikus fájlok csak névlistáról, a feltöltött fájlnév tisztítva, hibánál soha nem szivárog technikai részlet.
"""
import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import (infofiles, questions, approvals, autopilot, boss, mails, triage, cal, config, engine, events, files, host, hu_rules, hu_writer, keys, library, mailer, meetings, memory, notes, notifier, pipeline, registry,
               runner, settings, stats, tasks, workflows)

STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"), "/app.js": ("app.js", "application/javascript; charset=utf-8"),
          "/favicon.svg": ("favicon.svg", "image/svg+xml"), "/theme.css": ("theme.css", "text/css; charset=utf-8"),
          "/voice.js": ("voice.js", "application/javascript; charset=utf-8")}
FONTS = {"outfit-latin-wght-normal.woff2", "outfit-latin-ext-wght-normal.woff2", "inter-latin-wght-normal.woff2", "inter-latin-ext-wght-normal.woff2",
         "jetbrains-mono-latin-wght-normal.woff2", "jetbrains-mono-latin-ext-wght-normal.woff2"}
SEC = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
       "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
       "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; media-src 'self' blob:; "
                                 "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"}
JSON_MAX = 1_000_000


def _page(msg):
    safe = str(msg).replace("&", "&amp;").replace("<", "&lt;")
    return ('<!doctype html><html lang="hu"><meta charset="utf-8"><title>Zero Asszisztens</title><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<link rel="stylesheet" href="/style.css"><body><main class="view"><section class="card"><h2>Zero Asszisztens</h2><p>' + safe + '</p><p><a class="btn" href="/#/integrations">Vissza a dashboardra</a></p></section></main></body></html>')


def _mail_status():
    """A küldő postafiók állapota (csak a cím, jelszó soha). A beállítást a motor adatbázisa tárolja."""
    try:
        return {"address": mailer._cfg().get("mailbox_address", ""), "ok": bool(mailer._cfg().get("mailbox_password"))}
    except Exception:
        return {"address": "", "ok": False}


def _j(o):
    return json.dumps(o, ensure_ascii=False, default=str)


class Handler(BaseHTTPRequestHandler):
    server_version = "Zero"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # ---- segédek ----
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, (bytes, bytearray)) else str(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in {**SEC, **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _ok(self, **kw):
        self._send(200, _j(dict({"ok": True}, **kw)))

    def _fail(self, msg, code=400):
        self._send(code, _j({"ok": False, "msg": msg}))

    def _host_ok(self):
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}")

    def _write_ok(self):
        if not self._host_ok():
            return False
        if self.headers.get("X-Zero") != "1":
            return False
        origin = self.headers.get("Origin")
        return not origin or origin in (f"http://127.0.0.1:{config.PORT}", f"http://localhost:{config.PORT}")

    def _body(self, limit=JSON_MAX):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if n < 0 or n > limit:
            return None
        return self.rfile.read(n) if n else b""

    def _json_body(self):
        raw = self._body()
        if raw is None:
            return None
        try:
            d = json.loads(raw.decode("utf-8") or "{}")
            return d if isinstance(d, dict) else None
        except (ValueError, UnicodeDecodeError):
            return None

    # ---- GET ----
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self._host_ok():
            return self._fail("Nem engedélyezett kérés.", 403)
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path in STATIC:
                name, ctype = STATIC[u.path]
                f = config.WEB / name
                if not f.exists():
                    return self._fail("Nincs ilyen oldal.", 404)
                return self._send(200, f.read_bytes(), ctype)
            if u.path.startswith("/fonts/") and u.path[7:] in FONTS:
                f = config.WEB / "fonts" / u.path[7:]
                return self._send(200, f.read_bytes(), "font/woff2") if f.exists() else self._fail("Nincs ilyen oldal.", 404)
            if u.path == "/api/health":
                return self._ok(version="0.1.0", engine=engine.online())
            if u.path == "/api/dashboard":
                return self._send(200, _j(stats.dashboard()))
            if u.path == "/api/agents":
                return self._send(200, _j({"agents": registry.all_agents()}))
            if u.path == "/api/library":
                return self._send(200, _j({"items": library.search(q.get("q", ""), q.get("category", ""), 80), "categories": library.categories()}))
            if u.path == "/api/leads":
                return self._send(200, _j({"leads": pipeline.list_leads(q.get("country", ""), q.get("tier", ""), q.get("status", ""), q.get("category", ""),
                                                                         q.get("q", ""), q.get("sort", "score"), int(q.get("limit", "300") or 300)),
                                           "counts": pipeline.counts()}))
            if u.path == "/api/outbox":
                return self._send(200, _j({"items": hu_writer.list_outbox(q.get("status", ""))}))
            if u.path == "/api/meetings":
                return self._send(200, _j({"items": meetings.list_all(q.get("status", ""))}))
            if u.path == "/api/meeting.ics":
                data = meetings.ics(q.get("id", ""))
                if not data:
                    return self._fail("Ehhez a meetinghez még nincs időpont.", 404)
                return self._send(200, data, "text/calendar; charset=utf-8", {"Content-Disposition": 'attachment; filename="meeting.ics"'})
            if u.path == "/api/tasks":
                return self._send(200, _j({"tasks": tasks.list_recent(40)}))
            if u.path == "/api/memory":
                return self._send(200, _j({"items": memory.list_items(q.get("kind", ""), q.get("tag", ""), q.get("q", ""), q.get("archived") == "1"), "tags": memory.all_tags(), "kinds": memory.KINDS, "counts": memory.kind_counts()}))
            if u.path == "/api/memory/history":
                return self._send(200, _j({"history": memory.history(q.get("id", ""))}))
            if u.path == "/api/approvals":
                return self._send(200, _j({"requests": approvals.list_requests(q.get("status", "")), "policies": approvals.policies(), "grants": approvals.grants(), "levels": approvals.LEVELS,
                                           "agents": [{"id": a["id"], "name": a["name"], "caps": [d["cap"] for d in a.get("duties", [])]} for a in registry.all_agents()],
                                           "action_caps": {k: v[1] for k, v in approvals.ACTIONS.items()}, "pending": approvals.pending_count()}))
            if u.path == "/api/notes/plan":
                n = next((x for x in notes.list_notes() if x["id"] == q.get("id", "")), None)
                f = (config.ROOT / n["plan_file"]) if n and n.get("plan_file") else None
                if not f or not f.is_file() or (config.ROOT / "docs" / "tervek") not in f.parents:
                    return self._fail("Nincs terv ehhez a jegyzethez.", 404)
                return self._send(200, f.read_bytes(), "text/plain; charset=utf-8")
            if u.path == "/api/info":
                return self._send(200, _j(infofiles.state()))
            if u.path == "/api/info/preview":
                return self._send(200, _j(infofiles.preview((q.get("area") or [""])[0], (q.get("name") or [""])[0])))
            if u.path == "/api/questions":
                return self._send(200, _j({"questions": questions.list_open()}))
            if u.path == "/api/notes":
                return self._send(200, _j({"notes": notes.list_notes(q.get("status", "")), "colors": list(notes.COLORS), "kinds": notes.KINDS}))
            if u.path == "/api/replies":
                return self._send(200, _j({"replies": runner.replies_list(), "online": engine.online()}))
            if u.path == "/api/find/log":
                return self._send(200, _j(engine.get("/api/find_log", 0)))
            if u.path == "/api/mails":
                return self._send(200, _j({"items": mails.build(host.E), "states": mails.STATES}))
            if u.path == "/api/autopilot":
                return self._send(200, _j(autopilot.public()))
            if u.path == "/api/keys":
                return self._send(200, _j(keys.status()))
            if u.path == "/api/integrations":
                return self._send(200, _j({"telegram": notifier.public(), "calendar": cal.public(), "mail": _mail_status(), "engine": engine.online()}))
            if u.path == "/oauth/google/start":
                url = cal.auth_url()
                if not url:
                    return self._send(400, _page("Előbb adja meg a Google ügyfél-azonosítót és titkot az Integrációknál."), "text/html; charset=utf-8")
                return self._send(302, b"", "text/html; charset=utf-8", {"Location": url})
            if u.path == "/oauth/google/callback":
                if q.get("error"):
                    return self._send(200, _page("A Google-összekötést megszakította. Visszatérhet a dashboardra, és újra próbálhatja."), "text/html; charset=utf-8")
                ok, msg = cal.finish_auth(q.get("code", ""), q.get("state", ""))
                return self._send(200, _page(msg + (" A Google Naptár most már működik." if ok else "")), "text/html; charset=utf-8")
            if u.path == "/api/stream":
                return self._stream(int(self.headers.get("Last-Event-ID") or q.get("since") or 0))
            return self._fail("Nincs ilyen oldal.", 404)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            events.emit("error", f"Belső hiba ({type(exc).__name__}), a rendszer megy tovább.", level="error")
            return self._fail("Belső hiba történt, próbálja újra.", 500)

    def _stream(self, since):
        self.send_response(200)
        for k, v in {"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store", "Connection": "keep-alive", **SEC}.items():
            self.send_header(k, v)
        self.end_headers()
        seq = since if since else events.last_seq()
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                evs = events.wait_for(seq, timeout=15)
                if not evs:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                for e in evs:
                    seq = max(seq, e["seq"])
                    self.wfile.write(f"id: {e['seq']}\nevent: ev\ndata: {_j(e)}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    # ---- POST ----
    def do_POST(self):
        if not self._write_ok():
            return self._fail("Nem engedélyezett kérés.", 403)
        u = urlparse(self.path)
        try:
            if u.path == "/api/file":
                return self._upload(parse_qs(u.query))
            if u.path == "/api/info/upload":
                return self._info_upload(parse_qs(u.query))
            b = self._json_body()
            if b is None:
                return self._fail("Hibás vagy túl nagy kérés.")
            return self._post(u.path, b)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            events.emit("error", f"Belső hiba ({type(exc).__name__}), a rendszer megy tovább.", level="error")
            return self._fail("Belső hiba történt, próbálja újra.", 500)

    def _info_upload(self, q):
        data = self._body(config.UPLOAD_MAX)
        if data is None:
            return self._fail("A fájl túl nagy.", 413)
        return self._send(200, _j(infofiles.upload((q.get("area") or [""])[0], (q.get("name") or ["fajl"])[0], data)))

    def _upload(self, q):
        name = (q.get("name") or ["fajl"])[0]
        data = self._body(config.UPLOAD_MAX)
        if data is None:
            return self._fail("A fájl 25 MB-nál nagyobb, ezért nem fogadom el.", 413)
        safe = files.safe_name(name)
        if files.ext_of(safe) not in files.ALLOWED:
            return self._fail("Ezt a fájltípust nem tudom olvasni. Elfogadott: PDF, Word (docx), Excel (xlsx), CSV, TXT, MD, JSON.")
        tid = tasks.submit("files", f"Fájl feldolgozása: {safe}", lambda t: workflows.import_file(t, safe, data))
        return self._ok(task=tid, msg="Feldolgozom a fájlt.")

    def _post(self, path, b):
        s = lambda k, n=200: str(b.get(k, ""))[:n]
        if path == "/api/search/auto":
            if isinstance(b.get("markets"), list):
                autopilot.set_markets([m for m in b["markets"] if m in ("HU", "SK")])
            if "industry" in b:
                autopilot.set_industry(s("industry", 60))
            if "on" in b:
                return self._send(200, _j(autopilot.set_search(b.get("on") is True)))
            return self._send(200, _j(autopilot.public()))
        if path == "/api/find/start":
            return self._send(200, _j(engine.post("/api/find", {"mode": s("mode", 10), "n": b.get("n") if isinstance(b.get("n"), int) else None, "api": b.get("api") is True})))
        if path == "/api/find/stop":
            return self._send(200, _j(engine.post("/api/stop", {})))
        if path == "/api/tts":
            from . import voice
            data, err = voice.speak(s("text", 1500))
            return self._send(200, data, "audio/mpeg") if data else self._fail(err, 503)
        if path == "/api/command":
            r = boss.handle(s("text", 1500), "voice" if b.get("source") == "voice" else "app")
            return self._send(200, _j(r))
        if path == "/api/agent/rename":
            return self._send(200, _j(registry.rename(s("id"), s("name"))))
        if path == "/api/agent/toggle":
            return self._send(200, _j(registry.set_enabled(s("id"), b.get("enabled") is True)))
        if path == "/api/agent/perm":
            return self._send(200, _j(registry.set_perm(s("id"), s("cap"), s("value"))))
        if path == "/api/lead/outreach":
            lid = s("id")
            if not pipeline.get(lid):
                return self._fail("Nincs ilyen lead.", 404)
            tid = tasks.submit("agy", "Megkeresés előkészítése", lambda t: workflows.outreach(lid, t)[1], lane="agy-SK" if workflows.country_of(pipeline.get(lid)) == "SK" else "agy-HU")
            return self._ok(task=tid)
        if path == "/api/lead/status":
            if s("status") not in pipeline.STATUSES:
                return self._fail("Érvénytelen állapot.")
            r = pipeline.update(s("id"), status=s("status"))
            return self._ok() if r else self._fail("Nincs ilyen lead.", 404)
        if path == "/api/lead/note":
            r = pipeline.update(s("id"), notes=s("notes", 500))
            return self._ok() if r else self._fail("Nincs ilyen lead.", 404)
        if path == "/api/outbox/edit":
            it = hu_writer.set_status(s("id"), "draft", subject=s("subject"), body=s("body", 6000))
            if not it:
                return self._fail("Nincs ilyen levél.", 404)
            return self._ok(problems=hu_rules.problems(it["subject"], it["body"], plan=it.get("offer")))
        if path == "/api/outbox/approve":
            it = next((x for x in hu_writer.list_outbox() if x["id"] == s("id")), None)
            if not it:
                return self._fail("Nincs ilyen levél.", 404)
            if approvals.policy("email.send_new") == "off":
                return self._send(200, _j({"ok": False, "msg": "A levélküldés tiltva van az Engedélyeknél."}))
            pr = hu_rules.problems(it["subject"], it["body"], plan=it.get("offer"))
            if pr:
                return self._send(200, _j({"ok": False, "msg": "A levél még nem felel meg a szabályoknak.", "problems": pr}))
            approvals.close_matching("mail.hu_send", "oid", it["id"], "done", "A Kimenő levelek fülön jóváhagyva")
            hu_writer.set_status(it["id"], "approved")
            events.emit("mail", f"Jóváhagyva: {it['company']}. A Kiküldő azonnal küldi.", agent="sender")
            started = autopilot.send_now(it["id"])             # jóváhagyás után nincs várakozás: a Kiküldő azonnal küldi
            return self._ok(msg="Jóváhagyva, a Kiküldő azonnal küldi." if started else "Jóváhagyva. A küldés most nem indult el (a piac szünetel vagy már folyamatban van), a Kiküldő később viszi.", started=bool(started))
        if path == "/api/outbox/send":
            return self._send(200, _j(mailer.send(s("id"))))
        if path == "/api/outbox/discard":
            approvals.close_matching("mail.hu_send", "oid", s("id"), "denied", "A Kimenő levelek fülön elvetve")
            return self._ok() if hu_writer.set_status(s("id"), "discarded") else self._fail("Nincs ilyen levél.", 404)
        if path == "/api/memory/save":
            r = memory.upsert(s("kind", 20), s("title", 120), s("body", 8000), b.get("tags") if isinstance(b.get("tags"), list) else s("tags", 300),
                              b.get("data") if isinstance(b.get("data"), dict) else None, s("id", 20) or None, "owner", b.get("enabled") is not False,
                              b.get("base_version") if isinstance(b.get("base_version"), int) else None)
            return self._send(200, _j(r))
        if path == "/api/memory/toggle":
            return self._ok() if memory.set_enabled(s("id"), b.get("on") is True) else self._fail("Nincs ilyen bejegyzés.", 404)
        if path == "/api/memory/archive":
            return self._ok() if memory.archive(s("id"), b.get("on") is not False) else self._fail("Nincs ilyen bejegyzés.", 404)
        if path == "/api/memory/answer":
            return self._send(200, _j(memory.answer_question(s("id"), s("answer", 2000))))
        if path == "/api/approvals/approve":
            return self._send(200, _j(approvals.approve(s("id"), s("note", 300))))
        if path == "/api/approvals/deny":
            return self._send(200, _j(approvals.deny(s("id"), s("reason", 300))))
        if path == "/api/approvals/policy":
            return self._send(200, _j(approvals.set_policy(s("action"), s("level"))))
        if path == "/api/approvals/grant":
            hours = b.get("hours") if isinstance(b.get("hours"), (int, float)) else None
            return self._send(200, _j(approvals.grant(s("action"), s("agent") or None, hours, s("note", 200))))
        if path == "/api/approvals/revoke":
            return self._send(200, _j(approvals.revoke(s("id"))))
        if path == "/api/info/delete":
            return self._send(200, _j(infofiles.delete(s("area", 20), s("name", 200))))
        if path == "/api/questions/answer":
            return self._send(200, _j(questions.answer(s("id", 60), s("answer", 1500))))
        if path == "/api/questions/dismiss":
            return self._send(200, _j(questions.dismiss(s("id", 60))))
        if path == "/api/notes/reply":
            n = notes.reply(s("id"), s("text", 600))
            return self._ok() if n else self._fail("Nincs ilyen jegyzet, vagy üres a válasz.", 404)
        if path == "/api/notes/add":
            return self._send(200, _j(notes.add(s("text", 600), "own", "owner", s("color", 10) or None)))
        if path == "/api/notes/update":
            n = notes.update(s("id"), b.get("text") if "text" in b else None, s("color", 10) or None, b.get("pinned") if "pinned" in b else None, s("status", 12) or None)
            return self._ok() if n else self._fail("Nincs ilyen jegyzet.", 404)
        if path == "/api/notes/accept":
            n = next((x for x in notes.list_notes() if x["id"] == s("id")), None)
            if not n:
                return self._fail("Nincs ilyen jegyzet.", 404)
            n2, can_run = notes.accept(n["id"])
            if not can_run:
                return self._send(200, _j({"ok": True, "reply": "Elfogadva. Most nincs elég Claude-keret, ezért a keret visszatérésekor magától végrehajtom."}))
            tasks.submit("ideator", "Elfogadott javaslat: " + n["text"][:50], lambda t: "; ".join(r[1] for r in notes.run_pending(1)) or "Elfogadva.")
            return self._send(200, _j({"ok": True, "reply": "Elfogadva. Zero megírja a tervet, az Ötletelő végrehajtja. Az állapot a jegyzeten látszik."}))

        if path == "/api/notes/retry":
            n = notes.retry(s("id"))
            if not n:
                return self._fail("Ezt az ötletet nem lehet újraindítani.", 404)
            tasks.submit("ideator", "Újrapróbálás: " + n["text"][:50], lambda t: "; ".join(r[1] for r in notes.run_pending(1)) or "Újraindítva.")
            return self._ok()
        if path == "/api/notes/scan":
            return self._ok(added=notes.scan())
        if path == "/api/notes/insights":
            tid = tasks.submit("analyst", "Észrevételek a számokból", lambda t: (lambda r: f"{r.get('added', 0)} új észrevétel került a jegyzetfalra." if r["ok"] else r["msg"])(runner.insights()))
            return self._ok(task=tid)
        if path == "/api/replies/propose":
            rid = s("id", 400)
            tid = tasks.submit("agy", "Válaszjavaslat készítése", lambda t: runner.reply_proposal(rid).get("msg", "Kész."))
            return self._ok(task=tid)
        if path == "/api/lead/research":
            lid = s("id")
            tid = tasks.submit("researcher", "Cégkép a weboldal alapján", lambda t: (lambda r: r.get("brief") or r.get("msg", "Nem sikerült."))(runner.research(lid)))
            return self._ok(task=tid)
        if path == "/api/keys/change":
            return self._send(200, _j(keys.change(s("which", 20), s("key", 400), s("model", 80), s("chat_id", 30))))
        if path == "/api/integrations/telegram":
            return self._send(200, _j(notifier.configure(b.get("enabled") if isinstance(b.get("enabled"), bool) else None, b.get("events") if isinstance(b.get("events"), dict) else None)))
        if path == "/api/integrations/telegram/test":
            return self._send(200, _j(notifier.test()))
        if path == "/api/calendar/client":
            return self._send(200, _j(cal.save_client(s("client_id", 200), s("client_secret", 200))))
        if path == "/api/calendar/defaults":
            return self._send(200, _j(cal.save_defaults(b.get("minutes") if isinstance(b.get("minutes"), int) else 0, s("from", 5), s("to", 5))))
        if path == "/api/calendar/disconnect":
            return self._send(200, _j(cal.disconnect()))
        if path == "/api/calendar/slots":
            return self._send(200, _j({"slots": [x.strftime("%Y-%m-%d %H:%M") for x in cal.free_slots(n=5)]}))
        if path == "/api/meeting/add":
            when = meetings.parse_when(s("when")) if s("when") else None
            r = meetings.add(s("company"), s("contact", 80), s("email", 120), when, s("notes", 500))
            return self._send(200, _j(r))
        if path == "/api/meeting/update":
            f = {}
            if "status" in b:
                f["status"] = s("status")
            if "when" in b:
                w = meetings.parse_exact(s("when")) if s("when") else None
                if s("when") and not w:
                    return self._fail("Az időpontot nem értem, használja a dátum és idő mezőt.")
                if w and w < datetime.now() - timedelta(minutes=5):
                    return self._fail("Ez az időpont már elmúlt.")
                f["when"] = w.timestamp() if w else None
            for k, n in (("company", 120), ("contact", 80), ("email", 120), ("notes", 500)):
                if k in b:
                    f[k] = s(k, n)
            r = meetings.update(s("id"), **f)
            return self._ok() if r else self._fail("Nincs ilyen meeting.", 404)
        if path == "/api/meeting/delete":
            return self._ok() if meetings.delete(s("id")) else self._fail("Nincs ilyen meeting.", 404)
        if path == "/api/settings/live_send":
            if b.get("on") is True and b.get("confirm") is not True:
                return self._fail("Az élő küldés bekapcsolásához megerősítés kell.")
            on = settings.set_live_send(b.get("on") is True)
            events.emit("warn" if on else "info", "Élő küldés " + ("BEKAPCSOLVA: a jóváhagyott levelek kimennek." if on else "kikapcsolva."), agent="zero")
            return self._ok(live_send=on)
        if path == "/api/settings/claude":
            return self._send(200, _j(settings.set_claude_stop(b.get("stop") if isinstance(b.get("stop"), (int, float)) else None)))
        if path == "/api/settings/goal":
            settings.set_goal(b.get("days") if isinstance(b.get("days"), int) else None, b.get("customers") if isinstance(b.get("customers"), int) else None)
            return self._ok()
        if path == "/api/deal/add":
            return self._send(200, _j(settings.add_deal(s("company"), b.get("amount"), s("status", 10) or "won")))
        return self._fail("Nincs ilyen művelet.", 404)


def _sync_handed():
    """Az AGY-nak átadott leadek: ha az Ügynök-térben a levél már kiment, a lead állapota 'Megkeresve' lesz (különben örökre 'Átadva' maradna)."""
    sent = {str(d.get("to", "")).lower() for d in (engine.get("/api/drafts", ttl=20).get("drafts") or []) if d.get("status") == "sent"}
    if not sent:
        return
    for l in pipeline.list_leads(status="handed", limit=500):
        if str(l.get("email", "")).lower() in sent:
            pipeline.update(l["id"], status="contacted")


def _revalidate_leads():
    """Minden leadnél ellenőrzi a már tárolt címet. A nem valódit (hibás alak, nem létező tartomány) törli és jelöli, hogy új emailt kelljen keresni."""
    from . import emailcheck
    bad = 0
    for l in pipeline.list_leads(limit=1000):
        em = l.get("email", "")
        if not em or l.get("status") in ("bad_email",):
            continue
        chk = emailcheck.check(em)
        if chk["state"] == "invalid":
            pipeline.update(l["id"], status="bad_email", email="", email_source=f"hibás cím volt: {em} ({chk['reason']})")
            bad += 1
    if bad:
        events.emit("warn", f"Átnéztem a leadek email-címeit: {bad} hibás volt (nem létező tartomány vagy rossz alak). Jelöltem őket, nem kapnak levelet.", agent="compliance", level="warn")


def _sweep_bounces():
    """Utóellenőrzés: ha egy elküldött levél visszapattant, a címet tiltólistára teszi, és a leadet hibásnak jelöli. Így nem próbálkozunk újra."""
    import re as _re
    E = host.E
    if E is None:
        return
    em_re = _re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
    ours = {l["email"].lower(): l for l in pipeline.list_leads(limit=1000) if l.get("email")}
    for it in E.replies_list().get("items", []):
        if it.get("kind") != "bounce" or it.get("zero_seen"):
            continue
        for addr in {a.lower() for a in em_re.findall(json.dumps(it, ensure_ascii=False))}:
            if addr in ours and ours[addr].get("status") != "bad_email":
                l = ours[addr]
                pipeline.update(l["id"], status="bad_email", email="", email_source=f"visszapattant: {addr}")
                engine.post("/api/dnc/add", {"email": addr, "company": l.get("name", ""), "domain": "", "reason": "visszapattant levél"})
                events.emit("warn", f"{l['name']}: a levél visszapattant ({addr}). Tiltólistára tettem, és hibásnak jelöltem, új emailt kell keresni.", agent="compliance", level="warn")


def _confirm_delivery():
    """Utóellenőrzés: a magyar levél, amit 8 perce elküldtünk és nem pattant vissza, kézbesítettnek számít (az SMTP-szerver elfogadta, a Sent mappában ott a másolat, visszapattanó nincs)."""
    from . import emailcheck, mailer
    now = time.time()
    sent = [it for it in hu_writer.list_outbox() if it["status"] == "sent"]
    if not sent:
        return
    bounced = mailer.scan_bounces()
    for it in sent:
        to = str(it.get("to", "")).lower()
        if to in bounced and not it.get("bounced"):
            hu_writer.set_status(it["id"], "sent", delivered=False, bounced=True)
            lead = next((l for l in pipeline.list_leads(limit=1000) if str(l.get("email", "")).lower() == to), None)
            if it.get("lead_id") or lead:
                pipeline.update(it.get("lead_id") or lead["id"], status="bad_email", email="", email_source=f"visszapattant: {to}")
            engine.post("/api/dnc/add", {"email": to, "company": it.get("company", ""), "domain": "", "reason": "visszapattant levél"})
            events.emit("warn", f"{it.get('company') or to}: a levél NEM ment át, visszapattant. Tiltólistára tettem, a leadet hibásnak jelöltem, új emailt kell keresni.", agent="compliance", level="warn")
        elif not it.get("delivered") and not it.get("bounced") and now - it.get("sent_at", now) > 480 and emailcheck.check(to)["state"] == "valid":
            hu_writer.set_status(it["id"], "sent", delivered=True)
            events.emit("success", f"Kézbesítve: {it.get('company') or to} (az SMTP-szerver elfogadta, a cím valid, visszapattanás nem jött).", agent="compliance", level="success")


def _watch_engine():
    """A motor (AGY, AGY 2) naplósorait élő eseményként a dashboardra teszi. Az induláskor meglévő sorokat nem ismétli."""
    seen, first, tick = set(), True, 0
    while True:
        try:
            lines = engine.chain_lines(60)
            new = [l for l in lines if l not in seen]
            seen.update(lines)
            if len(seen) > 400:
                seen = set(lines)
            if not first:
                for l in new:
                    m = re.match(r"\S+\s+\S+\s+\[([^\]]+)\]\s*(.*)", l)
                    tag, txt = (m.group(1), m.group(2)) if m else ("", l)
                    ag = "agy" if ("AGY" in tag and "AGY 2" not in tag) else "zero"       # a Telegram-sávot (AGY 2) Zero viszi
                    if re.search(r"elküldve|kiküld|automata küldés", txt, re.I):
                        ag = "sender"                                                       # a kiküldést a Kiküldő végzi
                    if txt:
                        events.emit("info", txt, agent=ag)
            first = False
        except Exception:
            pass
        tick += 1
        if tick % 5 == 0:
            try:
                __import__("zero.health", fromlist=["check"]).check(force=True)
            except Exception:
                pass
        if tick % 10 == 0:
            try:
                _sync_handed()
            except Exception:
                pass
        if tick % 60 == 1:
            for step in (_sweep_bounces, _confirm_delivery):            # külön-külön futnak: az egyik hibája nem akadályozza a másikat
                try:
                    step()
                except Exception:
                    import traceback
                    traceback.print_exc()
        if tick == 5:
            try:
                _revalidate_leads()
            except Exception:
                pass
        time.sleep(3)


def _sentinel():
    """Őrszem: öt percenként költség nélkül átnézi a rendszert, és jegyzetet ír, ha hibát vagy lehetőséget lát."""
    time.sleep(20)
    while True:
        try:
            notes.scan()
        except Exception:
            pass
        time.sleep(300)


def main():
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer.allow_reuse_address = False
    try:
        srv = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    except OSError:
        print(f"A {config.PORT}-es port foglalt, valószínűleg a Zero már fut: http://127.0.0.1:{config.PORT}")
        sys.exit(1)
    host.start()                                              # az Ügynök-tér motorja (AGY, AGY 2, Telegram, postafiók) Zero részeként
    try:
        approvals.sync_from_policy()                           # a globális engedély-tábla és az agentek saját engedélye egy rendszer
    except Exception as exc:
        print('engedély-összehangolás:', type(exc).__name__)
    tasks.recover()
    mailer.recover_sending()
    threading.Thread(target=lambda: (time.sleep(20), mailer.backfill_sent_copies()), daemon=True).start()   # a korábbi magyar levelek másolata is az Elküldött mappába
    triage.start()                                            # Zero minden beérkező levelet elolvas, értelmez, és a megfelelő agentnek ad át
    autopilot.start()                                         # megkeresés és lead-keresés megállás nélkül, engedélykérés azonnal Telegramra
    threading.Thread(target=_watch_engine, daemon=True).start()
    threading.Thread(target=_sentinel, daemon=True).start()
    events.emit("info", "Zero elindult. Minden rendszer működik.", agent="zero")
    print(f"Zero fut: http://127.0.0.1:{config.PORT}   (leállítás: Ctrl+C)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
