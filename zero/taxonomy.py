"""A tudás rendezése: minden bejegyzés kap egy TÍPUST (mi ez: termék, ár, levélminta, szabály, tény...) és TERÜLET-címkéket (miről szól: levélírás, telegram, termék, ár, ...).
Így a dashboardon típus és terület szerint is megtalálható, mi hol van. Idempotens: bármikor újra lefuthat, a kézzel módosított címkéket nem törli, csak kiegészíti."""
import re
import unicodedata

from . import memory

AREAS = [   # (címke, kulcsszavak a címben és címkékben; a testben csak a 'testben' kulcsszavak)
    ("levélírás", ("level", "hidegemail", "fogalmaz", "hangnem", "megszolit", "tegez", "tukmal", "emberi", "szemelyes", "ertekesit", "hang es", "tiltott", "kopaszto")),
    ("válaszok", ("valasz", "koszones", "tanult")),
    ("telegram", ("telegram", "kepek", "gomb", "reggeli")),
    ("termék", ("termek", "szolgaltatas", "kiegeszit")),
    ("ár", ("ar ", "arak", "tarifa", "akcio", "ajanlat", "ar leir", "eszkoz")),
    ("email-keresés", ("email-keres", "weboldal", "celpont", "lead")),
    ("működés", ("munkautas", "agy", "lanc", "ciklus", "feladat", "rangsor", "modell", "skill", "jelentes", "indulas", "szerep", "ugyfelszerzes", "folyamat")),
    ("nyelv", ("nyelv", "szlovak", "magyar nyelv", "europa", "helynev")),
    ("cég", ("cegadat", "ki vagyunk", "szerep")),
    ("biztonság", ("biztonsag", "tilto", "korlat")),
    ("engedély", ("engedely",)),
    ("naptár", ("naptar", "meeting")),
]
OLD_TAGS = ("ügynök-tér", "forrás: ügynök-tér")      # a régi forrás-címkék: átvett tudásként a Zero sajátja


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()


def _kind_for(it):
    """Az új típus a cím és a régi típus alapján. None: marad."""
    t, k = it["title"], it["kind"]
    tn = _n(t)
    if k in ("permission", "decision", "question", "style"):
        return None
    if t.startswith("Információs fájlok"):
        return "product"
    if t.startswith("Termékleírás és szabályok:"):
        return "company" if "What we offer" in t or "Bevezető" in t else "rule"
    if t.startswith("Akció:") or tn.startswith(("tudas: ar", "tudas: tarifa", "tudas: egyedi tarifa")):
        return "price"
    if t.startswith(("Levélminta", "Utánkövető levelek")):
        return "template"
    if t.startswith(("Tudott tények", "Tanult leckék", "A tulajdonos szabálya:")) and not t.startswith("A tulajdonos szabálya: minden"):
        return "fact"
    if t.startswith("Munkautasítás:") or t == "Ügyfélszerzés menete" or tn.startswith(("tudas: mikor kerdezz", "tudas: mit ellenoriz", "tudas: valaszok", "tudas: beszelgetos")):
        return "playbook"
    return None


def _areas(it):
    hay = " " + _n(it["title"]) + " " + " ".join(_n(x) for x in it["tags"]) + " "
    out = []
    for tag, keys in AREAS:
        if any(kk in hay for kk in keys):
            out.append(tag)
    k = it["kind"]
    if k == "product" and "termék" not in out:
        out.append("termék")
    if k == "price" and "ár" not in out:
        out.append("ár")
    if k == "template" and "levélírás" not in out:
        out.append("levélírás")
    body = it["body"][:3000]
    if re.search(r"Dobrý deň|Vážen|ďakuj", body):
        out.append("szlovák")
    return out[:6]


def _drop_mirror(eid):
    try:
        for f in memory.MIRROR.glob(f"*/*{eid}.md"):
            f.unlink()
    except OSError:
        pass


def retag(eid, kind=None, add=(), remove=()):
    """Típus és címkék átállítása közvetlenül (nem új verzió: csak rendezés). Vissza: változott-e."""
    holder = {}

    def fn(d):
        it = d["items"].get(eid)
        if not it:
            return
        before = (it["kind"], list(it["tags"]))
        if kind and kind in memory.KINDS and kind != it["kind"]:
            it["kind"] = kind
        tags = [t for t in it["tags"] if t not in remove]
        for t in add:
            if t not in tags:
                tags.append(t)
        it["tags"] = tags[:12]
        holder["changed"] = before != (it["kind"], it["tags"])
        holder["it"] = dict(it)
        holder["moved"] = before[0] != it["kind"]
    memory._S.update(fn)
    if holder.get("changed"):
        if holder.get("moved"):
            _drop_mirror(eid)
        memory._mirror(holder["it"])
    return bool(holder.get("changed"))












def _find(title):
    for i in memory.list_items(archived=False):
        if i["title"] == title:
            return i
    return None




def apply():
    """Rendezés: bejegyzések típusa és területcímkéi. Saját terméket, árat vagy szabályt nem hoz létre. Vissza: {"new": 0, "moved": n, "tagged": n}."""
    moved = tagged = 0
    for it in memory.list_items():
        k = _kind_for(it)
        want = [t for t in _areas({**it, "kind": k or it["kind"]}) if t not in it["tags"]]
        if k and k != it["kind"]:
            moved += 1
        carry = ["átvett"] if any(t in it["tags"] for t in OLD_TAGS) and "átvett" not in it["tags"] else []
        if retag(it["id"], k, add=want + carry, remove=OLD_TAGS):
            tagged += 1
    return {"new": 0, "moved": moved, "tagged": tagged}
