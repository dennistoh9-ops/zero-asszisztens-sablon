"""A tulajdonos parancsai a Claude Code chatből (ugyanaz a hatás, mint Telegramon). A Claude Code chat a tulajdonos után a főnök.

Futtatás:  PYTHONUTF8=1 .venv/Scripts/python.exe -X utf8 agent_ter/parancs.py <parancs> [érték]
  kuldes [N]          az AGY által jóváhagyott levelek kiküldése (napi korláton belül); N: utána lead-keresés N leaddel
  kereses N           lead-keresés indítása (N lead)
  emailkereses N      email-keresés indítása
  weboldal URL [URL..] weboldal átnézése emailcímért (kontakt, GDPR, feltételek, sitemap, mailto); nincs kredit
  cel WEB|EMAIL ["megjegyzés"] [--ceg "Név"] [--nev "Név"]   ÖNÁLLÓ célpont: megkeresi az emailt a weboldalon, megírja, az Agy ellenőrzi, kiküldi (a parancs az engedély, a napi korlátba számít)
  cel_ir WEB|EMAIL    ugyanez, de nem küldi ki: a Jóváhagyás fülön vár
  cel_lista           a célpontok állapota
  cel_torol ID        célpont visszavonása (ha a levél még nem ment el)
  leallit             a futó keresés leállítása
  tilt RID            feladó tiltása (tiltólista)
  kuka RID            levél a Kukába
  torol RID           levél végleges törlése az appból (Outlookból soha)
  valasz RID "szöveg" válasz küldése egy beérkezett levélre (a beérkezéstől számított 30-60 perc után megy ki, ha ez még nem telt le)
  valasz_most RID "szöveg"          azonnali küldés (a tulajdonos kéri: "mehet most")
  valasz_perc RID PERC "szöveg"     küldés PERC perc múlva ("mehet 5 perc múlva")
  valasz_visszavon RID              időzített válasz visszavonása
  automata be|ki      automata kiküldés be/ki (hideglevelek)
  agy "feladat"       szabad parancs az AGY-nak (AGY 2-n át, az AGY végrehajtja és jelent)
  tanul "téma" "szabály"   közös tudás: az AGY és az AGY 2 is megtanulja
  agy2 "üzenet"       üzenet az AGY 2-nek (csatorna)
  kerdes QID "válasz" válasz az AGY nyitott kérdésére (KÉRDÉSEK kosár)
"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8765"


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "X-Agent-Ter": "1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def main(a):
    if not a:
        print(__doc__); return
    c, v = a[0], a[1:]
    n = lambda i, d=10: int(v[i]) if len(v) > i and str(v[i]).isdigit() else d
    if c == "kuldes":
        r = post("/api/agy/send_approved", {"then_search": n(0, 0) or None})
    elif c == "kereses":
        r = post("/api/find", {"n": n(0), "mode": "leads"})
    elif c == "emailkereses":
        r = post("/api/find", {"n": n(0), "mode": "emails"})
    elif c == "weboldal":
        # a tulajdonos megad egy weboldalt: átnézi (nyitóoldal, kontakt, GDPR, feltételek, sitemap, mailto) és kilistázza a talált címeket. Nem kell a szerver, nincs kredit.
        import os
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import web_email
        for u in v:
            r = web_email.scan(u, allow_foreign=True)
            print(f"{r['domain']}: {'elérhető' if r['reached'] else 'NEM érhető el'}, {len(r['pages'])} oldal átnézve")
            for e in r["emails"]:
                print(f"  {e['email']}  ({'saját tartomány' if e['own'] else 'IDEGEN tartomány'}{', mailto' if e['mailto'] else ''}) <- {e['pages'][0]}")
            if r["reached"] and not r["emails"]:
                print("  nincs kiírt email az oldalon")
        return
    elif c in ("cel", "cel_ir"):
        # Önálló célpont: weboldal vagy email megadása. A rendszer megkeresi a címet, megírja a levelet, az Agy ellenőrzi, és kiküldi
        # (a parancs maga az engedély; a napi korlátba beleszámít). "cel_ir": csak megírja, a Jóváhagyás fülön vár.
        web = email = name = company = ""
        note = []
        i = 0
        while i < len(v):
            x = v[i]
            if x == "--ceg" and i + 1 < len(v):
                company = v[i + 1]; i += 2; continue
            if x == "--nev" and i + 1 < len(v):
                name = v[i + 1]; i += 2; continue
            if "@" in x and not email and " " not in x:
                email = x.strip("<>,;")
            elif "." in x and " " not in x and not web and "@" not in x:
                web = x
            else:
                note.append(x)
            i += 1
        r = post("/api/cel/add", {"web": web, "email": email, "name": name, "company": company, "note": " ".join(note),
                                  "send": c == "cel", "confirm": True})
    elif c == "cel_lista":
        r = post("/api/cel/list", {})
    elif c == "cel_torol":
        r = post("/api/cel/remove", {"id": v[0]})
    elif c == "leallit":
        r = post("/api/stop", {})
    elif c == "tilt":
        r = post("/api/dnc/add", {"id": v[0]})
    elif c == "kuka":
        r = post("/api/reply/delete", {"id": v[0], "deleted": True})
    elif c == "torol":
        r = post("/api/reply/purge", {"id": v[0]})
    elif c == "valasz":
        r = post("/api/reply/send", {"id": v[0], "body": v[1], "confirm": True})    # alapból a 30-60 perces késleltetéssel
    elif c == "valasz_most":
        r = post("/api/reply/send", {"id": v[0], "body": v[1], "confirm": True, "now": True})
    elif c == "valasz_perc":
        r = post("/api/reply/send", {"id": v[0], "body": v[2], "confirm": True, "after_min": float(v[1])})
    elif c == "valasz_visszavon":
        r = post("/api/reply/unschedule", {"id": v[0]})
    elif c == "automata":
        on = (v[0] if v else "").lower() in ("be", "on", "igen")
        r = post("/api/agy/settings", {"auto_send": on, "confirm": True})
    elif c == "agy":
        r = post("/api/claude/command", {"task": " ".join(v)})
    elif c == "tanul":
        r = post("/api/claude/learn", {"q": v[0], "a": " ".join(v[1:])})
    elif c == "agy2":
        r = post("/api/claude/to_agy2", {"text": " ".join(v)})
    elif c == "kerdes":
        r = post("/api/agy/answer", {"id": v[0], "answer": " ".join(v[1:])})
    else:
        print("Ismeretlen parancs.\n" + __doc__); return
    print(json.dumps(r, ensure_ascii=False)[:1500])


if __name__ == "__main__":
    main(sys.argv[1:])
