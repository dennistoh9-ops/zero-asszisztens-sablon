"""Piac-felismerés: egy cím vagy cég magyar (HU) vagy szlovák (SK) piachoz tartozik-e. A NYELV más dolog: a válasz nyelve mindig az ügyfél levelének nyelve."""
import re


def _lead_country(addr):
    try:
        from . import pipeline, workflows
        a = str(addr or "").lower().strip()
        if not a:
            return ""
        dom = a.split("@")[-1].removeprefix("www.")
        for l in pipeline.list_leads(limit=1000):
            if str(l.get("email", "")).lower() == a or (l.get("domain") and str(l["domain"]).lower().removeprefix("www.") == dom and dom not in ("gmail.com", "freemail.hu", "citromail.hu", "centrum.sk", "azet.sk", "zoznam.sk", "post.sk")):
                return workflows.country_of(l) or l.get("country", "")
    except Exception:
        pass
    return ""


def of_email(addr, text=""):
    """'HU' vagy 'SK'. Sorrend: ismert lead országa, tartomány (.hu / .sk), a levél nyelve."""
    c = _lead_country(addr)
    if c in ("HU", "SK"):
        return c
    a = str(addr or "").lower()
    if a.endswith(".hu"):
        return "HU"
    if a.endswith(".sk"):
        return "SK"
    from . import runner
    return "HU" if runner.lang_of(text) == "hu" else "SK"


def reply_agent(market):
    return "replier" if market == "HU" else "replier_sk"


def writer_agent(market):
    return "writer_hu" if market == "HU" else "writer_sk"


def scout_agent(market):
    return "scout" if market == "HU" else "scout_sk"
