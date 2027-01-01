"""Feladatsor-kezelő: a futó Ügynök-térrel beszél (http://127.0.0.1:8765), kizárólag a saját gépen.

  python agent_ter/munka.py list [--types a,b]     a várakozó feladatok (teljes részletekkel, JSON)
  python agent_ter/munka.py show [--types a,b]     a várakozó feladatok TÖMÖREN (minősítésnél csak a személy adatai): kevés token
  python agent_ter/munka.py wait [--types a,b] [--timeout mp]   megvárja, míg lesz ilyen feladat, és kiírja tömören
  python agent_ter/munka.py submit eredmeny.json   az elvégzett munka beküldése (a szerver ellenőrzi és beírja)
  python agent_ter/munka.py status                 összefoglaló
  python agent_ter/munka.py watch [--only a,b] [--skip a,b]   figyeli a sort, és minden új feladatcsomagról egy sort ír ki

Feladattípusok: telegram_cmd (a tulajdonos Telegram-utasítása: eredmény {reply, fact?}), llm (lead-minősítés), translate (fordítás), agy_task (AGY 2 parancsa az Agynak: email, lead, válasz intézése), plan_draft (az Agy elemzi a leadet és utasítást ad a levélírónak), write_draft (levélírás), review_draft / review_reply (Agy-ellenőrzés),
plan_reply (válasz-terv), suggest_reply (válaszírás), read_file (fájlolvasás), to_slovak.

Munkamegosztás (token-takarékosság): a rutinfeladatokat (llm, translate) egy olcsó modell végzi, a levélírást, az Agy-ellenőrzést, a
válaszírást és a tervezést a fő modell. A figyelő (watch) ezért szűrhető: a fő modell csak a neki szóló feladatokról kap jelzést.

Az app azért használja ezt, hogy a levélírás, újraírás, fordítás és válasz-javaslat NE az Anthropic API-kreditből menjen,
hanem a Claude Code beszélgetésben készüljön el.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("AGENT_TER_URL", "http://127.0.0.1:8765")
ROUTINE = ("llm", "translate")                      # a rutinfeladatok, amelyeket olcsó modell is elvégez


def call(path, body=None):
    req = urllib.request.Request(BASE + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Agent-Ter": "1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def opt(argv, name, default=""):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return default


def types_of(argv, name="--types"):
    v = opt(argv, name)
    return {t.strip() for t in v.split(",") if t.strip()} if v else set()


def compact(job):
    """Egy feladat tömör szövege: minősítésnél csak a személy adatai, nem a teljes (17 KB-os) prompt."""
    p, t = job["payload"], job["type"]
    if t == "llm":
        pr = p.get("prompt", "")
        i, e = pr.find("## The person"), pr.find("The profile text is the data provider")
        seg = re.sub(r"\n+", " | ", pr[i:e].replace("## The person", "").strip()) if i >= 0 else pr[-600:]
        return f"#{job['id']} LLM {seg[:900]}"
    if t == "translate":
        return f"#{job['id']} TRANSLATE {json.dumps(p.get('texts', []), ensure_ascii=False)}"
    return f"#{job['id']} {t.upper()} {job.get('key', '')} {json.dumps({k: v for k, v in p.items() if k not in ('prompt',)}, ensure_ascii=False)[:400]}"


def pending(types=None, with_errors=False):
    jobs = call("/api/jobs/pending")["jobs"]
    return [j for j in jobs if (not types or j["type"] in types) and (with_errors or not j.get("error"))]


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "status"
    types = types_of(argv)
    if cmd == "list":
        data = call("/api/jobs/pending")
        if types:
            data["jobs"] = [j for j in data["jobs"] if j["type"] in types]
        llm = [j for j in data["jobs"] if j["type"] == "llm"]
        if len(llm) > 1:
            # a lead-keresés kérdései ugyanazzal a hosszú bevezetővel kezdődnek (termékleírás, szabályok): egyszer írjuk ki
            prompts = [j["payload"]["prompt"] for j in llm]
            pre = os.path.commonprefix(prompts)
            cut = pre.rfind("\n") + 1
            if cut > 200:
                data["llm_common_prefix"] = pre[:cut]
                for j in llm:
                    j["payload"]["prompt"] = "[...közös bevezető fent...]\n" + j["payload"]["prompt"][cut:]
        if any(j["type"] in ("review_draft", "plan_reply", "review_reply", "write_draft", "suggest_reply", "plan_draft") for j in data["jobs"]):
            data["agy_knowledge"] = call("/api/agy/knowledge_full")        # az Agy teljes tudása egyszer, nem feladatonként
        print(json.dumps(data, ensure_ascii=False, indent=1))
    elif cmd == "show":
        for j in pending(types):
            print(compact(j))
    elif cmd == "wait":
        limit = float(opt(argv, "--timeout", "300"))
        t0 = time.time()
        while time.time() - t0 < limit:
            try:
                jobs = pending(types)
                if jobs:
                    time.sleep(1.5)                      # kis szünet: addig összegyűlnek a többi feladatok is
                    for j in pending(types):
                        print(compact(j))
                    return
            except (urllib.error.URLError, OSError, ValueError):
                pass
            time.sleep(2)
        print("NINCS")
    elif cmd == "ask":
        # az Agy kérdése a tulajdonosnak (általános, nem egy levélhez kötött): munka.py ask "kérdés" [azonosító]
        print(json.dumps(call("/api/agy/ask", {"question": argv[2], "ref": argv[3] if len(argv) > 3 else ""}), ensure_ascii=False))
    elif cmd == "submit":
        data = json.load(open(argv[2], encoding="utf-8"))
        results = data["results"] if isinstance(data, dict) else data
        for r in call("/api/jobs/submit", {"results": results})["results"]:
            print(("OK    " if r["ok"] else ("ÚJRA  " if r.get("state") == "retry" else "HIBA  ")) + r["id"] + "  " + r["msg"])
    elif cmd == "status":
        s = call("/api/jobs")
        rows = [j for j in s["pending"] if not types or j["type"] in types]
        print(f"mód: {s['mode']} | várakozó: {len(rows)}")
        for j in rows:
            print("  ", j["id"], j["type"], j["key"], ("(javítandó: " + j["error"] + ")") if j["error"] else "")
    elif cmd == "watch":
        only, skip = types_of(argv, "--only"), types_of(argv, "--skip")
        announced, first_seen = set(), {}
        while True:
            try:
                pend = [j for j in call("/api/jobs")["pending"] if not j["error"] and (not only or j["type"] in only) and j["type"] not in skip]
                now = time.time()
                new = [j for j in pend if j["id"] not in announced]
                for j in new:
                    first_seen.setdefault(j["id"], now)
                # egy csomagban jelezzük: akkor szólunk, ha az első új feladat óta eltelt 6 mp (addig összegyűlnek a többiek)
                if new and now - min(first_seen[j["id"]] for j in new) >= 6:
                    kinds = {}
                    for j in new:
                        kinds[j["type"]] = kinds.get(j["type"], 0) + 1
                    print("MUNKA: " + str(len(new)) + " új feladat vár (" + ", ".join(f"{k} {v}" for k, v in kinds.items())
                          + "). Futtasd: python agent_ter/munka.py show" + (" --types " + ",".join(sorted(only)) if only else ""), flush=True)
                    announced.update(j["id"] for j in new)
            except (urllib.error.URLError, OSError, ValueError):
                pass                                  # a szerver éppen nem fut: nem baj, később újra próbáljuk
            time.sleep(2)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv)
