"""Graphify a Zero-ban: a rendszer saját kódjáról helyben épített tudásgráf (tree-sitter, LLM nélkül, ingyen).
Az agentek (Zero, AGY, a piaci Levélírók és Válaszolók) ebből kapnak célzott kivonatot, ha a feladat a rendszer működéséről, hibáról vagy kódról szól,
így nem kell fájlokat olvasniuk vagy hosszú leírást a promptba tenni. Levélírásnál nem használjuk: ott a cég tudása és a szabályok a forrás."""
import os
import re
import subprocess
import threading
import time
import unicodedata

from . import config

EXE = os.environ.get("ZERO_GRAPHIFY") or "graphify"
_CACHE = {}
_LOCK = threading.Lock()
SYSTEM_WORDS = ("kod", "hiba", "bug", "funkcio", "fajl", "hogyan mukodik", "miert nem", "miert all", "agent", "ugynok", "autopilot", "kvota", "engedely", "dashboard",
                "szoftver", "rendszer", "beallitas", "sor", "feladat", "tokenek", "telegram bot", "motor", "javit")


def available():
    return os.path.exists(EXE) and (config.ROOT / "graphify-out" / "graph.json").exists()


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def about_system(text):
    """A tulajdonos üzenete a rendszer működéséről / hibájáról / kódjáról szól-e (akkor segít a gráf)."""
    t = _n(text)
    return any(w in t for w in SYSTEM_WORDS)


def query(question, budget=700, timeout=25):
    """Célzott kivonat a gráfból. Üres szöveg, ha nincs gráf vagy hiba van (a hívó ilyenkor gráf nélkül dolgozik). Egy órán át gyorsítótárból."""
    q = re.sub(r"\s+", " ", str(question or "")).strip()[:300]
    if not q or not available():
        return ""
    key = (q, budget)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < 3600:
            return hit[1]
    try:
        p = subprocess.run([EXE, "query", q, "--budget", str(budget)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           cwd=str(config.ROOT), env=dict(os.environ, PYTHONUTF8="1"), creationflags=0x08000000)
        out = (p.stdout or "").strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    with _LOCK:
        _CACHE[key] = (time.time(), out)
        if len(_CACHE) > 60:
            _CACHE.pop(next(iter(_CACHE)))
    return out


def refresh_async():
    """Induláskor a gráf frissítése a háttérben (másodpercek, LLM nélkül, ingyen): a gráf a mai kódot tükrözi."""
    def run():
        if not os.path.exists(EXE):
            return
        try:
            subprocess.run([EXE, "update", "."], capture_output=True, timeout=300, cwd=str(config.ROOT), env=dict(os.environ, PYTHONUTF8="1"), creationflags=0x08000000)
        except (OSError, subprocess.TimeoutExpired):
            pass
    threading.Thread(target=run, daemon=True).start()
