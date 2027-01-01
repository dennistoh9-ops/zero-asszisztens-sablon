"""Zero, a főfőnök: A tulajdonos parancsát megérti (magyarul, szabadon), és a megfelelő munkásnak adja. Név szerint is megszólíthatók az agentek
('Felderítő, keress fodrászt Győrben'). Amit nem ért, azt nem találgatja: visszakérdez.

Biztonsági szabály: az élő küldést kapcsolni csak a dashboardon lehet (hangfelismerési tévedés ne kapcsolhasson küldést). A tiltólista és a napi
korlát a motorban és a mailerben marad. A tulajdonos kifejezett célpont-parancsa (írj/küldj levelet X-nek) a duplikáció-védelem fölött áll (a motor ezt kezeli).
"""
import re
import unicodedata

from . import approvals, cal, engine, events, files, leads_osm, llm, meetings, notes, pipeline, registry, runner, settings, tasks, workflows

# (megjelenített név, keresett név, ország, ragozatlan alakok ékezet nélkül)
CITIES = [
    ("Budapest", "Budapest", "HU", ["budapest", "pest"]), ("Debrecen", "Debrecen", "HU", ["debrecen"]), ("Szeged", "Szeged", "HU", ["szeged"]),
    ("Miskolc", "Miskolc", "HU", ["miskolc"]), ("Pécs", "Pécs", "HU", ["pecs"]), ("Győr", "Győr", "HU", ["gyor"]),
    ("Nyíregyháza", "Nyíregyháza", "HU", ["nyiregyhaza"]), ("Kecskemét", "Kecskemét", "HU", ["kecskemet"]),
    ("Székesfehérvár", "Székesfehérvár", "HU", ["szekesfehervar"]), ("Szombathely", "Szombathely", "HU", ["szombathely"]),
    ("Szolnok", "Szolnok", "HU", ["szolnok"]), ("Tatabánya", "Tatabánya", "HU", ["tatabanya"]), ("Érd", "Érd", "HU", ["erd"]),
    ("Kaposvár", "Kaposvár", "HU", ["kaposvar"]), ("Sopron", "Sopron", "HU", ["sopron"]), ("Veszprém", "Veszprém", "HU", ["veszprem"]),
    ("Békéscsaba", "Békéscsaba", "HU", ["bekescsaba"]), ("Zalaegerszeg", "Zalaegerszeg", "HU", ["zalaegerszeg"]), ("Eger", "Eger", "HU", ["eger"]),
    ("Esztergom", "Esztergom", "HU", ["esztergom"]), ("Komárom", "Komárom", "HU", ["komarom"]), ("Mosonmagyaróvár", "Mosonmagyaróvár", "HU", ["mosonmagyarovar"]),
    ("Tata", "Tata", "HU", ["tata"]), ("Siófok", "Siófok", "HU", ["siofok"]), ("Keszthely", "Keszthely", "HU", ["keszthely"]),
    ("Gödöllő", "Gödöllő", "HU", ["godollo"]), ("Vác", "Vác", "HU", ["vac"]), ("Szentendre", "Szentendre", "HU", ["szentendre"]),
    ("Pozsony", "Bratislava", "SK", ["pozsony", "bratislava"]), ("Kassa", "Košice", "SK", ["kassa", "kosice"]),
    ("Nyitra", "Nitra", "SK", ["nyitra", "nitra"]), ("Komárno (Révkomárom)", "Komárno", "SK", ["komarno", "revkomarom"]),
    ("Dunaszerdahely", "Dunajská Streda", "SK", ["dunaszerdahely", "dunajska streda"]), ("Gúta", "Kolárovo", "SK", ["guta", "kolarovo"]),
    ("Érsekújvár", "Nové Zámky", "SK", ["ersekujvar", "nove zamky"]), ("Somorja", "Šamorín", "SK", ["somorja", "samorin"]),
    ("Galánta", "Galanta", "SK", ["galanta"]), ("Vágsellye", "Šaľa", "SK", ["vagsellye", "sala"]), ("Léva", "Levice", "SK", ["leva", "levice"]),
    ("Nagymegyer", "Veľký Meder", "SK", ["nagymegyer", "velky meder"]), ("Párkány", "Štúrovo", "SK", ["parkany", "sturovo"]),
    ("Szenc", "Senec", "SK", ["szenc", "senec"]), ("Nagyszombat", "Trnava", "SK", ["nagyszombat", "trnava"]),
    ("Besztercebánya", "Banská Bystrica", "SK", ["besztercebanya", "banska bystrica"]), ("Zsolna", "Žilina", "SK", ["zsolna", "zilina"]),
    ("Eperjes", "Prešov", "SK", ["eperjes", "presov"]), ("Rimaszombat", "Rimavská Sobota", "SK", ["rimaszombat", "rimavska sobota"]),
    ("Losonc", "Lučenec", "SK", ["losonc", "lucenec"]), ("Rozsnyó", "Rožňava", "SK", ["rozsnyo", "roznava"]),
    ("Trencsén", "Trenčín", "SK", ["trencsen", "trencin"]), ("Poprad", "Poprad", "SK", ["poprad"]),
]
_SUFFIX = r"(?:ban|ben|on|en|an|ba|be|bol|rol|ra|re|hoz|hez|nal|nel|ig|i|ai|ei|n|t|nak|nek|val|vel|tol)?"


def norm(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def find_cities(text):
    t = norm(text)
    out = []
    for disp, query, country, forms in CITIES:
        if any(re.search(rf"(?<![a-z]){re.escape(f)}{_SUFFIX}(?![a-z])", t) for f in forms):
            out.append((disp, query, country))
    return out[:3]


def parse_count(text, default=30):
    m = re.search(r"(\d{1,6})\s*(?:db|darab|lead|ugyfel|ceg|vallalkoz|uzlet|szalon|fodrasz|etterem|kavezo)", norm(text)) or re.search(r"(?<![\d:.])(\d{1,6})(?![\d:.])", norm(text))
    return max(5, min(workflows.MAX_LEADS, int(m.group(1)))) if m else default


URL_RE = re.compile(r"(?:https?://)?(?:www\.)?[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.(?:hu|sk|com|eu|cz|at|net|org|info|biz|shop|store|online)(?:/[^\s,;]*)?", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")


def _reply(text, **kw):
    from . import leakguard
    text = leakguard.strip(text)                       # belső eszköznév (graphify) nem kerül ki a válaszba
    r = dict({"ok": True, "reply": text}, **kw)
    if str(text).startswith("Megmutatom"):          # csak a dashboard nézetet váltó válasz: Telegramon nincs értelme, ott a beszélgetés válaszol tartalommal
        r["ui_only"] = True
    return r


HELP = ("Így parancsolhat nekem (magyarul, szabadon):\n"
        "• „Keress fodrászt Győrben” vagy „Felderítő, keress 30 kávézót Budapesten” (lead-keresés, minősítés, email, levél)\n"
        "• „Írj levelet a pelda.hu oldalnak” vagy „Írj levelet info@pelda.sk címre”\n"
        "• „Mi a helyzet?” (összefoglaló)  • „Foglalj meetinget a Példa Kft.-vel holnap 10:00-ra” (engedélyt kérek a naptárba foglaláshoz)\n"
        "• „Adj ötleteket” (jegyzetfal)  • „Írd fel: hívjam vissza a Példa Kft.-t”  • „Mi vár engedélyre?”  • „Mutasd a válaszokat”\n"
        "• „Mutasd a magyar A leadeket” (szűrés)  • Fájlt a Fájlok panelen tölthet fel (PDF, Word, Excel, CSV).")


def handle(text, source="app", allow_llm=True):
    """Vissza: {"ok", "reply", "agent", "task", "ui"}. A válasz emberi szöveg, technikai részlet nélkül."""
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw:
        return {"ok": False, "reply": "Nem hallottam parancsot."}
    if len(raw) > 1500:
        return {"ok": False, "reply": "Ez a parancs túl hosszú, kérem, rövidebben mondja el."}
    events.emit("voice" if source == "voice" else "info", f"A tulajdonos: {raw[:200]}", agent="zero")
    agent, body = registry.resolve(raw)
    n = norm(body)
    if agent and not agent["enabled"]:
        return _reply(f"{agent['name']} jelenleg szünetel. A dashboardon bekapcsolhatja.", agent=agent["id"])
    if agent and agent["id"] == "agy" and len(body) >= 3:               # "AGY, ..." közvetlen feladat a munkavezetőnek
        r = engine.command_agy(body)
        return _reply("Átadtam az AGY-nak, a jelentése az Élő tevékenységben és Telegramon érkezik." if r.get("ok") else (r.get("msg") or "Az AGY most nem érhető el."), agent="agy")
    mr = re.search(r"(?:hozz\s+letre|rogzits(?:d)?|ird\s+be|vegyel\s+fel|mentsd\s+el|adj\s+hozza|legyen)\s+(?:egy\s+)?(?:uj\s+)?szabaly(?:t)?\s*[:\-]\s*(.{8,})", n)
    if mr:                                                              # szabály csak a tulajdonos kifejezett parancsára jön létre (az AI magától soha)
        from . import memory
        i0 = len(n) - len(mr.group(1))
        txt = body[i0:].strip() if len(body) >= len(n) else mr.group(1)
        r = memory.upsert("rule", "A tulajdonos szabálya: " + txt[:70], txt[:4000], tags=["owner", "parancs"], author="owner")
        return _reply("Rögzítettem a szabályt a Tudás és szabályok oldalon." if r.get("ok") else (r.get("msg") or "Nem sikerült rögzíteni."), agent="zero", ui={"view": "knowledge"})
    if re.search(r"(?:elo|eles)\s*kuldes\s*(?:be|ki)?|kapcsold\s+be\s+a\s+kuldest", n) and re.search(r"\b(?:be|ki)\b|kapcsol", n):
        return _reply("Az élő küldést biztonsági okból csak a dashboardon, a felső sávban lévő kapcsolóval lehet átállítani.", agent="zero")
    # a jóváhagyott levelek kiküldése: A tulajdonos kifejezett parancsa, Claude nélkül, azonnal (a küldés védelmei érvényesek)
    if re.search(r"\b(?:kuld|kuldd|kuldj|kuldjed|kuldje|kuldjek|inditsd|indits|mehet|mehessen|mehessenek)\b", n) and re.search(r"level|email|e-mail|kuldes|jovahagyott", n) and re.search(r"jovahagy|ki\b|mind|osszes|kuldes", n) and not re.search(r"\b(?:irj|ird)\b", n) and not EMAIL_RE.search(raw) and not URL_RE.search(raw) and not re.search(r"\b(?:oldal|weboldal|cim|cimre)\w*\b", n):
        from . import host
        txt = host.send_all_approved()
        return _reply(txt, agent="agy", ui={"view": "outbox"})
    # átnevezés: "nevezd át a Felderítőt Amirra"
    if "nevezd at" in n:
        cand = [a for a in registry.all_agents() if norm(a["name"]) in n or any(norm(x) in n for x in a["aliases"])]
        mexp = re.search(r"(?:[íi]gy|[úu]gy|neve)\s*:?\s*([^\s.,;!?]+)\s*[.!?]*\s*$", body, re.I)
        if mexp:
            newname = mexp.group(1)
        else:
            newname = _strip_case(body.rstrip(". !?").split()[-1]) if body.split() else ""
        if len(cand) == 1 and newname:
            r = registry.rename(cand[0]["id"], newname)
            if r["ok"]:
                return _reply(f"{cand[0]['name']} mostantól {r['name']}. Ha nem ez a név, mondja: „Nevezd át {r['name']}t így: <új név>”.", agent="zero")
            return _reply(r["msg"], agent="zero")
        return _reply("Melyik agentet nevezzem át, és mire? Például: „Nevezd át a Felderítőt Amirra”, vagy pontosan: „Nevezd át a Felderítőt így: Amir”.", agent="zero")
    # helyzet, statisztika
    if source != "telegram" and re.search(r"mi\s+a\s+helyzet|statisztik|osszefoglal|jelentes|hany\s+(?:lead|level|meeting|ugyfel)|hogy\s+all|mennyi\s+(?:lead|level)", n):
        from . import stats
        if allow_llm:
            return _human(raw, stats.speech_summary(), agent="analyst")        # Zero értelmezi, mit kér pontosan (ma, héten, csak a levelek...), és azt mondja el
        return _reply(stats.speech_summary(), agent="analyst", ui={"view": "overview"})
    # meeting
    if re.search(r"meeting|talalkozo|idopont|egyeztet", n) and re.search(r"foglal|rogzit|vegy\s+fel|szervez|keszits|legyen", n):
        when = meetings.parse_when(raw)
        m2 = re.search(r"(?:meetinget|talalkozot|idopontot)\s+(?:a\s+|az\s+)?(.+?)(?:\s*-?\s*(?:vel|val)\b|\s+(?:holnap|holnaputan|ma|hetfo|kedd|szerda|csutortok|pentek|szombat|vasarnap|\d{4}-)|$)", body, re.I)
        company = (m2.group(1) if m2 else "").strip(" .,-")
        if not company:
            return _reply("Kivel foglaljam a meetinget? Például: „Foglalj meetinget a Példa Kft.-vel holnap 10:00-ra”.", agent="meeting")
        em = EMAIL_RE.search(raw)
        if not when:
            slots = cal.free_slots(n=3)
            r = meetings.add(company, email=em.group(0) if em else "")
            if not r["ok"]:
                return _reply(r["msg"], agent="meeting")
            txt = ", ".join(s.strftime("%m.%d. %H:%M") for s in slots) or "a közeljövőben nincs szabad idősáv"
            return _reply(f"Időpontot nem adott meg. Szabad időpontok: {txt}. Mondja meg, melyik legyen, például: „Foglalj meetinget a {company} cégnek {slots[0].strftime('%m.%d. %H:%M') if slots else 'holnap 10:00'}-ra”.",
                          agent="meeting", ui={"view": "meetings"})
        if not cal.within_hours(when):
            return _reply(f"Ez az időpont a beállított idősávon kívül esik ({cal.public()['from']} és {cal.public()['to']} között, hétköznap). Adjon másikat, vagy módosítsa az Integrációknál.", agent="meeting")
        r = meetings.add(company, email=em.group(0) if em else "", status="requested")
        if not r["ok"]:
            return _reply(r["msg"], agent="meeting")
        sub = cal.request_booking(company, when, email=em.group(0) if em else "", meeting_id=r["meeting"]["id"])
        if not sub["ok"]:
            return _reply(sub["msg"], agent="meeting")
        return _reply(f"Meeting: {company}, {when.strftime('%m.%d. %H:%M')}. " + ("Engedélyt kérek a naptárba foglaláshoz, az Engedélyeknél vár." if sub["mode"] == "ask" else sub["msg"]),
                      agent="meeting", ui={"view": "approvals" if sub["mode"] == "ask" else "meetings"})
    # jegyzet
    mj = re.match(r"^(?:ird\s+fel|jegyezd\s+fel|jegyzet|irj\s+jegyzetet)\s*[:\-]?\s*(.+)$", n)
    if mj:
        txt = body.split(":", 1)[1].strip() if ":" in body else re.sub(r"^(?:írd\s+fel|jegyezd\s+fel|jegyzet|írj\s+jegyzetet)\s*", "", body, flags=re.I).strip()
        r = notes.add(txt, "own", author="owner")
        return _reply("Felírtam a jegyzetfalra." if r["ok"] else r["msg"], agent="zero", ui={"view": "notes"})
    if re.search(r"(?:adj|kerek|legyen)\s+(?:nekem\s+)?(?:uj\s+)?otlet|hogyan\s+skalazzunk|mit\s+javasolsz|hogyan\s+lehetne\s+tobb\s+ugyfel", n):
        if registry.can("ideator", "crm.write") == "off":
            return _reply("Az Ötletelő szünetel vagy tiltva van.", agent="ideator")
        tid = tasks.submit("zero", "Ötletek az ügyfélszerzéshez", lambda t: _ideas_task())
        return _reply("Zero átnézi a számokat, és ötleteket ír a jegyzetfalra. Pár perc.", agent="ideator", task=tid, ui={"view": "notes"})
    if re.search(r"engedelykeres|mi\s+var\s+engedelyre|mit\s+kell\s+jovahagyni|jovahagyasra\s+var", n):
        return _reply(f"{approvals.pending_count()} engedélykérés vár döntésre.", agent="zero", ui={"view": "approvals"})
    if re.search(r"jegyzet|cetli|javaslatok", n) and re.search(r"mutasd|nezzuk|nyisd", n):
        return _reply("Megmutatom a jegyzetfalat.", agent="zero", ui={"view": "notes"})
    if re.search(r"(?:ugyfel)?valasz(?:ok)?|beerkezo", n) and re.search(r"mutasd|nezzuk|nyisd|hol\s+vannak", n):
        return _reply("Megmutatom az ügyfelek válaszait.", agent="replier", ui={"view": "replies"})
    # levél egy célpontnak
    if re.search(r"\b(?:irj|ird|irjal|kuldj|kuldd|kuldjel)\b", n) and re.search(r"level|email|e-mail|megkeres|ajanlat", n):
        em = EMAIL_RE.search(raw)
        web = None if em else URL_RE.search(raw)
        if not em and not web:
            if not allow_llm:
                return {"ok": True, "unknown": True, "reply": ""}
            return _human(raw, "Kinek írjam? Adja meg a weboldalt vagy az email címet.")
        return _target_mail(raw, em.group(0).lower() if em else "", web.group(0) if web else "")
    # lead-keresés
    if re.search(r"\b(?:keress|keresd|keresj|talalj|gyujts|kutass|szerezz|hozz)\b", n):
        cat = leads_osm.find_category(body)
        cities = find_cities(body)
        if not cat:
            return _human(raw, "Milyen vállalkozást keressek? Például: fodrász, étterem, kávézó, szépségszalon, autószerviz, virágbolt, edzőterem.", agent="scout")
        if not cities:
            return _reply("Melyik városban keressek? Például: Budapest, Győr, Debrecen, Komárno, Dunaszerdahely, Pozsony.", agent="scout")
        nn = parse_count(body)
        label = cat[0]
        by = {"HU": [c for c in cities if c[2] == "HU"], "SK": [c for c in cities if c[2] != "HU"]}
        parts, asks, offs = [], [], []
        for country, cs in by.items():
            if not cs:
                continue
            ag = "scout" if country == "HU" else "scout_sk"
            who = registry.get(ag)["name"]
            names = ", ".join(c[0] for c in cs)
            if registry.can(ag, "leads.search") == "off":
                offs.append(f"{who}: a lead-keresése most tiltva van.")
                continue
            title = f"Lead-keresés ({'HU' if country == 'HU' else 'SK'}): {label}, {names}"
            sub = approvals.submit("lead.search", ag, title, f"{label}, {names}, legfeljebb {nn} lead. A találatokat minősítem, emailt keresek a weboldalukon.",
                                   {"cities": [list(c) for c in cs], "text": body, "n": nn, "title": title, "agent": ag}, "scout.run")
            if not sub["ok"]:
                offs.append(sub["msg"])
            elif sub["mode"] == "ask":
                asks.append(f"{who}: {label}, {names}")
            else:
                parts.append(f"{who}: {label}, {names}")
        msg = []
        if parts:
            msg.append("Keresem: " + "; ".join(parts) + f", legfeljebb {nn} leadet városonként. A jó esélyűeket minősítem, emailt keresek a weboldalukon, és a megfelelő piac levélírója írja a levelet.")
        if asks:
            msg.append("Engedélyt kérek a kereséshez: " + "; ".join(asks) + ". Az Engedélyeknél vár.")
        msg += offs
        return _reply(" ".join(msg), agent="scout", ui={"view": "approvals"} if asks and not parts else {"view": "leads"})
    # szűrés / megjelenítés
    if re.search(r"mutasd|szurj|listazd|mutass|nezzuk", n):
        f = {}
        if re.search(r"magyar|\bhu\b", n):
            f["country"] = "HU"
        if re.search(r"szlovak|\bsk\b", n):
            f["country"] = "SK"
        mt = re.search(r"\b([abc])\s*(?:tier|szint|lead|kategor)", n) or re.search(r"\b([abc])\s+lead", n)
        if mt:
            f["tier"] = mt.group(1).upper()
        if "meeting" in n:
            return _reply("Megmutatom a meetingeket.", agent="zero", ui={"view": "meetings"})
        if re.search(r"kimeno|level.*jovahagy|jovahagy", n):
            return _reply("Megmutatom a jóváhagyásra váró leveleket.", agent="zero", ui={"view": "outbox"})
        cat = leads_osm.find_category(body)
        if cat:
            f["category"] = cat[0]
        return _reply("Megmutatom a leadeket" + (" a kért szűréssel." if f else "."), agent="zero", ui={"view": "leads", "filters": f})
    if source != "telegram" and re.search(r"^(?:szia|hello|szervusz|jo\s+(?:reggelt|napot)|hali|na\s+mizu)\b", n):
        return _human(raw, "Jó napot! Itt vagyok, mit csináljunk?") if allow_llm else {"ok": True, "unknown": True, "reply": ""}
    if source != "telegram" and re.search(r"mit\s+tudsz|segitseg|help|hogyan\s+hasznal", n):
        return _human(raw, HELP) if allow_llm else _reply(HELP, agent="zero")
    # nem értem: Zero (Claude) válaszol, ha van keret, különben visszakérdez
    if not allow_llm:
        return {"ok": True, "unknown": True, "reply": ""}
    from . import host
    d = host.direct_command(raw)                                  # ugyanaz az agy, mint Telegramon: értelmez, és a műveleteket végre is hajtja
    if d is not None:
        return _reply(d["reply"], agent="zero") if d.get("ok") else _reply(d.get("msg") or "Most nem tudok válaszolni.", agent="zero")
    from . import stats
    ctx = stats.speech_summary()
    r = llm.ask("Te Zero vagy, a tulajdonos üzleti asszisztens rendszerének főfőnöke. Válaszolj RÖVIDEN (legfeljebb 3 mondat), magyarul, magázva, emberként, "
                "üres frázis nélkül. Ha a kérés végrehajtható parancs lenne, ne kérj újrafogalmazást, hanem mondd meg röviden, mit tudsz tenni. "
                "Ne találj ki adatot. A rendszer jelenlegi állása: " + ctx + "\nOwner üzenete: " + raw[:600], timeout=90)
    return _reply(r["text"][:900] if r["ok"] else "Nem értettem pontosan. " + r["msg"] + " Mondja újra másképp, vagy kérdezze: „Mit tudsz?”", agent="zero")


def _human(raw, fallback, agent="zero"):
    """Szabály nem döntötte el a kérést: Zero (Claude) emberként értelmezi, és végrehajtja. Csak ha az nem érhető el, jön az egyszerű visszakérdezés."""
    from . import host
    d = host.direct_command(raw)
    if d is not None and d.get("ok"):
        return _reply(d["reply"], agent="zero")
    return _reply(fallback, agent=agent)


def _strip_case(tok):
    """Magyar -ra/-re ragos névvégek levágása ('Amirra' -> 'Amir', 'Mátyásra' -> 'Mátyás', 'Kutatóra' -> 'Kutató'); túl rövid tőnél nem nyúl hozzá."""
    t = tok.strip()
    m = re.match(r"^(.{2,}?)(ra|re)$", t, re.I)
    if not m or len(m.group(1)) < 3:
        return t
    stem = m.group(1)
    if len(stem) >= 2 and stem[-1].lower() == stem[-2].lower() and stem[-1].lower() in "rlnmszj" and not stem[-1].isupper():
        stem = stem[:-1]                                      # Amirra -> Amirr -> Amir
    return stem


def meetings_fmt(ts):
    import time
    return time.strftime("%m.%d. %H:%M", time.localtime(ts))


FREEMAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "azet.sk", "centrum.sk", "zoznam.sk",
            "post.sk", "seznam.cz", "email.cz", "atlas.sk", "freemail.hu", "citromail.hu", "protonmail.com", "proton.me", "me.com", "msn.com", "facebook.com",
            "instagram.com", "google.com", "youtube.com"}


def _target_mail(raw, email, web):
    """Egy konkrét célpont megkeresése a tulajdonos parancsára. SK/ismeretlen: a motor (AGY); .hu: Zero magyar levelezője."""
    wd = re.sub(r"^https?://", "", web.lower()).split("/")[0].removeprefix("www.")
    if web and wd in FREEMAIL:
        return _reply(f"A(z) {wd} nem egy cég weboldala, ezért oda nem tudok levelet írni. Adja meg a vállalkozás saját weboldalát vagy emailjét.", agent="zero")
    blob = (email or web).lower()
    is_hu = bool(re.search(r"\.hu\b", blob)) or ("magyar" in norm(raw) and not re.search(r"\.sk\b", blob))
    who = email or web
    if not is_hu:
        sub = approvals.submit("email.new_recipient", "sender", f"Új címzett: {who}", f"A tulajdonos kérte: az AGY megnézi a weboldalt, megírja és ellenőrzi a szlovák levelet. Címzett: {who}.",
                               {"web": web, "email": email, "company": "", "note": "Zero parancsa: A tulajdonos kifejezetten kérte ennek a célpontnak a megkeresését."}, "engine.handoff")
        if not sub["ok"]:
            return _reply(sub["msg"], agent="agy")
        return _reply("Engedélyt kérek az új címzetthez, az Engedélyeknél vár." if sub["mode"] == "ask" else sub["msg"], agent="agy", ui={"view": "approvals" if sub["mode"] == "ask" else "overview"})
    lead = {"name": who.split("@")[-1].split("/")[0].removeprefix("www."), "website": web, "email": email, "country": "HU", "category": "Egyéb", "source": "kézi", "city": ""}
    sub = approvals.submit("email.new_recipient", "sender", f"Új címzett: {who}", f"A tulajdonos kérte: a magyar Levélíró átnézi a weboldalt, és levelet ír ide: {who}. A levél szövegét külön jóváhagyja.",
                           {"lead": lead}, "hu.new_recipient")
    if not sub["ok"]:
        return _reply(sub["msg"], agent="writer_hu")
    return _reply("Engedélyt kérek az új címzetthez, az Engedélyeknél vár." if sub["mode"] == "ask" else sub["msg"], agent="writer_hu", ui={"view": "approvals" if sub["mode"] == "ask" else "outbox"})


def _exec_hu_recipient(p):
    lead = p["lead"]
    res = pipeline.add_many([lead], min_score=0)
    if not res["ids"]:
        return {"ok": False, "msg": "Ez a cég már szerepel a rendszerben, vagy kizártam (tiltólista, lánc)."}
    lid = res["ids"][0]

    def job(t):
        if not lead.get("email"):
            t.say("Emailt keresek a weboldalon.")
            pipeline.enrich_emails([lid])
        return workflows.outreach(lid, t)[1]
    tasks.submit("writer_hu", f"Magyar levél: {lead['name']}", job)
    return {"ok": True, "msg": "A magyar Levélíró dolgozik, a levél a Kimenő fülön jelenik meg."}


def _ideas_task():
    r = runner.ideas()
    return f"{r.get('added', 0)} új ötlet került a jegyzetfalra." if r["ok"] else r["msg"]


approvals.register("hu.new_recipient", _exec_hu_recipient)
