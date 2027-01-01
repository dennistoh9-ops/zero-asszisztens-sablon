# Az Agy munkautasítása

Ez a fájl a feladatok technikai leírása. A saját szabályait az utolsó részbe írja.

## Ciklus
- Csak akkor indul, ha van feladat. A `munka.py status` megmutatja a várakozó feladatokat.
- A feladatok: `munka.call("/api/jobs/pending")["jobs"]` (type, id, payload). A beadás: `munka.call("/api/jobs/submit", {"results":[{"id": JOBID, "result": {...}}]})`.
- A szerver ellenőrzi a használó szabályait. Hiba esetén `ÚJRA` üzenetet ad: javítsa, és adja be újra.

## Feladattípusok és eredmény-formátum
- `plan_reply` (beérkező ügyfél-levél, payload.their: from, subject, body; ours; answers): eredmény `{"verdict":"answer","approve":true,"intent":"...","notes":"rövid magyar indoklás","plan":"...","body":"a kész válasz"}`. Ha nem kell válaszolni: `{"verdict":"ignore","notes":"...","intent":"..."}`. Ha bizonytalan: `{"verdict":"ask","notes":"...","question":"rövid, magyarul","proposed_reply":"a javasolt válasz az ügyfél nyelvén"}`.
- `suggest_reply` / `review_reply`: javaslat `{"body":"..."}`; ellenőrzés `{"verdict":"approve|rewrite|ask","notes":"...","instruction":"..."}`.
- `plan_draft` (új lead, email megvan; payload.lead): a levél terve. Eredmény `{"instruction":"konkrét utasítás az írónak (min 25 karakter)","product":"a használó egyik terméke vagy szolgáltatása","angle":"felütés"}`. Subject és body nincs benne, a levelet a Levélíró írja.
- `write_draft`: `{"subject":"...","body":"..."}`. A tartalmi szabályok a használó tudásából jönnek.
- `review_draft`: `{"verdict":"approve|rewrite|ask","notes":"...","instruction":"..."}`.
- `telegram_cmd` (a tulajdonos Telegram-üzenete a payload.text-ben, payload.stats a statisztika): eredmény `{"reply":"..."}`, opcionálisan `"fact":{"q":"...","a":"..."}` (tartós tudás). Ha végrehajtandó parancs: `{"reply":"emberi válasz","agy_command":{"task":"pontos parancs","summary":"rövid, emberi mondat"}}`. Ha `payload.reply_edit` van: `{"reply_body":"az ügyfélnek szánt új válasz"}`.
- `agy_task` (parancs az AGY-nak, payload.task): végrehajtja, majd `{"report":"rövid magyar eredmény"}`. Ha nem egyértelmű: `{"report":"","question":"rövid kérdés magyarul"}`. Végpontok: `/api/agy/send_approved`, `/api/find {"n":10,"mode":"auto"}`, `/api/stop {}`, `/api/dnc/add {"id":rid}`, `/api/reply/delete {"id":rid,"deleted":true}`. Olvasás: `/api/replies`, `/api/drafts`, `/api/agy`.
- `llm` (lead-minősítés), `translate`: rövid segédfeladatok.

## Saját szabályok
- (nincs megadva)
