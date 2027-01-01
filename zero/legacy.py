"""Az Ügynök-tér tudásának átvétele Zero memóriájába: az AGY tudása (agy_tudas.md), a munkautasítás, a levélminta, az utánkövető levelek, az akció és a termékleírás.
Minden fejezet külön, címkézett, szerkeszthető bejegyzés lesz (címke: "átvett"). Az átvétel egyszeri és ismételhető: ugyanolyan című bejegyzést nem duplikál.
Az eredeti fájlokat nem módosítja."""
import json
import re
import sqlite3

from . import config, memory

TAG = "átvett"


def _read(name):
    try:
        return (config.ENGINE_DIR / name).read_text(encoding="utf-8")
    except OSError:
        return ""


def _sections(text):
    """A markdown '## ' fejezetekre bontása: [(cím, szöveg)]. A cím előtti rész 'Bevezető'."""
    parts = re.split(r"^##\s+", text, flags=re.M)
    out = []
    if parts and parts[0].strip():
        out.append(("Bevezető", re.sub(r"^#.*\n", "", parts[0]).strip()))
    for p in parts[1:]:
        head, _, body = p.partition("\n")
        if body.strip():
            out.append((head.strip().rstrip("."), body.strip()))
    return out


def _product_docs():
    db = config.ENGINE_DIR.parent / "data" / "db.sqlite3"
    try:
        conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            r = conn.execute("SELECT product_docs FROM openoutreach_config_siteconfig LIMIT 1").fetchone()
            return (r[0] or "") if r else ""
        finally:
            conn.close()
    except sqlite3.Error:
        return ""


def imported():
    return any(TAG in i["tags"] for i in memory.list_items())


def _chunks(text, size=7200):
    out, cur = [], ""
    for line in str(text).splitlines():
        if len(cur) + len(line) > size and cur:
            out.append(cur)
            cur = ""
        cur += line + "\n"
    return out + ([cur] if cur.strip() else [])


def import_all(force=False, brain=None):
    """Vissza: a létrehozott bejegyzések száma."""
    if imported() and not force:
        return 0
    existing = {i["title"] for i in memory.list_items()} | {i["title"] for i in memory.list_items(archived=True)}     # az archiváltat nem hozza vissza
    n = 0

    def add(kind, title, body, tags):
        nonlocal n
        title = title[:120]
        if title in existing or len(body.strip()) < 20:
            return
        if memory.upsert(kind, title, body[:8000], tags=[TAG] + tags, author="zero", system=True)["ok"]:
            existing.add(title)
            n += 1
    for head, body in _sections(_read("agy_tudas.md")):
        add("playbook" if re.search(r"menet|folyamat|ellenőriz|válaszok|mikor", head, re.I) else "rule", f"Tudás: {head}", body, ["tudás"])
    for head, body in _sections(_read("AGY_MUNKAUTASITAS.md")):
        add("playbook", f"Munkautasítás: {head}", body, ["munkautasítás"])
    add("rule", "Levélminta (szlovák referencia-levél)", _read("levelminta.md"), ["levél", "minta"])
    add("playbook", "Utánkövető levelek (lánc)", _read("lanc_uzenetek.md"), ["levél", "utánkövetés"])
    for p in sorted((config.ENGINE_DIR / "agy_adatok" / "akcio").glob("*.md")) if (config.ENGINE_DIR / "agy_adatok" / "akcio").exists() else []:
        add("rule", f"Akció: {p.stem}", p.read_text(encoding="utf-8"), ["akció", "termék"])
    for key, title, tags in (("tudott_tenyek", "Tudott tények (AGY)", ["tények"]), ("tanult", "Tanult leckék (AGY)", ["tanult"]), ("informacios_fajlok", "Információs fájlok (termékismertetők)", ["termék", "info"])):
        txt = (brain or {}).get(key)
        if not txt:
            continue
        if isinstance(txt, list):
            txt = "\n".join(f"- {x}" if isinstance(x, str) else "- " + json.dumps(x, ensure_ascii=False) for x in txt)
        elif not isinstance(txt, str):
            txt = json.dumps(txt, ensure_ascii=False, indent=1)
        for i, ch in enumerate(_chunks(txt), 1):
            add("rule", f"{title} {i}", ch, tags)
    docs = _product_docs()
    if docs:
        for i, (head, body) in enumerate(_sections("## Bevezető\n" + docs) or [("Termékleírás", docs)]):
            add("company", f"Termékleírás és szabályok: {head}", body, ["termék"])
    try:
        from . import taxonomy
        taxonomy.apply()                                      # típus és terület-címkék, termék- és árbejegyzések
    except Exception:
        pass
    return n
