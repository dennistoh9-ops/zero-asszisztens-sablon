"""Belső eszköznevek védelme: a levélben, a válaszban és az üzenetekben soha nem szerepelhet a /graphify, a graphify, a graphify-out, a CLAUDE.md,
a graph.json vagy a Claude Code parancsa. Ez a rendszer belső munkaeszköze, az ügyfélnek semmi köze hozzá."""
import re

_PAT = re.compile(r"(?i)(?:/\s*)?graphify(?:[-_.]\w+)*|graph\.json|GRAPH_REPORT\.md|CLAUDE\.md|\bgraphifyy\b")


def has_internal(*texts):
    return any(_PAT.search(str(t or "")) for t in texts)


_ON = re.compile(r"\bÖn\w*")


def polish(text):
    """Globális helyesírás-védelem a tulajdonosnak szóló magyar szövegre: az ön/önnek/önök mondat közben kisbetű, nagybetű csak mondat (vagy idézet, felsorolás) elején."""
    t = str(text or "")
    out, last = [], 0
    for m in _ON.finditer(t):
        before = t[:m.start()].rstrip(" \t")
        if before and before[-1] not in ".!?:\n„\"'(•-*–—" and not before.endswith(("Tisztelt", "Kedves")):
            out.append(t[last:m.start()] + "ö" + m.group(0)[1:])
            last = m.end()
    return ("".join(out) + t[last:]) if out else t


def strip(text):
    """Üzenetekből (Telegram, felület) kiveszi a belső eszköznevet, a maradék szöveg marad; és a magyar nagybetű-hibát is javítja."""
    t = _PAT.sub("", str(text or ""))
    return polish(re.sub(r"[ \t]{2,}", " ", t).strip())


REFUSAL = "Nem küldöm el: a szöveg belső eszköznevet (pl. graphify) tartalmaz, ez nem kerülhet levélbe."
