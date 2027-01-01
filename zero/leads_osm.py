"""Lead-forrás API-kulcs nélkül: OpenStreetMap (Nominatim + Overpass). Magyarország és Szlovákia, település + iparág szerint.

A Google Maps közvetlen kinyerése a Google szabályait sértené és letiltják, ezért az OSM az alap. A Google hivatalos Places API-ja
később kulccsal köthető be (places_api.py), ugyanebbe a formátumba.
Udvarias használat: egy keresés = 1 helykereső + 1 adatkérés, saját User-Agent, időkorlát, találati felső határ.
"""
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import config

NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
COUNTRY = {"HU": "hu", "SK": "sk"}


def _n(t):
    return re.sub(r"[^a-z0-9 ]+", "", unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()).strip()


# kulcsszó (ékezet nélkül, tőalak) -> (megjelenített kategória, OSM szűrők)
CATEGORIES = [
    (("fodrasz", "kadernic", "hairdress", "borbely", "barber", "holic"), "Fodrász / borbély", [("shop", "hairdresser")]),
    (("kozmetik", "szepsegszalon", "szepseg", "kozmeticka", "salon krasy", "beauty"), "Szépségszalon", [("shop", "beauty")]),
    (("korom", "nechty", "nail"), "Körmös", [("shop", "beauty")]),
    (("etterem", "vendeglo", "restaur", "restauraci", "bistro"), "Étterem", [("amenity", "restaurant")]),
    (("kavezo", "kaviaren", "cafe", "kavehaz"), "Kávézó", [("amenity", "cafe")]),
    (("pizz",), "Pizzéria", [("amenity", "restaurant"), ("cuisine", "pizza")]),
    (("pekseg", "pekarn", "bakery", "pekar"), "Pékség", [("shop", "bakery")]),
    (("cukrasz", "cukrarn", "confection", "cukraszda"), "Cukrászda", [("shop", "pastry"), ("shop", "confectionery")]),
    (("viragbolt", "viragos", "kvetin", "florist"), "Virágbolt", [("shop", "florist")]),
    (("autoszerviz", "autoservis", "szerviz", "car repair", "autoszerelo"), "Autószerviz", [("shop", "car_repair")]),
    (("vendeghaz", "penzion", "panzio", "guest house", "szallas"), "Vendégház / panzió", [("tourism", "guest_house")]),
    (("szalloda", "hotel"), "Szálloda", [("tourism", "hotel")]),
    (("edzoterem", "fitness", "fitnes", "konditerem", "posilovna"), "Edzőterem", [("leisure", "fitness_centre")]),
    (("masszazs", "masaz", "massage"), "Masszázs", [("shop", "massage")]),
    (("ruhabolt", "obchod s odevmi", "clothes", "butik", "boutique"), "Ruhabolt / butik", [("shop", "clothes"), ("shop", "boutique")]),
    (("ajandek", "darcek", "gift"), "Ajándékbolt", [("shop", "gift")]),
    (("optika", "szemuveg", "optic"), "Optika", [("shop", "optician")]),
    (("fogorvos", "zubar", "dentist"), "Fogászat", [("amenity", "dentist")]),
    (("patika", "gyogyszertar", "lekaren", "pharmacy"), "Gyógyszertár", [("amenity", "pharmacy")]),
    (("hentes", "mesiar", "butcher"), "Hentes", [("shop", "butcher")]),
    (("borozo", "bar ", "pub", "kocsma", "vinaren"), "Bár / borozó", [("amenity", "bar"), ("amenity", "pub")]),
    (("furdo", "wellness", "spa"), "Wellness / fürdő", [("leisure", "spa"), ("amenity", "spa")]),
    (("allatorvos", "veterin", "vet"), "Állatorvos", [("amenity", "veterinary")]),
    (("kerekpar", "bicykel", "bicycle", "bike"), "Kerékpárbolt", [("shop", "bicycle")]),
    (("jatek", "hracky", "toy"), "Játékbolt", [("shop", "toys")]),
]


# az Ügynök-tér keresései által használt további iparágak (a lead-szűrő mindet kínálja, akkor is, ha még nincs hozzá lead)
EXTRA_CATEGORIES = ["Webshop / e-shop", "Szépségipar", "Bistro", "Kávé / kávézó (coffee)", "Ékszer", "Divat / ruházat", "Cipőbolt", "Lakberendezés / bútor", "Kert / barkács",
                    "Könyvesbolt", "Hobbi", "Kisállat-bolt", "Tetoválóstúdió", "Bor / borászat", "Élelmiszer", "Sport", "Fitnesz", "Stúdió", "Kiskereskedelem", "Taxi", "Rendelő / klinika"]


# Az ország teljes lefedése: magyar vármegyék és szlovák kerületek (a térképes adatbázis közigazgatási határai). "Magyar piac" = egész Magyarország, "szlovák piac" = egész Szlovákia.
REGIONS = {
    "HU": ["Budapest", "Pest vármegye", "Győr-Moson-Sopron vármegye", "Komárom-Esztergom vármegye", "Fejér vármegye", "Veszprém vármegye", "Vas vármegye", "Zala vármegye",
           "Somogy vármegye", "Tolna vármegye", "Baranya vármegye", "Bács-Kiskun vármegye", "Csongrád-Csanád vármegye", "Békés vármegye", "Jász-Nagykun-Szolnok vármegye",
           "Hajdú-Bihar vármegye", "Szabolcs-Szatmár-Bereg vármegye", "Borsod-Abaúj-Zemplén vármegye", "Heves vármegye", "Nógrád vármegye"],
    "SK": ["Bratislavský kraj", "Trnavský kraj", "Nitriansky kraj", "Trenčiansky kraj", "Žilinský kraj", "Banskobystrický kraj", "Prešovský kraj", "Košický kraj"],
}


def industries():
    """Az iparágak, amelyekre a térképes keresés működik (az automata keresés iparág-választója)."""
    return [label for _, label, _ in CATEGORIES]


def all_category_labels():
    out = [label for _, label, _ in CATEGORIES]
    return out + [x for x in EXTRA_CATEGORIES if x not in out]


def find_category(text):
    """A szövegben említett első iparág. Vissza: (név, szűrők) vagy None."""
    t = " " + _n(text) + " "
    for keys, label, tags in CATEGORIES:
        if any(k in t for k in keys):
            return label, tags
    return None


def _get_json(url, params=None, data=None, timeout=45):
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(full, data=(urllib.parse.urlencode(data).encode() if data else None),
                                 headers={"User-Agent": config.UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(8_000_000).decode("utf-8"))


def geocode(place, country):
    """Település -> OSM relation-azonosító és a hivatalos név. Vissza: {"area": int, "name": str, "lat","lon"} vagy None."""
    try:
        res = _get_json(NOMINATIM, {"q": place, "format": "json", "limit": 5, "countrycodes": COUNTRY.get(country, "hu,sk"),
                                    "addressdetails": 0, "accept-language": "hu,sk"})
    except (urllib.error.URLError, OSError, ValueError):
        return None
    for r in res:
        if r.get("osm_type") == "relation" and r.get("osm_id"):
            bb = None
            try:
                s_, n_, w_, e_ = [float(x) for x in r["boundingbox"]]
                bb = (s_, n_, w_, e_)
            except (KeyError, ValueError, TypeError):
                pass
            return {"area": 3600000000 + int(r["osm_id"]), "name": (r.get("display_name") or place).split(",")[0], "lat": r.get("lat"), "lon": r.get("lon"), "bb": bb}
    if res and res[0].get("osm_type") in ("way", "node") and res[0].get("boundingbox"):
        s, n, w, e = res[0]["boundingbox"]
        return {"bbox": f"{s},{w},{n},{e}", "name": (res[0].get("display_name") or place).split(",")[0], "lat": res[0].get("lat"), "lon": res[0].get("lon")}
    return None


def build_query(geo, tags, limit):
    sel = ""
    for k, v in tags:
        if k == "cuisine":
            continue
        sel += f'nwr["{k}"="{v}"]["name"]{{AREA}};'
    if any(k == "cuisine" for k, _ in tags):                      # pizzéria: étterem + cuisine=pizza
        sel = 'nwr["amenity"="restaurant"]["cuisine"~"pizza"]["name"]{AREA};'
    area = "(area.a)" if "area" in geo else f"({geo['bbox']})"
    head = f"area({geo['area']})->.a;" if "area" in geo else ""
    return f"[out:json][timeout:50];{head}({sel.replace('{AREA}', area)});out center tags {int(limit)};"


def _site(tags):
    w = (tags.get("website") or tags.get("contact:website") or tags.get("url") or "").strip()
    if w and not re.match(r"^https?://", w, re.I):
        w = "http://" + w
    return w[:300]


def parse_elements(elements, country, category, city):
    out = []
    for el in elements:
        t = el.get("tags") or {}
        name = (t.get("name") or "").strip()
        if not name:
            continue
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        addr = " ".join(x for x in (t.get("addr:postcode"), t.get("addr:city"), t.get("addr:street"), t.get("addr:housenumber")) if x)
        email = (t.get("email") or t.get("contact:email") or "").strip().lower().split(";")[0]
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
            email = ""
        out.append({"name": name[:120], "website": _site(t), "email": email, "phone": (t.get("phone") or t.get("contact:phone") or "")[:40],
                    "address": addr[:160], "city": (t.get("addr:city") or city or "")[:60], "country": country, "category": category,
                    "lat": lat, "lon": lon, "source": "osm", "osm_id": f"{el.get('type', 'n')[:1]}{el.get('id')}",
                    "brand": (t.get("brand") or t.get("operator") or "")[:60], "has_hours": bool(t.get("opening_hours")),
                    "closed": any(k.startswith(("disused:", "abandoned:", "was:")) for k in t)})
    return out


_CACHE_FILE = config.DATA / "osm_cache.json"
_CACHE_TTL = 24 * 3600


def _cache_get(key):
    try:
        d = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        v = d.get(key)
        return v["els"] if v and time.time() - v["t"] < _CACHE_TTL else None
    except (OSError, ValueError, KeyError):
        return None


def _cache_put(key, els):
    try:
        try:
            d = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        d = {k: v for k, v in d.items() if time.time() - v.get("t", 0) < _CACHE_TTL}
        d[key] = {"t": time.time(), "els": els}
        tmp = _CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(_CACHE_FILE)
    except OSError:
        pass


def search(place, category_text, country="HU", limit=80):
    """Keresés település + iparág szerint. Vissza: {"ok", "leads": [...], "msg", "geo"}. Hálózati hiba: érthető üzenet."""
    cat = find_category(category_text)
    if not cat:
        return {"ok": False, "msg": "Nem ismerem fel az iparágat. Például: fodrász, étterem, kávézó, szépségszalon, autószerviz, virágbolt.", "leads": []}
    label, tags = cat
    geo = geocode(place, country)
    if not geo:
        return {"ok": False, "msg": f"Nem találtam ilyen települést: {place}.", "leads": []}
    q = build_query(geo, tags, max(10, min(int(limit) * 2, 300)))
    ck = f"{geo.get('area') or geo.get('bbox')}|{label}"
    hit = _cache_get(ck)
    if hit is not None:
        leads = parse_elements(hit, country, label, geo["name"])
        return {"ok": True, "leads": leads, "geo": geo, "category": label, "msg": f"{len(leads)} találat: {geo['name']}, {label}."}
    for ep in OVERPASS:
        try:
            data = _get_json(ep, data={"data": q}, timeout=55)
            els = data.get("elements", [])
            _cache_put(ck, els)
            leads = parse_elements(els, country, label, geo["name"])
            return {"ok": True, "leads": leads, "geo": geo, "category": label, "msg": f"{len(leads)} találat: {geo['name']}, {label}."}
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(1.0)
    if geo.get("bb"):                                          # nagy terület (vármegye, kerület) túl nehéz egyben: négy negyedre bontva, kisebb lekérdezésekkel
        s_, n_, w_, e_ = geo["bb"]
        ms, mw = (s_ + n_) / 2, (w_ + e_) / 2
        els, ok_any = [], False
        for qs, qn, qw, qe in ((s_, ms, w_, mw), (s_, ms, mw, e_), (ms, n_, w_, mw), (ms, n_, mw, e_)):
            qq = build_query({"bbox": f"{qs:.5f},{qw:.5f},{qn:.5f},{qe:.5f}", "name": geo["name"]}, tags, max(10, min(int(limit), 150)))
            for ep in OVERPASS:
                try:
                    els += _get_json(ep, data={"data": qq}, timeout=55).get("elements", [])
                    ok_any = True
                    break
                except (urllib.error.URLError, OSError, ValueError):
                    time.sleep(1.0)
        if ok_any:
            seen, uniq = set(), []
            for el in els:
                k = (el.get("type"), el.get("id"))
                if k not in seen:
                    seen.add(k)
                    uniq.append(el)
            _cache_put(ck, uniq)
            leads = parse_elements(uniq, country, label, geo["name"])
            return {"ok": True, "leads": leads, "geo": geo, "category": label, "msg": f"{len(leads)} találat: {geo['name']}, {label}."}
    return {"ok": False, "leads": [], "msg": "A térképes adatbázis most nem válaszol, kérem, próbálja meg később."}
