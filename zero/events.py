"""Eseménybusz: minden, amit a dashboard élőben mutat (agent-jelentések, új leadek, hibák). Az SSE kapcsolatok ebből kapnak.

Szabály (a tulajdonos): a felületen semmi technikai nem jelenhet meg (API-útvonal, JSON, fájlútvonal, token), ezért a szöveg
a közzététel előtt tisztítva kerül ki (scrub).
"""
import re
import threading
import time
from collections import deque

_LOCK = threading.Condition()
_RING = deque(maxlen=600)
_SEQ = [0]

_SCRUB = [
    (re.compile(r"[A-Za-z]:\\[^\s\"']+"), "[fájl]"),
    (re.compile(r"(?<![\w/])/(?:api|data|zero)/[\w./\-?=&]+"), ""),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{12,}|[A-Za-z0-9_\-]{30,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,})"), "[titok]"),
    (re.compile(r"\{[^{}]{0,400}\}"), ""),
    (re.compile(r"(?i)(?:/\s*)?graphify(?:[-_.]\w+)*|graph\.json|CLAUDE\.md"), ""),
    (re.compile(r"\s{2,}"), " "),
]


def scrub(text):
    t = str(text or "")
    for pat, rep in _SCRUB:
        t = pat.sub(rep, t)
    return t.strip()


def emit(kind, text, agent="zero", level="info", **extra):
    """kind: info|lead|mail|meeting|task|warn|error|voice. Visszaadja az eseményt."""
    ev = {"t": time.time(), "kind": kind, "agent": agent, "level": level, "text": scrub(text)[:400]}
    ev.update({k: v for k, v in extra.items() if isinstance(v, (str, int, float, bool)) or v is None})
    with _LOCK:
        _SEQ[0] += 1
        ev["seq"] = _SEQ[0]
        _RING.append(ev)
        _LOCK.notify_all()
    return ev


def since(seq, limit=200):
    with _LOCK:
        return [e for e in _RING if e["seq"] > seq][-limit:]


def last_seq():
    with _LOCK:
        return _SEQ[0]


def wait_for(seq, timeout=20):
    """SSE-hez: vár, amíg új esemény nem jön (vagy lejár az idő), és visszaadja az újakat."""
    with _LOCK:
        if _SEQ[0] <= seq:
            _LOCK.wait(timeout)
        return [e for e in _RING if e["seq"] > seq]
