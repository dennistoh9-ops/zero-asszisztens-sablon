"""Új induló keresések beírása a lead-kereső tárolójába (ezt az Agy, vagyis Claude Code használja).

Mikor kell: ha a kereső lefutott, de "no search left worth firing" / "0 leads" lett, mert az induló keresések halottak (a BetterContact
adatbázisában nincs rájuk találat). Az induló keresések az egyetlen kreatív lépés, minden további keresést a kereső maga állít össze a
megtalált emberek cégcímkéiből. Ez a szkript ugyanazt írja be, amit a kereső saját "write_initial_population" lépése: Search sorokat.

  python agent_ter/uj_keresesek.py FILE.json

FILE: {"country": "Slovakia", "country_code": "sk", "headcount_min": 1, "headcount_max": 50,
       "searches": [{"title": "owner", "tag": "cosmetics", "state": "", "seniority": "owner"}, ...]}
(title: a beosztás szavai, mindegyik szónak szerepelnie kell; tag: a cég LinkedIn-címkéje, egy kifejezés; state: régió vagy üres;
 seniority: owner, founder, c_suite, partner, vp, head, director, manager, senior, mid-level, entry, intern vagy üres)

Csak akkor futtasd, amikor a keresés NEM fut. Nem költ kreditet (csak adatbázis-sorokat ír).
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "openoutreach.settings")


def main(path):
    import django
    django.setup()
    from openoutfind.core.models import Search
    from openoutfind.core.pipeline.icp import WrittenSearch, as_terms

    data = json.loads(Path(path).read_text(encoding="utf-8"))
    country = data.get("country", "Slovakia")
    new = dead = dup = bad = 0
    for s in data["searches"]:
        w = WrittenSearch(title=s.get("title", ""), tag=s.get("tag", ""), state=s.get("state", ""), seniority=s.get("seniority") or None)
        terms = as_terms(w, country)
        if not terms.is_legal:
            bad += 1
            print("ELDOBVA (nem érvényes):", s)
            continue
        obj, created = Search.objects.get_or_create(key=terms.key, defaults={
            "terms": terms.as_json(), "origin": Search.Origin.WRITTEN, "headcount_min": int(data.get("headcount_min", 1)),
            "headcount_max": int(data.get("headcount_max", 50)), "country_code": str(data.get("country_code", "sk")).lower()})
        if created:
            new += 1
            print("ÚJ      ", terms.as_text())
        elif obj.dead:
            dead += 1
            print("HALOTT  ", terms.as_text(), "(már kipróbálva, nincs találat)")
        else:
            dup += 1
            print("MÁR VAN ", terms.as_text())
    print(f"kész: {new} új, {dup} már megvolt, {dead} halott, {bad} érvénytelen")


if __name__ == "__main__":
    main(sys.argv[1])
