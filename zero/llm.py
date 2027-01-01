"""Claude-futás (claude -p) a fiókon át, API-kredit nélkül. Csak szöveg megy be és jön ki: eszközt nem kap (nem írhat fájlt, nem futtathat parancsot).

Védelem: ha a heti Claude-keret a küszöb fölött van (config.CLAUDE_WEEKLY_STOP), nem indít új futást, hogy az üzlet (AGY, AGY 2, Telegram)
ne maradjon keret nélkül. Időkorlát és érthető magyar hibaüzenet minden hibára.
"""
import glob
import json
import os
import re
import subprocess
import threading
from pathlib import Path

from . import config, engine

_SEM = threading.Semaphore(2)                      # egyszerre legfeljebb 2 futás


def exe():
    base = os.path.expandvars(r"%APPDATA%\Claude\claude-code")
    m = sorted(glob.glob(base + r"\*\claude.exe") + glob.glob(base + r"\*\*\claude.exe"), key=os.path.getmtime)
    if m:
        return m[-1]
    c = Path.home() / ".local" / "bin" / "claude.exe"
    return str(c) if c.exists() else ""


def token():
    tok = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    if tok:
        return tok
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, "CLAUDE_CODE_OAUTH_TOKEN")[0] or "")
    except Exception:
        return ""


def weekly_used():
    """A heti Claude-keret használata százalékban, vagy None, ha nem olvasható."""
    d7 = ((engine.summary().get("claude") or {}).get("d7"))
    return d7 if isinstance(d7, (int, float)) else None


def budget_ok():
    """False, ha a heti keret a küszöb fölött van. Ha a keret nem olvasható, engedi (a motor nélkül is dolgozhat)."""
    d7 = ((engine.summary().get("claude") or {}).get("d7"))
    from . import settings
    return not (isinstance(d7, (int, float)) and d7 >= settings.claude_stop())


SYSTEM = ("Magyar és szlovák nyelvű üzleti asszisztens vagy. Pontosan azt add vissza, amit a feladat kér, magyarázat és bevezető nélkül. "
          "Minden szöveged hibátlan helyesírású és fogalmazású (magyarul és szlovákul is), nagybetű csak mondat elején és tulajdonnévnél: magyarul az ön, önnek, önök mondat közben kisbetű.")


def _neutral_dir():
    """Üres, a felhasználói mappákon kívüli munkamappa: a Claude innen nem talál CLAUDE.md-t és projektmemóriát."""
    d = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".") / "zero_llm"
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def ask(prompt, model="sonnet", timeout=240, tools="", cwd=None):
    """Vissza: {"ok": True, "text": ...} vagy {"ok": False, "msg": érthető ok}."""
    ex = exe()
    if not ex:
        return {"ok": False, "msg": "A Claude nem található ezen a gépen."}
    if not budget_ok():
        return {"ok": False, "msg": "A heti Claude-keret majdnem elfogyott, ezért most nem indítok új futást. A keret nullázódása után folytatom."}
    env = dict(os.environ, PYTHONUTF8="1")
    tok = token()
    if tok:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
    with _SEM:
        try:
            # Tokenspórolás (mérve: hívásonként ~4500 token kevesebb): semleges mappa (nem tölti be a Downloads CLAUDE.md-it és a memóriát), nincs hook/skill/MCP/beállítás,
            # rövid rendszerüzenet a Claude Code alapértelmezett helyett. A levél minősége a promptban lévő szabályokon múlik, azok változatlanok.
            cmd = [ex, "-p", "--model", model, "--output-format", "text", "--tools", tools, "--setting-sources", "", "--disable-slash-commands", "--strict-mcp-config",
                   "--no-session-persistence", "--system-prompt", SYSTEM]
            if tools:
                cmd += ["--allowedTools", tools]
            p = subprocess.run(cmd,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
                               cwd=cwd or _neutral_dir(), input=prompt, creationflags=0x08000000)   # a prompt stdin-en megy: a parancssor 32 ezer karakterre korlátos
        except subprocess.TimeoutExpired:
            return {"ok": False, "msg": "A Claude túl sokáig dolgozott, ezért megszakítottam."}
        except OSError:
            return {"ok": False, "msg": "A Claude nem indítható."}
    out = (p.stdout or "").strip()
    err = (p.stderr or "") + out
    if re.search(r"hit your .*limit|usage limit", err, re.I):
        return {"ok": False, "msg": "Elfogyott a Claude-keret, a nullázódás után folytatom."}
    if re.search(r"Failed to authenticate|OAuth session expired|Invalid API key|not logged in|/login", err, re.I):
        return {"ok": False, "msg": "A Claude-belépés lejárt, újra be kell léptetni."}
    if p.returncode != 0 or not out:
        return {"ok": False, "msg": "A Claude nem adott használható választ."}
    return {"ok": True, "text": out}


def ask_json(prompt, model="sonnet", timeout=240, tools="", cwd=None):
    r = ask(prompt, model, timeout, tools, cwd)
    if not r["ok"]:
        return r
    t = r["text"]
    try:
        return {"ok": True, "data": json.loads(t[t.index("{"):t.rindex("}") + 1])}
    except (ValueError, json.JSONDecodeError):
        return {"ok": False, "msg": "A Claude válasza nem volt értelmezhető, újrapróbálom."}
