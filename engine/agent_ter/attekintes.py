"""MINDEN egy helyen a Claude Code chatnek: AGY, lead-keresés, kiküldendő és elküldött levelek, beérkező levelek, Kuka,
kérdések, tudás/memória, Telegram és a lánc (AGY 2 <-> AGY) naplója. Csak olvas, semmit nem módosít.

Futtatás:  PYTHONUTF8=1 .venv/Scripts/python.exe -X utf8 agent_ter/attekintes.py [resz]
resz (opcionális): leadek | levelek | bejovo | kuka | agy | telegram | lanc | csatorna | minden (alap)
"""
import json
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8765"
import os as _os
_slug = str(Path(__file__).resolve().parent.parent.parent.parent).replace(":", "-").replace("\\", "-").replace("/", "-")
MEM = Path(_os.environ.get("AGENT_TER_MEM_DIR") or Path.home() / ".claude" / "projects" / _slug / "memory")


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as exc:
        return {"_hiba": str(exc)}


def ts(x):
    try:
        return time.strftime("%m.%d %H:%M", time.localtime(float(x)))
    except Exception:
        return "?"


def short(t, n=110):
    t = " ".join(str(t or "").split())
    return t if len(t) <= n else t[: n - 1] + "…"


def tail(path, n):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except OSError:
        return []


def leadek():
    s = get("/api/state")
    if "_hiba" in s:
        print("❗ A szerver nem érhető el:", s["_hiba"]); return
    print(f"## LEAD-KERESÉS  (fut: {'IGEN' if s.get('running') else 'nem'} {s.get('run_mode') or ''})")
    leads = s.get("leads", [])
    st = Counter(str(l.get("status") or l.get("state") or l.get("stage") or "?") for l in leads)
    print(f"Leadek: {len(leads)} | állapot szerint: {dict(st)}")
    for l in leads[-8:]:
        print(" -", short(l.get("name") or l.get("company") or l.get("title"), 50), "|", l.get("status") or l.get("state") or "", "|", short(l.get("email") or "", 40))
    print(f"Keresések eddig: {len(s.get('searches', []))}")


def levelek():
    d = get("/api/drafts")
    if "_hiba" in d:
        print("❗", d["_hiba"]); return
    ds = d.get("drafts", [])
    st = Counter((x.get("status"), ((x.get("review") or {}).get("status"))) for x in ds)
    print(f"## HIDEG LEVELEK  (ma elküldve: {d.get('sent_today')}/{d.get('daily_cap')})")
    print("Állapot (státusz, Agy-ellenőrzés):", dict(st))
    wait = [x for x in ds if x.get("status") == "draft"]
    print(f"Kiküldésre vár: {len(wait)}")
    for x in wait:
        print(f" - [{(x.get('review') or {}).get('status')}] {x.get('to')} | {short(x.get('subject'), 70)}")
    sent = sorted([x for x in ds if x.get("status") == "sent"], key=lambda x: float(x.get("sent_at") or 0))[-6:]
    print("Utoljára elküldve:")
    for x in sent:
        print(f" - {ts(x.get('sent_at'))} {x.get('to')} | {short(x.get('subject'), 70)}")


def bejovo():
    r = get("/api/replies")
    if "_hiba" in r:
        print("❗", r["_hiba"]); return
    it = [x for x in r.get("items", []) if not x.get("purged")]
    print(f"## BEÉRKEZŐ LEVELEK  ({len(it)} db, utolsó ellenőrzés: {ts(r.get('checked'))})")
    for x in sorted(it, key=lambda x: float(x.get("at") or 0))[-12:]:
        rv = (x.get("review") or {}).get("status", "")
        ans = "✅ megválaszolva" if x.get("answers") else ("🚫 nemet mondott" if x.get("decline") else rv)
        print(f" - {ts(x.get('at'))} {short(x.get('from'), 45)} | {short(x.get('subject'), 50)} | {ans}")
        print(f"     {short(x.get('body'), 160)}")


def kuka():
    r = get("/api/replies")
    d = get("/api/drafts")
    dl = r.get("deleted", []) if isinstance(r, dict) else []
    tr = d.get("trashed", []) if isinstance(d, dict) else []
    print(f"## KUKA  (levél: {len(dl)}, piszkozat: {len(tr)})")
    for x in (dl or [])[-8:]:
        print(" -", ts(x.get("at")), short(x.get("from"), 45), "|", short(x.get("subject"), 50))
    for x in (tr or [])[-5:]:
        print(" - piszkozat:", short(x.get("to") or x.get("company"), 45), "|", short(x.get("subject"), 50))


def agy():
    a = get("/api/agy")
    if "_hiba" in a:
        print("❗", a["_hiba"]); return
    print(f"## AGY  (beállítások: {a.get('settings')})")
    print(f"Nyitott kérdések (KÉRDÉSEK kosár): {len(a.get('open', []))}")
    for q in a.get("open", []):
        print(f" - [{q.get('kind')}] {short(q.get('question'), 150)}")
    facts = a.get("facts", [])
    print(f"Közös tudás (tények): {len(facts)}, tanult leckék: {len(a.get('lessons', []))}")
    for f in facts[-6:]:
        print(f" - {short(f.get('q'), 60)} => {short(f.get('a'), 110)}")
    j = get("/api/jobs")
    pend = j.get("pending", []) if isinstance(j, dict) else []
    print(f"Várakozó feladatok: {dict(Counter(x['type'] for x in pend))}")
    print("AGY-munka napló (utolsó sorok):")
    for line in tail(HERE / "agy_munkas.log", 6):
        print("  ", short(line, 160))


def telegram():
    print("## TELEGRAM (AGY 2 beszélgetés, a memória-naplóból)")
    for line in tail(MEM / "telegram-beszelgetes.md", 15):
        print("  ", short(line, 200))


def lanc():
    c = get("/api/chain")
    print("## LÁNC (AGY 2 <-> AGY, élő napló)")
    for line in (c.get("lines") or [])[-30:]:
        print("  ", short(line, 180))
    if "_hiba" in c:
        print("❗", c["_hiba"])


def csatorna():
    print("## AGY 2 -> CLAUDE CODE CSATORNA")
    for line in tail(HERE / "agy2_claude_csatorna.md", 12):
        print("  ", short(line, 220))


PARTS = {"leadek": leadek, "levelek": levelek, "bejovo": bejovo, "kuka": kuka, "agy": agy, "telegram": telegram, "lanc": lanc, "csatorna": csatorna}

if __name__ == "__main__":
    want = sys.argv[1] if len(sys.argv) > 1 else "minden"
    for name, fn in PARTS.items():
        if want in ("minden", name):
            fn()
            print()
