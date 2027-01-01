"""Az Ötletelő folyamata: javaslat -> Zero átnézi és kiegészíti -> Nyitott (a tulajdonos döntésére vár, Telegramon is) -> elfogadás -> Zero részletes MD tervet ír -> az Ötletelő végrehajtja.
Hiba esetén az Ötletelő megáll, a hibát átadja Zerónak, aki javítási tervet ír (ugyanolyan szigorú formában), és az Ötletelő a javítási terv szerint folytatja.
A tulajdonos Telegramon értesül: új ötlet (gombokkal: Elfogadom, Módosítom, Elvetem), hiba, megoldva, kész.

Szakaszok (stage): review, ready, planning, executing, fixing, failed, dev_ready, done. Minden Claude-hívás a keret függvénye: ha nincs keret, a lépés vár, és magától megy tovább.
Fejlesztési ötletnél (a szoftver módosítása) az Ötletelő nem írja át a kódot: a részletes terv elkészül, és megvalósításra vár (Claude Code-dal)."""
import re
import time

from . import config, events, llm, notes, notifier, registry, runner
from .store import Store

STAGES = {"review": "Zero átnézi és kiegészíti", "ready": "Nyitott: A tulajdonos döntésére vár", "planning": "Zero írja a tervet", "executing": "Az Ötletelő végrehajtja",
          "fixing": "Hiba történt: Zero javítási tervet ír", "failed": "Nem sikerült megoldani: A tulajdonos döntésére vár",
          "dev_ready": "Fejlesztési terv kész, megvalósításra vár", "done": "Végrehajtva"}
PLAN_DIR = config.ROOT / "docs" / "tervek"
SIMPLE_KINDS = ("todo", "own")                                       # a teendő egyszerű, a parancsa már megvan: terv nélkül, közvetlenül megy
MAX_FIX = 2                                                          # ennyi javítási kört próbál, utána a tulajdonos dönt
REQUIRED = ("hibalehetős", "megelőz", "ellenőrz")                    # a tervnek ezeket tartalmaznia kell (kisbetűs részletre keresünk)
_TG = Store("ideas_tg.json", {"edit": ""})


def _say(text, agent="ideator", level="info"):
    events.emit("info" if level == "info" else level, text, agent=agent)


def _tg(text):
    try:
        notifier.say(text)
    except Exception:
        pass


# ---------------- Telegram: új ötlet, döntés, módosítás ----------------

def _kind_label(n):
    return "fejlesztés" if n.get("type") == "development" else "üzleti ötlet"


def _send_card(n):
    who = (registry.get(n.get("agent") or "") or {}).get("name") or n.get("author", "")
    text = f"Új ötlet ({_kind_label(n)}, javasolta: {who}):\n\n{n['text']}\n\nElfogadja, módosítja vagy elveti?"
    rows = [[("Elfogadom", f"zid:{n['id']}:ok"), ("Módosítom", f"zid:{n['id']}:ed"), ("Elvetem", f"zid:{n['id']}:no")]]
    return notifier.send_buttons(text, rows)


def notify_new(limit=3):
    """A Nyitottba került új ötletekről Telegram-kártya, gombokkal. Egy ötletről egyszer."""
    sent = 0
    for n in [x for x in notes._S.load()["items"].values() if x.get("stage") == "ready" and x["status"] == "open" and x["author"] != "owner" and not x.get("tg_notified")][:limit]:
        if _send_card(n):
            notes.set_stage(n["id"], "ready", tg_notified=True)
            sent += 1
    return sent


def tg_decision(data):
    """Telegram-gomb: zid:<id>:ok|no|ed. Vissza: a válasz szövege a tulajdonosnak."""
    _, nid, act = (str(data).split(":") + ["", ""])[:3]
    n = next((x for x in notes._S.load()["items"].values() if x["id"] == nid), None)
    if not n:
        return "Ez az ötlet már nincs a jegyzetek között."
    if n["status"] != "open":
        return "Erről az ötletről már döntött: " + notes.STATUS.get(n["status"], n["status"]).lower() + "."
    if act == "ok":
        from . import tasks
        notes.accept(nid)
        tasks.submit("ideator", "Elfogadott javaslat: " + n["text"][:50], lambda t: "; ".join(r[1] for r in notes.run_pending(1)) or "Elfogadva.")
        return "Elfogadva. Zero megírja a tervet, az Ötletelő végrehajtja. Értesítem, ha kész vagy hiba van."
    if act == "no":
        notes.update(nid, status="dismissed")
        return "Elvetve."
    if act == "ed":
        _TG.update(lambda d: d.__setitem__("edit", nid))
        return "Írja meg az ötlet új szövegét egy üzenetben, és átírom. (Ha mégsem, írja: mégse.)"
    return ""


def tg_edit_pending():
    return bool(_TG.load().get("edit"))


def tg_apply_edit(text):
    """A tulajdonos következő Telegram-üzenete az ötlet új szövege. Vissza: válasz a tulajdonosnak."""
    nid = _TG.load().get("edit")
    _TG.update(lambda d: d.__setitem__("edit", ""))
    n = next((x for x in notes._S.load()["items"].values() if x["id"] == nid), None)
    if not n or n["status"] != "open":
        return "Ez az ötlet már nem módosítható."
    if re.sub(r"\W+", "", text.lower()) in ("megse", "mégse"):
        return "Rendben, az ötlet marad, ahogy volt."
    notes.update(nid, text=text)
    notes.set_stage(nid, "ready", original=n.get("original") or n["text"], tg_notified=False)
    n2 = next(x for x in notes._S.load()["items"].values() if x["id"] == nid)
    _send_card(n2)
    notes.set_stage(nid, "ready", tg_notified=True)
    return "Átírtam. Itt az új változat, döntsön róla."


def _graph_ctx(g):
    return (chr(10) + chr(10) + "A RENDSZER KÓDTÉRKÉPE (a javaslathoz illő részek; ebből lásd, mely modulokat érinti):" + chr(10) + g) if g else ""


def _graph_for(text, dev=False, kind="", budget=700):
    """Kódtérkép-kivonat az ötlethez, ha a szoftverről szól (fejlesztés, hiba, rendszer-ötlet). Üzleti ötletnél (lead, levél, ajánlat) nincs rá szükség, nem fogyaszt tokent."""
    try:
        from . import graphtool
        if dev or kind == "bug" or graphtool.about_system(text):
            g = graphtool.query(text, budget)
            return g[:3500] if g else ""
    except Exception:
        pass
    return ""


# ---------------- Zero átnézi az új javaslatot ----------------

def review_pending(limit=2):
    """Az újonnan érkezett javaslatok átnézése: Zero kiegészíti, ha hiányos, és Nyitottba teszi. Parancsos (teljes) javaslatnál nincs Claude-hívás."""
    done = 0
    for n in [x for x in notes._S.load()["items"].values() if x.get("stage") == "review" and x["status"] == "open"][:limit]:
        if (n.get("action") or n["kind"] in SIMPLE_KINDS or n.get("author") == "zero") and not n.get("reply_pending"):      # kész parancs, egyszerű teendő vagy Zero saját ötlete: nincs mit kiegészíteni
            notes.set_stage(n["id"], "ready")
            continue
        if not llm.budget_ok():
            break
        _say(f"Az Ötletelő átadta Zerónak átnézésre: {n['text'][:70]}")
        thread = "\n".join(f"{'A tulajdonos' if x.get('by') == 'owner' else 'Zero'}: {x['text']}" for x in (n.get("replies") or [])[-6:])
        r = runner.run("zero", "Nézd át ezt a javaslatot. Ha hiányos (nem derül ki, mit, miért, mire jó, vagy mi a következmény), egészítsd ki a rendelkezésre álló anyagból, "
                       "adat kitalálása nélkül. Döntsd el, hogy ÜZLETI ötlet (lead-keresés, levél, ajánlat, folyamat) vagy FEJLESZTÉS (a szoftver módosítása). "
                       "Írd le egyszerűen, emberi nyelven, rövid mondatokban, szakszavak és rövidítések nélkül, mintha egy ismerősnek magyaráznád; az elején legyen benne, mit nyer vele a tulajdonos. "
                       "Ha a tulajdonos a hozzászólásában kérdezett, válaszolj rá az answer mezőben; ha módosítást kért, építsd be a szövegbe. "
                       "Szabályt NE javasolj és NE hozz létre: szabályt csak a tulajdonos ad. "
                       'Formátum: {"text": "a kiegészített javaslat, legfeljebb 550 karakter, magyarul", "type": "business|development", "missing": "mi hiányzik még, vagy üres", "answer": "válasz a tulajdonos kérdésére, vagy üres"}',
                       f"Javaslat ({n['kind']}, {n['author']}): {n['text']}" + (f"\nBeszélgetés a javaslatról:\n{thread}" if thread else "") + _graph_ctx(_graph_for(n["text"], False, n["kind"], 500)))
        if not r["ok"]:
            break
        d = r["data"]
        txt = str(d.get("text") or n["text"]).strip()[:600]
        typ = "development" if str(d.get("type")) == "development" else "business"
        notes.set_stage(n["id"], "ready", text=txt, original=n["text"], type=typ, missing=str(d.get("missing") or "")[:200], reply_pending=False)
        if str(d.get("answer") or "").strip():
            notes.reply(n["id"], str(d["answer"]), by="zero")
        _say(f"Zero átnézte és kiegészítette ({'fejlesztés' if typ == 'development' else 'üzleti ötlet'}). Az Ötletelő Nyitottba tette, a tulajdonos döntésére vár: {txt[:70]}", agent="zero")
        done += 1
    return done


# ---------------- Terv ----------------

def _plan_rules(dev):
    base = ("Írj RÉSZLETES, pontos, hibamentes, végrehajtható tervet, magyarul, Markdown formában. A terv alapján egy másik végrehajtó dolgozik, "
            "ezért minden lépés egyértelmű legyen, semmi ne maradjon kitalálásra. Gondolkodj ELŐRE, mint egy tapasztalt hibakereső: mi mehet rossz, mit okozhat, hogyan előzzük meg. "
            "Kötelező fejezetek: 1. Cél és háttér. 2. Lépések sorban (számozva, mindegyiknél az elvárt eredmény). 3. Mire figyeljen a végrehajtó. "
            "4. Hibalehetőségek és megelőzésük: táblázat vagy lista, minden sorban: mi romolhat el, mit okozhat (következmény), hogyan előzzük meg, hogyan vesszük észre. "
            "Gondolj a szélső esetekre, az üres és hibás adatra, a duplikációra, a keretre és a költségre (token), a magázásra és a levélminőségre, a visszaállításra. "
            "5. Logika és döntési szabályok. 6. Ellenőrzés (honnan látszik, hogy minden jó, mit kell lemérni). 7. Kész, ha. 8. Visszaállítás, ha mégis hiba van. ")
    if dev:
        base += ("Ez FEJLESZTÉS: sorold fel az érintett modulokat és fájlokat, a lehetséges BUGOKAT és mellékhatásokat (mit ronthat el a meglévő működésben), az adatmigrációt, "
                 "a teszteket (konkrét esetekkel, szélső esetekkel), és hogy mit NEM szabad elrontani (levélminőség, napi 20-as keret, magázás, tokenköltség, indítás csak a START_ZERO.bat-tal). ")
    else:
        base += ("Ez ÜZLETI ötlet: a végrehajtás Zero-parancsokkal történik (lead-keresés, levél, meeting, jegyzet). A `commands` listába írd sorrendben a kiadandó Zero-parancsokat "
                 "(legfeljebb 5, magyarul, mindegyik önállóan érthető), a lépésekkel egyezően. ")
    return base + 'Formátum: {"type": "business|development", "plan_md": "a teljes terv Markdown szövege", "commands": ["Zero-parancs", "..."]}'


def _plan_task(n, graph):
    ctx = (f"Elfogadott javaslat: {n['text']}" + chr(10) + (f"Eredeti szöveg: {n.get('original')}" + chr(10) if n.get("original") else "")
           + (chr(10) + "A RENDSZER KÓDTÉRKÉPE:" + chr(10) + graph if graph else ""))
    return _plan_rules(n.get("type") == "development"), ctx


def _missing(md):
    low = str(md or "").lower()
    return [k for k in REQUIRED if k not in low]


def _ask_plan(task, ctx):
    """Terv kérése Zerótól; a hiányos tervet egyszer újraíratja. Vissza: (adat, hiba)."""
    r = runner.run("zero", task, ctx, timeout=300)
    if not r["ok"]:
        return None, r.get("msg", "")
    d = r["data"]
    miss = _missing(d.get("plan_md"))
    if miss:
        r2 = runner.run("zero", task + " FIGYELEM: az előző terv hiányos volt, ebből hiányzott: " + ", ".join(miss) + ". Írd meg a TELJES tervet, minden kötelező fejezettel.", ctx, timeout=300)
        if r2["ok"] and not _missing(r2["data"].get("plan_md")):
            return r2["data"], ""
        return None, "A terv hiányos lett."
    return d, ""


def _write_plan(n, md, suffix=""):
    PLAN_DIR.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", re.sub(r"[^\x00-\x7f]", "", n["text"].lower()))[:40].strip("-") or "terv"
    f = PLAN_DIR / f"{time.strftime('%Y-%m-%d')}-{n['id']}-{slug}{suffix}.md"
    head = f"# {'Javítási terv' if suffix else 'Terv'}: {n['text'][:90]}\n\nJavaslattevő: {n['author']} | Elfogadva: {time.strftime('%Y-%m-%d %H:%M')} | Azonosító: {n['id']}\n\n"
    f.write_text(head + md.strip() + "\n", encoding="utf-8")
    return f"docs/tervek/{f.name}"


# ---------------- Végrehajtás, hiba, javítás ----------------

def _exec_commands(commands):
    """A parancsok sorban. Vissza: (ok, válasz, hibás_index, hiba). Az első hibánál megáll."""
    from . import boss
    replies = []
    for i, cmd in enumerate(commands):
        try:
            r = boss.handle(cmd, "app")
        except Exception as e:
            return False, " | ".join(replies), i, f"{type(e).__name__}: {str(e)[:200]}"
        txt = str(r.get("reply") or r.get("msg") or "")
        if r.get("ok") is False:
            return False, " | ".join(replies), i, txt[:300] or "ismeretlen hiba"
        replies.append(txt)
    return True, " | ".join(x for x in replies if x)[:600], -1, ""


def _plan_text(n, limit=3000):
    try:
        return (config.ROOT / n["plan_file"]).read_text(encoding="utf-8")[:limit]
    except (OSError, KeyError, TypeError):
        return ""


def _handle_failure(n, commands, idx, err):
    """Az Ötletelő megáll, a hibát Zerónak adja: javítási tervet ír, az Ötletelő azt hajtja végre. Telegram értesítés minden fontos ponton."""
    nid = n["id"]
    attempts = int(n.get("fix_attempts") or 0) + 1
    cmd = commands[idx] if 0 <= idx < len(commands) else ""
    _tg(f"Hiba az ötlet végrehajtásakor: {n['text'][:80]}\nLépés: {cmd[:100]}\nHiba: {err[:200]}\n" + ("Zero javítási tervet ír." if attempts <= MAX_FIX else "Többször sem sikerült."))
    _say(f"Az Ötletelő megállt, hiba: {err[:120]}. Átadta Zerónak.", level="warn")
    if attempts > MAX_FIX:
        notes.set_stage(nid, "failed", exec="failed", fix_attempts=attempts, result="Nem sikerült megoldani: " + err[:200])
        _tg(f"Nem sikerült megoldani az ötletet ({MAX_FIX} javítási kör után): {n['text'][:80]}. A döntése kell: a jegyzeten az Újra próbálom gombbal indíthatja, vagy elvetheti.")
        return
    notes.set_stage(nid, "fixing", fix_attempts=attempts, last_error=err[:300], last_cmd=cmd, last_ok=commands[:max(idx, 0)])
    _fix_plan(dict(n, fix_attempts=attempts, last_error=err[:300], last_cmd=cmd, last_ok=commands[:max(idx, 0)]))


def _fix_plan(n):
    """Zero javítási tervet ír a hibára; az Ötletelő a terv új parancsaival folytatja. Ha a terv nem készül el, a következő körben újra próbálja (a régi parancsot nem futtatja újra)."""
    nid, attempts, cmd = n["id"], int(n.get("fix_attempts") or 1), n.get("last_cmd", "")
    task = (_plan_rules(False) + " Ez JAVÍTÁSI TERV: az eredeti terv végrehajtása hibára futott. Elemezd a hiba okát, írd le a javítást, és a `commands` listába CSAK a még hátralévő, javított lépések kerüljenek "
            "(a már sikeres lépéseket ne ismételd). A hibalehetőségeknél külön gondolj arra, hogy ez a hiba ne ismétlődjön.")
    ctx = (f"Eredeti ötlet: {n['text']}" + chr(10) + "Az eredeti terv (kivonat):" + chr(10) + _plan_text(n) + chr(10) + chr(10)
           + "Sikeresen lefutott lépések: " + (" | ".join(n.get("last_ok") or []) or "nincs") + chr(10) + "A hibás lépés: " + cmd + chr(10) + "A hiba: " + str(n.get("last_error", ""))[:300] + chr(10)
           + f"Javítási kör: {attempts}/{MAX_FIX}"
           + _graph_ctx(_graph_for(n["text"] + " " + str(n.get("last_error", "")), n.get("type") == "development", n["kind"], 700)))
    d, why = _ask_plan(task, ctx)
    if d is None:
        notes.set_stage(nid, "fixing", result="A javítási terv nem készült el: " + why)
        return False
    fix_file = _write_plan(n, str(d.get("plan_md")), suffix=f"-javitas-{attempts}")
    cmds = [str(c) for c in (d.get("commands") or []) if str(c).strip()][:5] or [cmd]
    notes.set_stage(nid, "executing", commands=cmds, fix_plan_file=fix_file)
    _say(f"Zero elkészítette a javítási tervet ({fix_file}), visszaadta az Ötletelőnek.", agent="zero", level="success")
    return True


def run_accepted(limit=1):
    """Az elfogadott javaslatok: Zero tervet ír, az Ötletelő végrehajtja; hibánál Zero javítási tervet ír. Vissza: [(id, válasz)]."""
    out = []
    for n in [x for x in notes._S.load()["items"].values() if x["status"] == "accepted" and x.get("exec") == "pending"][:limit]:
        if not llm.budget_ok():
            break
        nid = n["id"]
        if n.get("stage") == "fixing":                              # a javítási terv még nem készült el: azt írja meg Zero, a hibás lépést nem futtatja újra
            _fix_plan(n)
            break
        if n["kind"] in SIMPLE_KINDS and not n.get("commands"):
            n["commands"] = [n.get("action") or n["text"]]
        if n["kind"] not in SIMPLE_KINDS and not n.get("plan_file"):
            notes.set_stage(nid, "planning")
            _say(f"Zero írja a részletes tervet: {n['text'][:70]}", agent="zero")
            graph = _graph_for(n["text"], n.get("type") == "development", n["kind"], 900)
            task, ctx = _plan_task(n, graph)
            d, why = _ask_plan(task, ctx)
            if d is None:
                break
            plan_file = _write_plan(n, str(d.get("plan_md") or ""))
            typ = "development" if str(d.get("type")) == "development" or n.get("type") == "development" else "business"
            cmds = [str(c) for c in (d.get("commands") or []) if str(c).strip()][:5] or ([n["action"]] if n.get("action") else [n["text"]])
            notes.set_stage(nid, "executing", plan_file=plan_file, type=typ, commands=cmds)
            _say(f"Zero elkészítette a tervet ({plan_file}), visszaadta az Ötletelőnek.", agent="zero", level="success")
            n = dict(n, plan_file=plan_file, type=typ, commands=cmds)
        if n.get("type") == "development":
            notes.finish(nid, "dev_ready", "A részletes fejlesztési terv elkészült: " + str(n.get("plan_file")) + ". A szoftver módosítását ez alapján kell megvalósítani (Claude Code).", done=False)
            _say(f"Fejlesztési terv kész, megvalósításra vár: {n['text'][:60]}", level="success")
            _tg(f"Fejlesztési terv kész: {n['text'][:90]}\nA terv: {n.get('plan_file')}\nA kódot Claude Code valósítja meg, ha jelzi.")
            out.append((nid, "Fejlesztési terv kész: " + str(n.get("plan_file"))))
            continue
        commands = n.get("commands") or [n.get("action") or n["text"]]
        notes.set_stage(nid, "executing")
        registry.set_status("ideator", "working", "Végrehajt: " + n["text"][:60])
        try:
            ok, reply, idx, err = _exec_commands(commands)
        finally:
            registry.set_status("ideator", "idle", "", last="Ötletet hajtott végre")
        if ok:
            notes.finish(nid, "done", reply, done=True)
            _say(f"Az Ötletelő végrehajtotta: {n['text'][:70]}", level="success")
            _tg(("Az ötlet megoldva és kész (a hibát kijavítottuk): " if n.get("fix_attempts") else "Az ötlet kész: ") + n["text"][:90] + ("\n" + reply[:300] if reply else ""))
            out.append((nid, reply))
        else:
            _handle_failure(n, commands, idx, err)
            break
    return out
