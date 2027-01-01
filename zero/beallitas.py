"""A használó cégadatai és levélszabályai. Minden a beallitas.json fájlból jön (minta: beallitas.example.json). Kitöltés nélkül nem megy ki hideglevél."""
import json
import re

from . import config

FILE = config.ENGINE_DIR / "beallitas.json"
EMPTY = {"ceg": "", "tulajdonos": "", "szerep": "", "termekek": [], "kotelezo_elemek": [], "tiltott_kifejezesek": [], "tiltott_targyszavak": [], "celcsoport": [], "kizart_cegek": [], "lancok_kihagyasa": False}


def load():
    try:
        d = json.loads(FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        d = {}
    return {k: d.get(k) or v for k, v in EMPTY.items()} if isinstance(d, dict) else dict(EMPTY)


def ready():
    d = load()
    return bool(str(d["ceg"]).strip() and str(d["tulajdonos"]).strip())


def sender():
    d = load()
    return f"{d['tulajdonos'] or '[TULAJDONOS NEVE]'} ({d['ceg'] or '[CÉG NEVE]'}" + (f", {d['szerep']}" if d["szerep"] else "") + ")"


def problems(subject, body):
    """A használó saját szabályai szerinti hibák. A beállítás hiánya is hiba, így üres sablonnal nem küldhető levél."""
    d = load()
    if not ready():
        return ["Még nincs kitöltve a beallitas.json (cég és tulajdonos): addig nem küldhető levél."]
    out = []
    for w in d["tiltott_kifejezesek"]:
        if str(w).strip() and str(w).lower() in (subject + " " + body).lower():
            out.append(f"Tiltott kifejezés a saját szabályai szerint: '{w}'.")
    for w in d["tiltott_targyszavak"]:
        if str(w).strip() and str(w).lower() in subject.lower():
            out.append(f"A tárgyban tiltott szó: '{w}'.")
    for it in d["kotelezo_elemek"]:
        name, pat = (it.get("nev"), it.get("minta")) if isinstance(it, dict) else (it, re.escape(str(it)))
        try:
            if pat and not re.search(pat, body, re.I | re.S):
                out.append(f"Hiányzik a levélből: {name}.")
        except re.error:
            out.append(f"Hibás minta a beallitas.json fájlban: {name}.")
    return out
