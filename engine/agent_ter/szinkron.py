"""Ügynök-tér: két gép (PC + laptop) egy rendszerként. FELÜGYELŐ + SZINKRON.

Egyszerre MINDIG csak egy gép aktív (az futtatja a szervert, a Telegram-botot, a levelek küldését és fogadását); a másik készenlétben
van, és közben húzza a változásokat. Így sosem megy ki kétszer ugyanaz a levél, és nem ütköznek a Telegram-lekérdezések.

  - Az aktív gép 30 másodpercenként titkosított pillanatképet ment a közös (OneDrive) mappába: kód, állapotfájlok, adatbázis, memória.
  - Az aktív gép 10 másodpercenként jelez (lease.json). Ha ez 4 percnél tovább nem frissül (a gép ki van kapcsolva), a másik gép
    átveszi: behúzza a legfrissebb pillanatképet, ellenőrzi az Elküldött mappát (dupla küldés ellen), és elindítja a szervert.
  - Amikor a kikapcsolt gép visszajön, készenlétben marad, és behúzza az időközben történt módosításokat.
  - Kézi átvétel: a készenléti oldalon (http://127.0.0.1:8765) az "Átvétel most" gombbal.

Használat:  python agent_ter\\szinkron.py run | status | kulcs | bootstrap | push | take
"""
import hashlib
import http.server
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CFG_FILE = HERE / "sync_config.json"          # helyi (nem szinkronizált)
KEY_FILE = HERE / ".sync_key"                 # helyi (nem szinkronizált): a pillanatkép titkosító kulcsa
STATE_FILE = HERE / "sync_state.json"         # helyi: mit húztunk be utoljára
SAVE_DIR = HERE / "_szinkron_mentes"          # a felülírt helyi módosítások mentése
PORT = int(os.environ.get("AGENT_TER_PORT", "8765"))
BEAT_S, SNAP_MIN_S, TTL_S = (int(os.environ.get("AGENT_TER_BEAT", "10")), int(os.environ.get("AGENT_TER_SNAP_MIN", "30")),
                              int(os.environ.get("AGENT_TER_TTL", "240")))
LOG_FILE = HERE / "szinkron.log"

SKIP_NAMES = {".sync_key", "sync_config.json", "sync_state.json", "leads_export.csv", "szinkron.log"}
SKIP_PARTS = {"__pycache__", "_szinkron_mentes"}


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(p, data):
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def config():
    c = _read_json(CFG_FILE, {}) or {}
    od = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer") or str(Path.home() / "OneDrive")
    return {"sync_dir": Path(os.environ.get("AGENT_TER_SYNC_DIR") or c.get("sync_dir") or Path(od) / "UgynokTer_Sync"),
            "machine": os.environ.get("AGENT_TER_MACHINE") or c.get("machine") or socket.gethostname()}


def mem_dir():
    """A Claude memóriamappa (a projekt mappája: a Downloads, ahonnan a chat fut)."""
    if os.environ.get("AGENT_TER_MEM_DIR"):
        return Path(os.environ["AGENT_TER_MEM_DIR"])
    base = ROOT.parent.parent
    slug = str(base).replace(":", "-").replace("\\", "-").replace("/", "-")
    return Path.home() / ".claude" / "projects" / slug / "memory"


def fernet():
    from cryptography.fernet import Fernet
    if not KEY_FILE.exists():
        raise SystemExit(f"Hiányzik a szinkron kulcs ({KEY_FILE}). Az első gépen: python agent_ter\\szinkron.py kulcs; a másikra másold át.")
    return Fernet(KEY_FILE.read_bytes().strip())


# --- mi kerül a pillanatképbe --------------------------------------------------------------------------------------

def _skip(p):
    n = p.name
    return (n in SKIP_NAMES or n.endswith((".log", ".pyc", ".tmp", ".csv")) or ".bak" in n or any(x in SKIP_PARTS for x in p.parts)
            or n.endswith(("-wal", "-shm")))


def list_files():
    """[(arcname, Path)] a közvetlenül másolandó fájlok (az adatbázis külön, biztonságos mentéssel megy)."""
    out = []
    for p in HERE.rglob("*"):
        if p.is_file() and not _skip(p) and p.stat().st_size < 30 * 1024 * 1024:
            out.append((p.relative_to(ROOT).as_posix(), p))
    for name in ("product.md", "pyproject.toml", "CLAUDE.md"):
        if (ROOT / name).is_file():
            out.append((name, ROOT / name))
    for p in ROOT.glob("*.bat"):
        out.append((p.name, p))
    oo = ROOT / "openoutreach"
    if oo.is_dir():
        for p in oo.rglob("*"):
            if p.is_file() and not _skip(p) and p.suffix in (".py", ".md", ".html", ".txt"):
                out.append((p.relative_to(ROOT).as_posix(), p))
    data = ROOT / "data"
    if data.is_dir():
        for p in data.glob("*"):
            if p.is_file() and not _skip(p) and p.suffix != ".sqlite3" and p.stat().st_size < 30 * 1024 * 1024:
                out.append((p.relative_to(ROOT).as_posix(), p))
    md = mem_dir()
    if md.is_dir():
        for p in md.glob("*"):
            if p.is_file():
                out.append(("__memory__/" + p.name, p))
    return out


def signature():
    h = hashlib.sha256()
    for arc, p in sorted(list_files()):
        try:
            st = p.stat()
        except OSError:
            continue
        h.update(f"{arc}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    for p in sorted((ROOT / "data").glob("*.sqlite3")) if (ROOT / "data").is_dir() else []:
        for q in (p, Path(str(p) + "-wal")):
            if q.exists():
                st = q.stat()
                h.update(f"{q.name}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def _db_backup_bytes(p):
    """Az adatbázis következetes másolata (futás közben is), a SQLite saját mentésével."""
    import tempfile
    tmp = Path(tempfile.mkdtemp()) / "x.sqlite3"
    src = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=20)
    try:
        dst = sqlite3.connect(tmp.as_posix())
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    data = tmp.read_bytes()
    try:
        tmp.unlink()
        tmp.parent.rmdir()
    except OSError:
        pass
    return data


def make_snapshot(sync_dir, machine):
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for arc, p in list_files():
            try:
                z.write(p, arc)
                n += 1
            except OSError:
                pass
        dd = ROOT / "data"
        for p in sorted(dd.glob("*.sqlite3")) if dd.is_dir() else []:
            try:
                z.writestr(p.relative_to(ROOT).as_posix(), _db_backup_bytes(p))
                n += 1
            except Exception as exc:
                log(f"[HIBA] adatbázis mentése nem sikerült ({p.name}): {exc}")
    raw = buf.getvalue()
    enc = fernet().encrypt(raw)
    sync_dir.mkdir(parents=True, exist_ok=True)
    tmp = sync_dir / "snapshot.enc.tmp"
    tmp.write_bytes(enc)
    os.replace(tmp, sync_dir / "snapshot.enc")
    meta = {"by": machine, "at": time.time(), "files": n, "sha": hashlib.sha256(enc).hexdigest(), "bytes": len(enc)}
    _write_json(sync_dir / "snapshot_meta.json", meta)
    return meta


CONFIG_SUFFIX = (".py", ".js", ".html", ".css", ".md", ".ps1", ".bat", ".toml")


def is_config(arc):
    """Tudás, szabály, kód, memória: ezeket bármelyik gépen szerkesztheted, és mindkét gépen megjelennek (az újabb módosítás nyer).
    Az élő állapot (adatbázis, json-ok) csak az aktív gépről megy."""
    return arc.startswith("__memory__/") or (arc.endswith(CONFIG_SUFFIX) and not arc.startswith("data/"))


def push_edits(sync_dir, machine):
    """Készenlétben: a helyben módosított tudás-, szabály- és kódfájlok továbbítása az aktív gépnek."""
    st = _read_json(STATE_FILE, {}) or {}
    since = float(st.get("applied_at", 0))
    items = {}
    for arc, p in list_files():
        try:
            if is_config(arc) and p.stat().st_mtime > since:
                items[arc] = (p.read_bytes(), p.stat().st_mtime)
        except OSError:
            continue
    sig = hashlib.sha256(json.dumps({k: v[1] for k, v in sorted(items.items())}).encode()).hexdigest()
    if sig == st.get("edits_sig") or (not items and not st.get("edits_sig")):
        return 0
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({k: v[1] for k, v in items.items()}))
        for arc, (data, _) in items.items():
            z.writestr("f/" + arc, data)
    enc = fernet().encrypt(buf.getvalue())
    tmp = sync_dir / f"edits_{machine}.enc.tmp"
    tmp.write_bytes(enc)
    os.replace(tmp, sync_dir / f"edits_{machine}.enc")
    _write_json(sync_dir / f"edits_{machine}_meta.json", {"by": machine, "at": time.time(), "sha": hashlib.sha256(enc).hexdigest(), "files": len(items)})
    st["edits_sig"] = sig
    _write_json(STATE_FILE, st)
    log(f"[SZINKRON] {len(items)} helyi módosítás továbbítva az aktív gépnek")
    return len(items)


def pull_edits(sync_dir, machine):
    """Aktívként: a másik gép (készenlétben írt) módosításainak átvétele, ha újabbak a helyieknél."""
    st = _read_json(STATE_FILE, {}) or {}
    seen = st.setdefault("edits_seen", {})
    applied = 0
    for mp in sync_dir.glob("edits_*_meta.json"):
        meta = _read_json(mp)
        if not meta or meta.get("by") == machine or seen.get(meta["by"]) == meta.get("sha"):
            continue
        f = sync_dir / f"edits_{meta['by']}.enc"
        if not f.exists():
            continue
        enc = f.read_bytes()
        if hashlib.sha256(enc).hexdigest() != meta.get("sha"):
            continue
        with zipfile.ZipFile(io.BytesIO(fernet().decrypt(enc))) as z:
            man = json.loads(z.read("manifest.json"))
            for arc, mt in man.items():
                target = (mem_dir() / arc.split("/", 1)[1]) if arc.startswith("__memory__/") else (ROOT / arc).resolve()
                if not arc.startswith("__memory__/") and ROOT.resolve() not in target.parents:
                    continue
                if target.exists() and target.stat().st_mtime >= mt:
                    continue                                          # a helyi változat újabb: az marad
                data = z.read("f/" + arc)
                if target.exists() and target.read_bytes() == data:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                os.utime(target, (mt, mt))
                applied += 1
        seen[meta["by"]] = meta["sha"]
    if applied:
        log(f"[SZINKRON] {applied} módosítás átvéve a másik gépről (tudás/szabály/kód)")
    _write_json(STATE_FILE, st)
    return applied


def apply_snapshot(sync_dir, machine, meta=None):
    """Behúzza a pillanatképet. A felülírt, helyben módosított fájlokról mentés készül. Az adatbázist csak akkor cseréli, ha a szerver nem fut."""
    meta = meta or _read_json(sync_dir / "snapshot_meta.json")
    snap = sync_dir / "snapshot.enc"
    if not meta or not snap.exists():
        return False
    enc = snap.read_bytes()
    if hashlib.sha256(enc).hexdigest() != meta.get("sha"):
        log("[INF] A pillanatkép még töltődik le (OneDrive), később újra próbálom.")
        return False
    raw = fernet().decrypt(enc)
    st = _read_json(STATE_FILE, {}) or {}
    applied_at = float(st.get("applied_at", 0))
    stamp = time.strftime("%Y%m%d_%H%M%S")
    changed, backed = 0, 0
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            arc = info.filename
            if arc.startswith("__memory__/"):
                target = mem_dir() / arc.split("/", 1)[1]
            else:
                target = (ROOT / arc).resolve()
                if ROOT.resolve() not in target.parents and target != ROOT.resolve():
                    continue                                       # útvonal-kijátszás ellen
            data = z.read(info)
            if target.exists():
                try:
                    cur = target.read_bytes()
                except OSError:
                    cur = None
                if cur == data:
                    continue
                try:
                    snap_mt = time.mktime(tuple(info.date_time) + (0, 0, -1))
                except (OverflowError, ValueError):
                    snap_mt = 0
                if cur is not None and is_config(arc) and target.stat().st_mtime > snap_mt + 2:
                    continue                           # tudás/szabály/kód: a helyi, újabb módosítás nem íródik felül (a push_edits viszi tovább)
                if cur is not None and target.suffix != ".sqlite3" and target.stat().st_mtime > applied_at + 5:
                    dest = SAVE_DIR / stamp / arc.replace("/", "__")           # helyben módosított fájl: nem vész el
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(cur)
                    backed += 1
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.suffix == ".sqlite3":
                for ext in ("-wal", "-shm"):
                    try:
                        Path(str(target) + ext).unlink()
                    except OSError:
                        pass
            tmp = Path(str(target) + ".szinkron.tmp")
            tmp.write_bytes(data)
            try:
                mt = time.mktime(tuple(info.date_time) + (0, 0, -1))
                os.utime(tmp, (mt, mt))                    # az időbélyeg a pillanatképé: így a "melyik az újabb" döntés pontos marad
            except (OverflowError, ValueError, OSError):
                pass
            os.replace(tmp, target)
            changed += 1
    _write_json(STATE_FILE, {"applied_at": time.time(), "applied_sha": meta.get("sha"), "from": meta.get("by"), "snapshot_at": meta.get("at")})
    log(f"[SZINKRON] pillanatkép behúzva ({meta.get('by')}, {time.strftime('%m.%d %H:%M', time.localtime(meta.get('at', 0)))}): "
        f"{changed} fájl frissült" + (f", {backed} helyi módosítás mentve ({SAVE_DIR.name})" if backed else ""))
    return True


# --- lease (ki az aktív) -------------------------------------------------------------------------------------------

def read_lease(sync_dir):
    return _read_json(sync_dir / "lease.json")


def write_lease(sync_dir, machine, since):
    _write_json(sync_dir / "lease.json", {"holder": machine, "since": since, "beat": time.time()})


# --- dupla küldés elleni egyeztetés (az Elküldött mappa a döntő) ---------------------------------------------------

def reconcile_sent(since_ts):
    """Átvételkor: ami az Elküldött mappa szerint már elment, azt nem küldjük újra (a pillanatkép régebbi lehet pár másodperccel)."""
    import email
    import email.utils
    import imaplib
    try:
        c = sqlite3.connect(f"file:{(ROOT / 'data' / 'db.sqlite3').as_posix()}?mode=ro", uri=True, timeout=10)
        c.row_factory = sqlite3.Row
        cfg = dict(c.execute("SELECT imap_host, imap_port, mailbox_address, mailbox_password FROM openoutreach_config_siteconfig LIMIT 1").fetchone())
        c.close()
    except Exception as exc:
        log(f"[INF] az Elküldött mappa ellenőrzése kimaradt (nincs beállítás): {exc}")
        return 0
    sent = {}
    try:
        m = imaplib.IMAP4_SSL(cfg.get("imap_host") or "imap.gmail.com", int(cfg.get("imap_port") or 993), timeout=30)
        try:
            m.login(cfg["mailbox_address"], cfg["mailbox_password"])
            folder = None
            typ, lines = m.list()
            for ln in lines or []:
                s = ln.decode("utf-8", "replace") if isinstance(ln, bytes) else str(ln)
                if "\\Sent" in s:
                    import re
                    mt = re.match(r'\((.*?)\)\s+(?:"[^"]*"|NIL)\s+(.+)$', s)
                    folder = (mt.group(2) if mt else s.split()[-1]).strip().strip('"')
                    break
            for name in ([folder] if folder else []) + ["Sent", "INBOX.Sent", "Sent Items"]:
                typ, _ = m.select(f'"{name}"', readonly=True)
                if typ == "OK":
                    break
            day = time.strftime("%d-%b-%Y", time.localtime(max(0, since_ts - 2 * 86400)))
            typ, ids = m.search(None, "SINCE", day)
            for num in (ids[0] or b"").split()[-400:]:
                typ, d = m.fetch(num, "(BODY.PEEK[HEADER.FIELDS (TO DATE)])")
                h = email.message_from_bytes(d[0][1])
                try:
                    ts = email.utils.parsedate_to_datetime(h.get("Date")).timestamp()
                except Exception:
                    ts = time.time()
                for _, addr in email.utils.getaddresses([h.get("To", "")]):
                    sent[addr.lower()] = max(sent.get(addr.lower(), 0), ts)
        finally:
            try:
                m.logout()
            except Exception:
                pass
    except Exception as exc:
        log(f"[INF] az Elküldött mappa ellenőrzése nem sikerült: {str(exc)[:120]}")
        return 0
    fixed = 0
    dj = HERE / "jovahagyas.json"
    drafts = _read_json(dj, None)
    if isinstance(drafts, dict):
        for d in drafts.values():
            if isinstance(d, dict) and d.get("status") in ("draft", "sending") and d.get("to", "").lower() in sent \
                    and sent[d["to"].lower()] >= since_ts - 600:
                d.update(status="sent", sent_at=sent[d["to"].lower()], error="")
                fixed += 1
        if fixed:
            _write_json(dj, drafts)
    rj = HERE / "valaszok.json"
    reps = _read_json(rj, None)
    rfixed = 0
    if isinstance(reps, dict):
        for r in reps.values():
            sc = isinstance(r, dict) and r.get("scheduled")
            if sc and r.get("from_addr", "").lower() in sent and sent[r["from_addr"].lower()] >= float(sc.get("at", 0)) - 60:
                r.setdefault("answers", []).append({"at": sent[r["from_addr"].lower()], "body": sc.get("body", ""), "copy": "szinkron: már elment"})
                r.pop("scheduled", None)
                rfixed += 1
        if rfixed:
            _write_json(rj, reps)
    if fixed or rfixed:
        log(f"[SZINKRON] az Elküldött mappa szerint már elment: {fixed} hidegmail, {rfixed} válasz: nem küldöm újra.")
    return fixed + rfixed


# --- szerver kezelése ----------------------------------------------------------------------------------------------

class Server:
    def __init__(self):
        self.p = None

    def start(self):
        if not os.environ.get("AGENT_TER_SERVER_CMD"):             # elárvult (korábbi) szerverpéldány nem maradhat: dupla küldés lenne
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_Process | Where { $_.CommandLine -match 'agent_ter.server\\.py' } | "
                            "% { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"], capture_output=True)
            time.sleep(2)
        py = ROOT / ".venv" / "Scripts" / "python.exe"
        env = dict(os.environ, PYTHONUTF8="1", AGENT_TER_AUTOSTART="", AGENT_TER_AUTOSTART_MODE="")
        cmd = os.environ.get("AGENT_TER_SERVER_CMD")
        args = cmd.split("|") if cmd else [str(py), "-X", "utf8", str(HERE / "server.py")]          # (a teszthez felülírható)
        self.p = subprocess.Popen(args, cwd=str(ROOT), env=env,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        log(f"[SZINKRON] a szerver elindult (pid {self.p.pid})")

    def alive(self):
        return self.p is not None and self.p.poll() is None

    def stop(self):
        if self.p is not None and self.p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(self.p.pid), "/T", "/F"], capture_output=True)
            log("[SZINKRON] a szerver leállt")
        self.p = None


# --- készenléti oldal ----------------------------------------------------------------------------------------------

class Standby:
    info = {}
    force = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _html(self):
            i = Standby.info
            lease = i.get("lease") or {}
            beat = lease.get("beat")
            ago = f"{int(time.time() - beat)} mp" if beat else "?"
            snap = i.get("snap_at")
            page = f"""<!doctype html><meta charset=utf-8><title>Ügynök-tér készenlétben</title>
<style>body{{font-family:system-ui;background:#0e1116;color:#e6e6e6;max-width:640px;margin:60px auto;padding:0 16px}}
button{{background:#2d6cdf;color:#fff;border:0;border-radius:8px;padding:12px 18px;font-size:16px;cursor:pointer}}
.b{{background:#171c24;border-radius:12px;padding:18px;margin:14px 0}}</style>
<h2>⏸ Ez a gép készenlétben van</h2>
<div class=b>Az aktív gép: <b>{lease.get('holder', '-')}</b><br>Utolsó jelzése: <b>{ago}</b> ezelőtt<br>
Utolsó szinkron: <b>{time.strftime('%m.%d %H:%M', time.localtime(snap)) if snap else '-'}</b> ({i.get('snap_by', '-')})</div>
<div class=b>Ha az aktív gép nem elérhető, 4 perc után ez a gép automatikusan átveszi. Azonnal is átveheti:</div>
<form method=post action=/take><button>Átvétel most</button></form>
<p style="opacity:.6">Az átvétel után a másik gép leáll, ez a gép indítja a rendszert a legfrissebb adatokkal.</p>"""
            b = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path.startswith("/api/standby"):
                b = json.dumps({"standby": True, **{k: v for k, v in Standby.info.items()}}, default=str).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b)
                return
            self._html()

        def do_POST(self):
            if self.path == "/take":
                Standby.force.set()
                self.send_response(303)
                self.send_header("Location", "/")
                self.end_headers()
                return
            self.send_response(404)
            self.end_headers()

    httpd = None

    @classmethod
    def start(cls):
        if cls.httpd:
            return
        try:
            cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), cls.H)
            threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        except OSError as exc:
            log(f"[INF] a készenléti oldal nem indult el ({exc})")

    @classmethod
    def stop(cls):
        if cls.httpd:
            cls.httpd.shutdown()
            cls.httpd.server_close()
            cls.httpd = None


def _tg(text):
    try:
        sys.path.insert(0, str(HERE))
        import notify
        notify.send_now(text)
    except Exception:
        pass


# --- fő ciklus -----------------------------------------------------------------------------------------------------

def run():
    cfg = config()
    me, sd = cfg["machine"], cfg["sync_dir"]
    sd.mkdir(parents=True, exist_ok=True)
    fernet()
    log(f"[SZINKRON] indul: gép={me}, közös mappa={sd}")
    srv, state, my_since, boot = Server(), "standby", 0, time.time()
    last_lease_beat, last_lease_change = None, boot
    last_sig, last_snap_t = None, 0
    Standby.start()
    while True:
        try:
            now = time.time()
            lease = read_lease(sd)
            meta = _read_json(sd / "snapshot_meta.json") or {}
            if state == "active":
                if not srv.alive():
                    log("[INF] a szerver leállt, újraindítom")
                    srv.start()
                if lease and lease.get("holder") != me and float(lease.get("since", 0)) > my_since:
                    log(f"[SZINKRON] az aktív szerepet átvette: {lease.get('holder')}. Leállok, készenlétben maradok.")
                    srv.stop()
                    state = "standby"
                    Standby.start()
                    last_lease_change = now
                    continue
                write_lease(sd, me, my_since)
                try:
                    pull_edits(sd, me)
                except Exception as exc:
                    log(f"[HIBA] a másik gép módosításainak átvétele nem sikerült: {str(exc)[:120]}")
                sig = signature()
                if sig != last_sig and now - last_snap_t >= SNAP_MIN_S:
                    try:
                        make_snapshot(sd, me)
                        last_sig, last_snap_t = sig, now
                    except Exception as exc:
                        log(f"[HIBA] pillanatkép nem sikerült: {str(exc)[:150]}")
            else:
                Standby.info = {"lease": lease, "snap_at": meta.get("at"), "snap_by": meta.get("by")}
                if lease and lease.get("beat") != last_lease_beat:
                    last_lease_beat, last_lease_change = lease.get("beat"), now
                st = _read_json(STATE_FILE, {}) or {}
                if meta and meta.get("by") != me and meta.get("sha") != st.get("applied_sha"):
                    apply_snapshot(sd, me, meta)               # készenlétben folyamatosan húzza a változásokat
                try:
                    push_edits(sd, me)                         # a készenléti gépen írt tudás/szabály/kód is átmegy az aktívra
                except Exception as exc:
                    log(f"[HIBA] a módosítások továbbítása nem sikerült: {str(exc)[:120]}")
                forced = Standby.force.is_set()
                mine_or_free = (not lease) or lease.get("holder") == me
                stale = bool(lease) and (now - float(lease.get("beat", 0)) > TTL_S) and (now - last_lease_change > TTL_S)
                if forced or mine_or_free or stale:
                    prev = (lease or {}).get("holder")
                    why = "kézi átvétel" if forced else ("a másik gép nem jelez" if stale else "indulás")
                    log(f"[SZINKRON] átveszem az aktív szerepet ({why})")
                    Standby.force.clear()
                    Standby.stop()
                    if meta and meta.get("by") != me and meta.get("sha") != (_read_json(STATE_FILE, {}) or {}).get("applied_sha"):
                        apply_snapshot(sd, me, meta)
                    if meta:
                        reconcile_sent(float(meta.get("at") or 0))
                    my_since = time.time()
                    write_lease(sd, me, my_since)
                    time.sleep(12)
                    chk = read_lease(sd) or {}
                    if chk.get("holder") != me:
                        log("[SZINKRON] közben a másik gép is átvette: visszalépek.")
                        Standby.start()
                        continue
                    srv.start()
                    state = "active"
                    last_sig = None
                    if prev and prev != me:
                        _tg(f"🔁 {me} átvette az irányítást ({why}). A rendszer ezen a gépen fut tovább, a legfrissebb adatokkal.")
        except Exception as exc:
            log(f"[HIBA] ciklus: {str(exc)[:200]}")
        time.sleep(BEAT_S)


def cmd_status():
    cfg = config()
    sd = cfg["sync_dir"]
    lease, meta = read_lease(sd), _read_json(sd / "snapshot_meta.json")
    t = lambda x: time.strftime("%m.%d %H:%M:%S", time.localtime(x)) if x else "-"
    print(f"Gép: {cfg['machine']} | közös mappa: {sd}")
    print(f"Aktív: {(lease or {}).get('holder', '-')} (jelzés: {t((lease or {}).get('beat'))})")
    print(f"Pillanatkép: {(meta or {}).get('by', '-')} {t((meta or {}).get('at'))}, {(meta or {}).get('files', 0)} fájl, {round(((meta or {}).get('bytes', 0)) / 1e6, 1)} MB")


def main(a):
    cmd = a[0] if a else "run"
    if cmd == "kulcs":
        from cryptography.fernet import Fernet
        if KEY_FILE.exists():
            print("Már van kulcs:", KEY_FILE)
        else:
            KEY_FILE.write_bytes(Fernet.generate_key())
            print("Kulcs létrehozva:", KEY_FILE, "\nEzt a fájlt MÁSOLD át a másik gép agent_ter mappájába (.sync_key néven).")
    elif cmd == "status":
        cmd_status()
    elif cmd == "push":
        cfg = config()
        print(make_snapshot(cfg["sync_dir"], cfg["machine"]))
    elif cmd == "bootstrap":
        cfg = config()
        print("behúzva:", apply_snapshot(cfg["sync_dir"], cfg["machine"]))
    elif cmd == "take":
        r = __import__("urllib.request").request.Request(f"http://127.0.0.1:{PORT}/take", data=b"", method="POST")
        print(__import__("urllib.request").request.urlopen(r, timeout=10).status)
    else:
        run()


if __name__ == "__main__":
    main(sys.argv[1:])
