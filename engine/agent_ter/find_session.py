"""Lead-keresés "session" módban: a kereső LLM-hívásait (minősítés, kulcsszavak, ICP, szabályok) NEM az Anthropic API
kapja, hanem a feladatsorba kerülnek, és Claude Code (én) válaszolok rájuk a beszélgetésben. Az API-kredit nem fogy.

Működés: a kereső (openoutfind) minden LLM-hívása a `openoutfind.core.llm.get_llm_model` függvényen megy át. Ez a
burkoló ugyanazt a függvényt egy pydantic-ai FunctionModel-re cseréli, amely
  1. a teljes promptot és a kért kimeneti sémát feladatként beküldi az Ügynök-térnek (/api/jobs/add),
  2. megvárja, míg Claude Code beküldi a választ (munka.py submit),
  3. a választ strukturált kimenetként adja vissza a keresőnek.
A kereső csomagját nem módosítja, csak futásidőben cseréli a modellt. Használat (a szerver indítja):

  python agent_ter/find_session.py find 30 --emails [--brief FILE]
"""
import asyncio
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("AGENT_TER_URL", "http://127.0.0.1:8765")
WAIT_SECONDS = int(os.environ.get("AGENT_TER_LLM_WAIT", "1800"))      # ennyit vár egy válaszra, mielőtt feladja


def _call(path, body=None, timeout=20):
    req = urllib.request.Request(
        BASE + path, method="POST" if body is not None else "GET",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None,
        headers={"Content-Type": "application/json", "X-Agent-Ter": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _prompt_text(messages, info):
    """A modellnek szánt teljes szöveg: rendszerutasítás + felhasználói prompt (a sablonból kirenderelve)."""
    from pydantic_ai.messages import ModelRequest, SystemPromptPart, UserPromptPart
    parts = []
    if getattr(info, "instructions", None):
        parts.append(str(info.instructions))
    for m in messages:
        if isinstance(m, ModelRequest):
            for p in m.parts:
                if isinstance(p, (SystemPromptPart, UserPromptPart)):
                    c = p.content
                    parts.append(c if isinstance(c, str) else json.dumps(c, ensure_ascii=False, default=str))
    return "\n\n".join(x for x in parts if x)


async def _ask(messages, info):
    from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
    tool = info.output_tools[0] if info.output_tools else None
    payload = {"prompt": _prompt_text(messages, info),
               "tool": tool.name if tool else "",
               "schema": (tool.parameters_json_schema if tool else None)}
    jid = None
    for attempt in range(6):
        try:
            jid = (await asyncio.to_thread(_call, "/api/jobs/add", {"type": "llm", "payload": payload}))["id"]
            break
        except (urllib.error.URLError, OSError, KeyError, ValueError):
            await asyncio.sleep(2 + attempt * 2)
    if not jid:
        raise RuntimeError("az Ügynök-tér nem érhető el, nem tudom a feladatot beküldeni")
    t0 = time.time()
    while time.time() - t0 < WAIT_SECONDS:
        await asyncio.sleep(2)
        try:
            job = (await asyncio.to_thread(_call, "/api/job?id=" + jid)).get("job")
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if not job:
            raise RuntimeError("a feladat eltűnt a sorból (a keresés leállítva?)")
        if job["status"] == "done":
            res = job.get("result") or {}
            if tool:
                return ModelResponse(parts=[ToolCallPart(tool_name=tool.name, args=res)])
            return ModelResponse(parts=[TextPart(content=str(res.get("text", "")))])
        if job["status"] == "failed":
            raise RuntimeError("Claude Code nem tudta elvégezni: " + str(job.get("msg", "")))
    raise RuntimeError(f"Claude Code {WAIT_SECONDS // 60} percen belül nem válaszolt (nincs nyitva a beszélgetés?)")


def install():
    import openoutfind.core.llm as llm
    from pydantic_ai.models.function import FunctionModel

    def get_llm_model():
        return FunctionModel(_ask, model_name="claude-code-session")

    llm.get_llm_model = get_llm_model

    # A kereső minden indulás előtt egy próbaüzenetet küld az Anthropic API-nak (readiness._check_llm), és ha az elutasítja
    # (például elfogyott a kredit), azonnal leáll. Session módban a "modell" Claude Code, az API-t nem használjuk, ezért ezt a
    # próbát kihagyjuk: a keresés kredit nélkül is elindul. (A próba csak ellenőrzés, nem része a keresésnek.)
    import openoutfind.core.readiness as readiness

    def _session_check():
        readiness.logger.info("judging with Claude Code (session mode, no API credit used)")

    readiness._check_llm = _session_check

    # "Csak email-keresés" mód (Email-keresés gomb): a kosár meglévő leadeivel dolgozik, csak email címet keres. A kereső ciklusa, ha nincs
    # más dolga, a "find & qualify new leads" sorra lép (új lead keresése és minősítése): azt ilyenkor kivesszük, így nem keres és
    # nem minősít senkit, és ha nincs több email-munka, a futás befejeződik.
    import django

    real_setup = django.setup
    emails_only = os.environ.get("AGENT_TER_EMAILS_ONLY") == "1"

    def setup_then_patch(*args, **kwargs):
        out = real_setup(*args, **kwargs)
        import openoutfind.core.cycle as cycle              # a modellek csak a Django betöltése után importálhatók
        rows = cycle.ROWS
        if emails_only:
            rows = tuple(r for r in rows if r[0] != "find & qualify new leads")

        # Egyszerre csak EGY lead email-keresése fut: új címet csak akkor rendel, ha az előző már lezárult (megvan az email, vagy
        # nincs). Addig a kereső a rendelt cím állapotát kérdezi le (az első sor), és a kreditet sem költi egyszerre többre.
        orig_buy = cycle._buy_addresses

        def buy_one_at_a_time(site_config, model):
            from openoutfind.crm.models import Deal, DealState
            if Deal.objects.filter(state=DealState.FINDING_EMAIL).exists():
                return False
            return orig_buy(site_config, model)

        orig_check = cycle._check_lookups

        def check_waiting(site_config, model):
            # Csak email-keresés módban nincs más dolga a körnek, mint várni a rendelt cím eredményére: a kereső ilyenkor "nincs mit
            # tenni"-nek venné és leállna. Ezért megvárjuk a következő lekérdezés idejét (legfeljebb 60 mp-et egyszerre), és úgy folytatjuk.
            if emails_only and not cycle._due(cycle.DealState.FINDING_EMAIL).exists():
                from django.utils import timezone
                from openoutfind.crm.models import Deal, DealState
                nxt = Deal.objects.filter(state=DealState.FINDING_EMAIL, not_before__isnull=False).order_by("not_before").first()
                if nxt is not None:
                    import time as _t
                    _t.sleep(max(1.0, min(60.0, (nxt.not_before - timezone.now()).total_seconds())))
            return orig_check(site_config, model)

        rows = tuple((n, buy_one_at_a_time, s) if f is orig_buy else ((n, check_waiting, s) if f is orig_check else (n, f, s)) for n, f, s in rows)
        cycle.ROWS = rows

        # Gyorsabb email-keresés: a kereső a rendelt cím állapotát duplázódó időközzel kérdezi le (5, 10, 20, 40, 80, 160 mp ...), így a
        # kész eredményre percekig is várhat. A lekérdezés ingyenes, ezért legfeljebb 15 mp-enként kérdezünk.
        import openoutfind.enrichment.lookup as lookup
        orig_delay = lookup._delay_for
        lookup._delay_for = lambda deal: min(orig_delay(deal), 15)
        return out

    django.setup = setup_then_patch


def main():
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")        # a kereső stdout-ja a CSV, oda nem kerülhet díszlet
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    install()
    from openoutreach.__main__ import main as cli
    sys.argv = ["openoutreach"] + sys.argv[1:]
    code = cli()
    sys.exit(code if isinstance(code, int) else 0)


if __name__ == "__main__":
    main()
