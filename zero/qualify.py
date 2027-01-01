"""Lead-minősítés (0-100): elérhetőség, a használó célcsoportja és a tiltólista alapján.

Kemény kizárás: nincs név, lezárt/megszűnt hely, a használó által kizárt cég, a tiltólistán vagy már megkeresett. A pontszám csak a többit rangsorolja.
A szabályok szándékosan egyszerűek és kiírhatók: minden pontszám mellé megy az ok, hogy a tulajdonos lássa, miért A, B vagy C.
"""
import re
import unicodedata
from urllib.parse import urlparse

from . import beallitas

GENERIC_NAMES = {"podnik", "kavarna", "kaviaren", "restauracia", "restaurant", "cafe", "bar", "pub", "salon", "obchod", "predajna", "kadernictvo", "fodraszat",
                 "etterem", "kavezo", "bufe", "bistro", "pizzeria", "bolt", "uzlet", "szalon", "cukraszda", "pekseg", "hotel"}
SOCIAL = ("facebook.com", "instagram.com", "linktr.ee", "business.site", "google.com", "tiktok.com", "youtube.com")


def _n(t):
    return re.sub(r"[^a-z0-9& ]+", "", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()).strip()


def is_chain(name, brand=""):
    """A beallitas.json kizart_cegek listáján szereplő cég vagy márka."""
    nn, bn = _n(name), _n(brand)
    for c in filter(None, map(_n, beallitas.load()["kizart_cegek"])):
        if nn == c or bn == c or re.search(rf"(^|\s){re.escape(c)}(\s|$)", nn) or (bn and re.search(rf"(^|\s){re.escape(c)}(\s|$)", bn)):
            return True
    return False


def domain_of(url):
    try:
        h = (urlparse(url if "://" in url else "http://" + url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def score(lead, blocked_domains=(), blocked_emails=(), known=(), chain_domains=()):
    """Vissza: {"score", "tier" (A>=70, B>=45, C), "reasons": [...], "reject": "" vagy ok}."""
    reasons, s = [], 0
    name = lead.get("name", "")
    dom = domain_of(lead.get("website", ""))
    email = (lead.get("email") or "").lower()

    def reject(why):
        return {"score": 0, "tier": "X", "reasons": [why], "reject": why}
    if not name.strip():
        return reject("Nincs név.")
    if _n(name).strip(" .") in GENERIC_NAMES or len(_n(name).replace(" ", "")) < 3:
        return reject("Nincs használható név (általános megnevezés).")
    if lead.get("closed"):
        return reject("A hely megszűnt vagy lezárt.")
    if is_chain(name, lead.get("brand", "")):
        return reject("A kizárt cégek listáján van.")
    if dom and dom in chain_domains and beallitas.load()["lancok_kihagyasa"]:
        return reject("Ugyanaz a weboldal több helyen szerepel (valószínűleg lánc).")
    if dom and dom in blocked_domains or (email and (email in blocked_emails or email.split("@")[-1] in blocked_domains)):
        return reject("Tiltólistán van.")
    if (dom and dom in known) or (email and email in known):
        return reject("Már megkerestük vagy már a rendszerben van.")
    target = beallitas.load()["celcsoport"]
    if not target:
        s += 30                                                  # nincs megadott célcsoport: minden iparág egyforma
    elif lead.get("category", "") in target:
        s += 30
        reasons.append("A célcsoportba tartozik (+30)")
    else:
        s += 10
    if dom and not any(dom.endswith(x) for x in SOCIAL):
        s += 25
        reasons.append("Saját weboldala van (+25)")
    elif dom:
        s += 8
        reasons.append("Csak közösségi oldala van (+8)")
    else:
        reasons.append("Nincs weboldala, az email nehezen szerezhető")
    if email:
        own = bool(dom) and email.split("@")[-1].endswith(dom)
        s += 25 if own or not dom else 18
        reasons.append("Email már megvan (+25)" if own or not dom else "Email megvan, de idegen tartományon (+18)")
    if lead.get("phone"):
        s += 5
        reasons.append("Van telefonszáma (+5)")
    if lead.get("has_hours"):
        s += 5
        reasons.append("Nyitvatartása ki van írva, működő hely (+5)")
    if lead.get("address"):
        s += 5
    s = max(0, min(100, s))
    return {"score": s, "tier": "A" if s >= 70 else "B" if s >= 45 else "C", "reasons": reasons, "reject": ""}


def chain_domains_in(leads, threshold=3):
    """Weboldalak, amelyek a találatok között legalább threshold helyen szerepelnek: ezek láncok."""
    cnt = {}
    for l in leads:
        d = domain_of(l.get("website", ""))
        if d and not any(d.endswith(x) for x in SOCIAL):
            cnt[d] = cnt.get(d, 0) + 1
    return {d for d, c in cnt.items() if c >= threshold}
