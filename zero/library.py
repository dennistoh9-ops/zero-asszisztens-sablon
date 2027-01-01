"""Az agency-agents katalógus (MIT licenc): a teljes lista kereshető, a válogatott agentek promptja a munkásokhoz kerül."""
import re
import threading
from pathlib import Path

from . import config

_LOCK = threading.Lock()
_CACHE = {"items": None}
_FM = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def parse(path):
    """Egy agent-fájl: frontmatter (name, description, emoji, vibe, color) és a törzs. Hibás fájl: None."""
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    meta, body = {}, raw
    m = _FM.match(raw)
    if m:
        body = raw[m.end():]
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("'")
    if not meta.get("name"):
        return None
    return {"name": meta["name"], "description": meta.get("description", "")[:400], "emoji": meta.get("emoji", ""),
            "vibe": meta.get("vibe", ""), "color": meta.get("color", ""), "body": body.strip(), "file": Path(path).name}


def catalog():
    """Minden katalógus-agent (törzs nélkül): kategória, név, leírás. Egyszer olvassa be, utána gyorsítótárból."""
    with _LOCK:
        if _CACHE["items"] is not None:
            return _CACHE["items"]
        out = []
        base = config.LIBRARY / "all"
        for p in sorted(base.rglob("*.md")) if base.exists() else []:
            a = parse(p)
            if a:
                out.append({"category": p.parent.name, "file": p.name, "name": a["name"], "description": a["description"],
                            "emoji": a["emoji"], "vibe": a["vibe"]})
        _CACHE["items"] = out
        return out


def search(q="", category="", limit=60):
    q = (q or "").strip().lower()
    res = []
    for a in catalog():
        if category and a["category"] != category:
            continue
        if q and q not in (a["name"] + " " + a["description"] + " " + a["vibe"]).lower():
            continue
        res.append(a)
        if len(res) >= limit:
            break
    return res


def categories():
    out = {}
    for a in catalog():
        out[a["category"]] = out.get(a["category"], 0) + 1
    return out


def prompt_for(filename, max_chars=9000):
    """A válogatott agent promptja (törzs). A munkás-futásnál a Zero-szabályok ELÉ kerül a saját kontextus, ezt utána kapja."""
    p = config.LIBRARY / filename
    a = parse(p) if p.exists() else None
    return (a["body"][:max_chars] if a else "")
