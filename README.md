# Zero Asszisztens

Többagentes üzleti asszisztens: **Zero** a főfőnök, alatta agent-csapat dolgozik, és egy helyi dashboard mutatja az üzletet.

**Ez üres sablon.** Nincs benne cégadat, termék, ár, levélszabály, kulcs vagy jelszó. Mindezt az új használó adja meg.

## Első beállítás

1. Telepítse a Python 3.12-t, majd a projekt mappájában futtassa:
   ```
   py -3.12 -m venv engine\.venv
   engine\.venv\Scripts\python.exe -m pip install -r engine\requirements.txt
   engine\.venv\Scripts\python.exe -X utf8 setup_zero.py
   ```
   A beállító üres adatbázist hoz létre, és bekéri a cég nevét, az email-címet, a jelszót és az SMTP/IMAP adatokat.
2. Töltse ki a tudást: `knowledge/termek_hu.md`, `engine/agent_ter/agy_tudas.md`, `engine/agent_ter/levelminta.md`.
3. Adja meg a szabályait az `engine/agent_ter/beallitas.json` fájlban:
   - `tiltott_kifejezesek`, `tiltott_targyszavak`: szavak listája,
   - `kotelezo_elemek`: például `[{"nev": "egyéni ajánlat", "minta": "egyéni\\s+ajánlat"}]`.
   - `celcsoport`: az előnyben részesített iparágak, `kizart_cegek`: kihagyandó cégek, `lancok_kihagyasa`: `true` esetén az üzletláncok kimaradnak.

   További szabályok a dashboard **Tudás és szabályok** oldalán vehetők fel.
4. Az API-kulcsokat, a Telegram-botot és a naptárat az **Integrációk** oldalon adja meg.

Amíg a cég és a tulajdonos neve nincs kitöltve, hideglevél nem küldhető. Az élő küldés alapból ki van kapcsolva.
A lead-kereséshez a külön telepíthető OpenOutreach kereső is kell, ez nincs a csomagban.

## Indítás

Dupla kattintás: `START_ZERO.bat` (megnyílik a dashboard: http://127.0.0.1:8780). Csak ezen a gépen érhető el.

## Menü

| Oldal | Mire jó |
|---|---|
| Áttekintés | Élő számok, tölcsér, agent-csapat, célszámláló, engedélyre váró kérések, jegyzetek, meetingek, élő tevékenység |
| Agentek | A csapat, átnevezés, szüneteltetés, engedélyek agentenként, az agency-agents könyvtár (268 leírás) |
| Leadek | Minősített leadek HU és SK, szűrők, megkeresés indítása |
| Válaszok | Az ügyfelek válaszai; a Válaszoló javaslatot ír (HU, SK, EN), a küldés engedélykéréssel megy |
| Kimenő levelek | A magyar levelek: szerkesztés, jóváhagyás, küldés |
| Meetingek | Rögzített és javasolt időpontok, naptárfájl |
| **Engedélyek** | Függő kérések, műveletek szintje (tiltva / engedélyt kér / önállóan), tartós engedélyek (időre vagy visszavonásig), előzmények |
| **Jegyzetek** | Ragasztós jegyzetfal: saját jegyzetek és az agentek javaslatai (hiba, ötlet, teendő) |
| **Tudás és szabályok** | Cégadatok, playbook, szabályok, megszólítás-stílus, döntések, nyitott kérdések; címkézett, szerkeszthető, verziózott |
| **Integrációk** | Telegram, naptár (Google vagy emailes meghívó), levelezés, Ügynök-tér, telefon (tervezett), mindegyiknél a beállítás menete |
| Fájlok | PDF, Word, Excel, CSV, Google Sheet feltöltése és olvasása |
| Beállítások | Cél, élő küldés, rendszerállapot |

## Hogyan működik az engedélyezés

Minden művelet, amit egy agent nem tehet meg magától, **engedélykérésként** az Engedélyek oldalra kerül: új levél leadnek, új címzett, válasz, naptár-foglalás,
jegyzet-javaslat. A tulajdonos jóváhagyja, elutasítja (az indok megmarad), vagy tartós engedélyt ad egy agentnek (1 óra, 24 óra, 7 nap, visszavonásig).
A művelet szintje állítható: tiltva, engedélyt kér, önállóan. Az agent saját engedélye csak szigoríthat. Az élő küldés külön kapcsoló, alapból KI.

## Memória

A Zero minden bejegyzése (cégadatok, playbook, szabályok, stílus, engedélyek, döntések, nyitott kérdések) címkézett és szerkeszthető. Minden mentés új verziót ad,
a régi visszanézhető. A bejegyzések a `memory/` mappában olvasható fájlként is megjelennek (az AGY és Claude is olvashatja). A szabályok élnek: a stílus
(köszönések, felhívás szava) és a „tiltott:” sorok a magyar levélíró szabályellenőrét módosítják azonnal. Az engedély-változások és döntések maguktól bekerülnek.

## Jegyzetek és Őrszem

Az Őrszem öt percenként, költség nélkül ellenőrzi a rendszert (motor leáll, Claude-keret fogy, levél vár jóváhagyásra, lead vár megkeresésre, lassú ütem), és jegyzetet ír.
A „Növekedés” agent kérésre új ötleteket ír a számokból (Claude-futás, keretvédelemmel). Az elvetett javaslatot 7 napig nem hozza vissza.

## Naptár

Két mód, mindkettő engedélykéréssel: (1) Google Naptár összekötéssel (ütközés-ellenőrzés, a résztvevő meghívót kap), (2) összekötés nélkül naptár-meghívó (.ics) emailben.
A Google összekötés menete az Integrációk oldalon van, lépésenként.

## Parancsok (a felső sávba írva)

- „Keress fodrászt Győrben” · „Felderítő, keress 30 kávézót Budapesten”
- „Írj levelet a pelda.hu oldalnak” · „Írj levelet info@pelda.sk címre” (.hu: magyar Levélíró, egyébként az AGY; engedélykéréssel)
- „Mi a helyzet?” · „Mutasd a magyar A leadeket” · „Foglalj meetinget a Példa Kft.-vel holnap 10:00-ra”
- „Adj ötleteket” · „Írd fel: …” · „Mi vár engedélyre?” · „Mutasd a válaszokat”
- „Nevezd át a Felderítőt Amirra” (pontosan: „Nevezd át a Felderítőt így: Amir”)

## Biztonság

- Csak `127.0.0.1`, Host/Origin ellenőrzés, minden írás POST + fejléc, szigorú CSP, a feltöltött fájl nevét tisztítja.
- A weboldalak olvasása SSRF-védett. A Google-kulcsok csak a helyi data mappában vannak, a felületre nem kerülnek ki.
- Az élő küldés alapból KI. Küldésnél tiltólista, már megkeresettek, napi korlát, szünet, leiratkozás sor érvényes.
- Keretvédelem: 80% heti Claude-használat fölött a keresés nem ír magától leveleket, 93% fölött nem indul új Claude-futás.

## Fejlesztés

```
engine\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

A tesztek hálózat és Claude nélkül, izolált mappákkal futnak, és az élő motort nem érik el.
