# Zero Asszisztens: fejlesztői jegyzet

- Ez üres sablon: cégadatot, terméket, árat, szabályt vagy kulcsot ne írjon a kódba. Ezek helye a `beallitas.json`, a tudásfájlok és a dashboard.
- Tesztek: `engine\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests`. A tesztek nem küldhetnek levelet és nem hívhatnak Claude-ot.
- A `Store.update` függvénye nem adhat vissza nem-None értéket, mert az lesz az új adat.
- A CSP miatt nincs inline style, csak CSS-osztály (`web/theme.css`).
- Az `engine/agent_ter/AGY_MUNKAUTASITAS.md` feladattípusait a program olvassa, a formátumsorokat ne törölje.
