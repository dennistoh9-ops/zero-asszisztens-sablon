"""Zero, a főfőnök minden beérkező levelet ELOLVAS, ÉRTELMEZ, és a parancsot a megfelelő agentnek ADJA ÁT:
- leiratkozás / nem kér  -> Megfelelés: tiltólista, nem kap több levelet, válasz nem megy;
- meeting-kérés          -> Meeting: a meeting rögzül javasolt időpontokkal, és a válaszíró is megkapja;
- minden más             -> a piac válaszolója: Válaszoló (HU) a magyar piacnak, Válaszoló (SK) a szlovák piacnak. A válasz nyelve a beérkezett levél nyelve.
A döntés minden esetben látszik az Élő tevékenységben. Régi (indításkor meglévő) leveleket nem dolgoz fel újra."""
import re
import threading
import time
import unicodedata

from . import events, markets, meetings, pipeline, registry, runner
from .store import Store

_S = Store("triage.json", {"seen": {}, "first": True})
AUTO = ("automatic reply", "auto-reply", "autoreply", "out of office", "automaticka odpoved", "automatikus valasz", "szabadsagon", "dovolenk", "nem vagyok elerheto",
        "we have received your", "megkaptuk", "dakujeme za vas email", "this is an automated")
UNSUB = ("nem kerek", "ne irjon", "ne keressen", "ne kuldjon", "leiratkoz", "toroljon", "nem erdekel", "nem kell", "nechcem", "nezaujima", "neposielajte", "odhlasit", "prestante",
         "unsubscribe", "remove me", "not interested", "do not contact", "stop emailing")
MEET = ("meeting", "talalkozo", "talalkozz", "megbeszel", "hivjon fel", "hivjanak", "hivjon minket", "hivjon engem", "stretnutie", "stretnut", "zavolajte", "zavolajte mi", "call me", "schedule a", "video hiv", "online egyeztet", "bejohet", "beszeljunk telefonon", "hivjon telefonon", "telefonon egyeztet", "telefonon megbeszel")
INTEREST = ("erdekel", "erdekes", "ajanlat", "kerem", "szeretnem", "zaujima", "mam zaujem", "ponuka", "cenu", "interested", "offer", "pricing", "quote")


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


_QUOTE = re.compile(r"(?im)^(>.*|on .{5,120} wrote:.*|\d{4}\.? .{3,40} .{0,120}(irta|írta):.*|d[nň]a .{5,120} nap[ií]sal.*|-{2,}\s*(original|eredeti|forwarded).*|from:.*|felad[oó]:.*)$")


def own_text(body):
    """Csak amit az ügyfél maga írt: az idézett (mi levelünk, aláírás) rész levágva, mert abban a mi saját szavaink vannak (pl. 'időpont', 'telefon')."""
    out = []
    for ln in str(body or "").splitlines():
        if _QUOTE.match(ln.strip()):
            break
        out.append(ln)
    return " ".join(out)


def classify(subject, body):
    """Egyszerű, költségmentes értelmezés. Vissza: 'unsubscribe' | 'meeting' | 'interest' | 'other'. A leiratkozás erősebb a meetingnél."""
    t = _n(subject) + " " + _n(own_text(body))
    if any(k in t for k in AUTO):
        return "auto"
    if any(k in t for k in UNSUB):
        return "unsubscribe"
    if any(k in t for k in MEET):
        return "meeting"
    if any(k in t for k in INTEREST):
        return "interest"
    return "other"


def handled(reply_id):
    """True, ha Zero már elintézte (pl. leiratkozás), ezért válasz nem készül."""
    return bool(_S.load()["seen"].get(str(reply_id), {}).get("handled"))


def assignment(reply_id):
    return _S.load()["seen"].get(str(reply_id), {})


def _lead_for(addr):
    a = str(addr or "").lower()
    return next((l for l in pipeline.list_leads(limit=1000) if str(l.get("email", "")).lower() == a), None)


def process(item, E):
    """Egy új beérkezett levél: értelmezés és átadás. Vissza: a döntés rekordja."""
    addr, subj, body = item.get("from_addr", ""), item.get("subject", ""), item.get("body", "") or ""
    lang = runner.lang_of(body)
    market = markets.of_email(addr, body)
    intent = classify(subj, body)
    rep_agent = markets.reply_agent(market)
    who = registry.get(rep_agent)["name"]
    lname = {"hu": "magyarul", "sk": "szlovákul", "en": "angolul"}[lang]
    pre = f"Levél érkezett: {item.get('from') or addr} ({'magyar' if market == 'HU' else 'szlovák'} piac, {lname} írt)."
    rec = {"at": time.time(), "intent": intent, "lang": lang, "market": market, "agent": rep_agent, "handled": False}
    lead = _lead_for(addr)
    if intent == "auto":
        rec.update(handled=True, agent="zero")
        events.emit("info", f"{pre} Ez automatikus válasz (pl. szabadság vagy visszaigazolás), nem az igazi. Nem válaszolunk rá, várjuk a valódi választ.", agent="zero")
        return rec
    if intent == "unsubscribe":
        try:
            E.dnc_add(addr, (lead or {}).get("name", ""), addr.split("@")[-1], "kérte, hogy ne írjunk neki (Zero értelmezte)", "zero")
        except Exception:
            pass
        if lead:
            pipeline.update(lead["id"], status="lost")
        rec.update(handled=True, agent="compliance")
        events.emit("info", f"{pre} Értelmezés: nem kér több levelet. Átadtam a Megfelelésnek: tiltólistára tette, nem kap több levelet, válasz nem megy.", agent="zero")
        events.emit("task", f"Tiltólistára tettem: {addr}.", agent="compliance", level="success")
    elif intent == "meeting":
        m = meetings.add((lead or {}).get("name") or item.get("from") or addr, "", addr, None, f"Zero értelmezte: meeting-kérés a levélben ({subj[:80]}).", lead_id=(lead or {}).get("id", ""))
        if lead:
            pipeline.update(lead["id"], status="replied")
        rec.update(meeting=(m.get("meeting") or {}).get("id", ""))
        events.emit("info", f"{pre} Értelmezés: meetinget kér. A Meeting agentnek adtam: rögzítette javasolt időpontokkal. A választ {who} írja, {lname}.", agent="zero")
    else:
        if lead:
            pipeline.update(lead["id"], status="replied")
        what = {"interest": "érdeklődik", "other": "választ vár"}[intent]
        events.emit("info", f"{pre} Értelmezés: {what}. Átadtam a következőnek: {who}. A válasz azon a nyelven készül, amelyiken írt ({lname}).", agent="zero")
    return rec


def tick(E):
    items = [i for i in (E.replies_list().get("items") or []) if i.get("kind") == "reply" and not i.get("purged") and i.get("id")]
    d = _S.load()
    if d.get("first"):                                       # induláskor a meglévő levelek nem számítanak újnak
        def mark(x):
            for i in items:
                x["seen"][str(i["id"])] = {"at": time.time(), "old": True}
            x["first"] = False
        _S.update(mark)
        return 0
    n = 0
    for it in items:
        rid = str(it["id"])
        if rid in d["seen"] or it.get("answers"):
            continue
        rec = process(it, E)
        _S.update(lambda x, r=rid, c=rec: x["seen"].__setitem__(r, c))
        n += 1
    return n


def _loop():
    from . import host
    while True:
        time.sleep(30)
        try:
            if host.E is not None:
                tick(host.E)
        except Exception:
            pass


def start():
    from . import health
    t = threading.Thread(target=_loop, daemon=True)
    t.start()
    health.register("triage", "zero", "a beérkező levelek értelmezése", t)
