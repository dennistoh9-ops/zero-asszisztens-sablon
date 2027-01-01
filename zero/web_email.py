"""Nyilvános céges email a weboldalról: azoknak a leadeknek, akiknek a BetterContact nem talált címet (NINCS EMAIL).

A cég weboldalának nyitóoldalát és a tipikus kapcsolat-oldalakat olvassa, és a CÉG SAJÁT TARTOMÁNYÁN lévő, nyilvánosan kiírt email címet
keresi (info@, kontakt@, obchod@ ...). Idegen tartományú címet nem fogad el, kitalálni nem próbál semmit: csak azt használja, ami az
oldalon valóban ki van írva. Stdlib, nincs kredit és nincs API-hívás.
"""
import html
import re
import socket
import urllib.error
import urllib.request

from . import netsafe

# Zero: SK és HU oldalak tipikus kapcsolat-oldalai (a Zero a copy-ban kibővítette, az eredeti Ügynök-tér fájlja változatlan).
PATHS = ["", "/kontakt", "/kontakty", "/contact", "/contacts", "/o-nas", "/about", "/kontaktujte-nas", "/en/contact", "/hu/kapcsolat",
         "/kapcsolat", "/elerhetoseg", "/elerhetosegek", "/rolunk", "/impresszum", "/kapcsolat-felvetel", "/hu/contact"]
UA = "Mozilla/5.0 (compatible; ZeroAsszisztens/0.1)"
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
BAD_LOCAL = re.compile(r"^(noreply|no-reply|donotreply|postmaster|webmaster|abuse|privacy|gdpr|dpo|sentry|example|test|admin|root|hostmaster|mailer-daemon)$", re.I)
BAD_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".css", ".js", ".woff", ".woff2")
PREFER = ["info", "kontakt", "contact", "obchod", "office", "hello", "ahoj", "objednavky", "objednavka", "shop", "eshop", "predaj", "recepcia", "rezervacie", "studio", "salon", "restauracia", "bistro", "cafe", "podpora", "support", "sales", "mail", "email"]


def _get(url, timeout=8):
    """Biztonságos lekérés (netsafe): csak nyilvános cél, korlátozott átirányítás. A hívók az URLError/OSError/ValueError kivételt kezelik."""
    raw, headers = netsafe.fetch(url, timeout=timeout, headers={"User-Agent": UA, "Accept-Language": "hu,sk;q=0.9,en;q=0.5"})
    if not raw:
        return ""
    enc = headers.get_content_charset() or "utf-8"
    try:
        return raw.decode(enc, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def _decode_cf(hexstr):
    try:
        key = int(hexstr[:2], 16)
        return "".join(chr(int(hexstr[i:i + 2], 16) ^ key) for i in range(2, len(hexstr), 2))
    except ValueError:
        return ""


def _emails(page):
    text = html.unescape(page)
    text = re.sub(r"\s*[\[\(\{]\s*(?:at|zavináč|zavinac|@)\s*[\]\)\}]\s*", "@", text, flags=re.I)
    text = re.sub(r"\s*[\[\(\{]\s*(?:dot|bodka|\.)\s*[\]\)\}]\s*", ".", text, flags=re.I)
    out = [m.group(0) for m in EMAIL.finditer(text)]
    out += [_decode_cf(m) for m in re.findall(r'data-cfemail="([0-9a-fA-F]+)"', page)]
    return [e.strip(".").lower() for e in out if e]


def _root(domain):
    d = domain.lower().strip().removeprefix("www.")
    return d


def _owned(email, domain):
    host = email.split("@", 1)[1]
    return host == domain or host.endswith("." + domain)


LINK_KEYS = re.compile(r"kontakt|contact|o-nas|onas|about|impressum|obchodn|ochran|gdpr|podmienk|team|tim(?![a-z])|kde-nas|napiste|reach|vop|zasady|privacy|sluzby|ponuka"
                       r"|kapcsolat|elerhet|rolunk|adatved|adatkezel|aszf|szolgaltat", re.I)
HREF = re.compile(r"""href=["']([^"'#]+)["']""", re.I)
MAILTO = re.compile(r"""mailto:([^"'?\s>]+)""", re.I)


def _norm_domain(url_or_domain):
    d = (url_or_domain or "").strip()
    d = re.sub(r"^[a-z]+://", "", d, flags=re.I).split("/")[0].split("?")[0]
    return _root(d)


def _discover(base, first, domain, limit=8):
    """A nyitóoldal linkjei közül a kapcsolat/rólunk/GDPR/feltételek jellegűek (a cég saját oldalán), plusz a sitemap.xml ilyen címei."""
    from urllib.parse import urljoin, urlparse
    out = []
    def add(u):
        pu = urlparse(u)
        if pu.scheme in ("http", "https") and _owned("x@" + pu.netloc.lower().removeprefix("www."), domain) and u.split("#")[0] not in out:
            out.append(u.split("#")[0])
    for h in HREF.findall(first):
        if h.lower().startswith(("mailto:", "tel:", "javascript:")) or h.lower().endswith(BAD_EXT + (".pdf",)):
            continue
        if LINK_KEYS.search(h):
            add(urljoin(base + "/", html.unescape(h)))
    try:
        sm = _get(base + "/sitemap.xml", timeout=6)
        for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", sm):
            if LINK_KEYS.search(u) and not u.endswith(".xml"):
                add(u)
    except Exception:
        pass
    return out[:limit]


def scan(url_or_domain, allow_foreign=False, max_pages=16):
    """Teljes weboldal-átnézés. Vissza: {"domain", "reached", "pages": [...], "emails": [{"email","own","pages","mailto"}]}.
    allow_foreign: A tulajdonos által megadott oldalnál a más tartományú címet is listázza (own=False), automatikusan csak a saját tartomány kell."""
    domain = _norm_domain(url_or_domain)
    res = {"domain": domain, "reached": False, "pages": [], "emails": []}
    if not domain or "." not in domain:
        return res
    found = {}
    for base in (f"https://{domain}", f"https://www.{domain}", f"http://{domain}"):
        try:
            first = _get(base)
        except (urllib.error.URLError, OSError, ValueError, socket.timeout):
            continue
        res["reached"] = True
        mt = re.search(r"<title[^>]*>(.*?)</title>", first, re.I | re.S)
        if mt:
            t = re.split(r"\s[|\-–—:]\s", html.unescape(re.sub(r"\s+", " ", mt.group(1))).strip())[0].strip()
            res["site_title"] = t[:80]
        urls = [base] + [base + p for p in PATHS[1:]] + _discover(base, first, domain)
        seen, pages = set(), {base: first}
        for u in urls[:max_pages + 8]:
            if len(pages) >= max_pages:
                break
            if u in seen or u in pages:
                continue
            seen.add(u)
            try:
                pages[u] = _get(u, timeout=6)
            except (urllib.error.URLError, OSError, ValueError, socket.timeout):
                continue
        res["pages"] = list(pages)
        for u, page in pages.items():
            cands = [(e, False) for e in _emails(page)] + [(m.lower().strip(".").split("?")[0], True) for m in MAILTO.findall(html.unescape(page)) if "@" in m]
            for e, mt in cands:
                if not EMAIL.fullmatch(e) or e.endswith(BAD_EXT) or BAD_LOCAL.match(e.split("@", 1)[0]):
                    continue
                own = _owned(e, domain)
                if not own and not allow_foreign:
                    continue
                d = found.setdefault(e, {"email": e, "own": own, "pages": [], "mailto": False})
                if u not in d["pages"]:
                    d["pages"].append(u)
                d["mailto"] = d["mailto"] or mt
        break

    def rank(d):
        loc = d["email"].split("@", 1)[0]
        pr = next((i for i, w in enumerate(PREFER) if loc == w or loc.startswith(w)), len(PREFER))
        return (not d["own"], pr, not d["mailto"], -len(d["pages"]), len(d["email"]))
    res["emails"] = sorted(found.values(), key=rank)
    return res


def _visible_text(page):
    t = re.sub(r"(?s)<!--.*?-->", " ", page)
    t = re.sub(r"(?is)<head[^>]*>.*?</head>", " ", t)
    t = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer)[^>]*>.*?</\1>", " ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


_GATEWAY_RE = re.compile(r"stripe|gopay|comgate|paypal|trustpay|tatrapay|besteron|barion|simplepay|payu|adyen|mollie|paygate|csob\s*platobn|"
                         r"platobn\w+\s+brán|platba\s+kartou|platbou\s+kartou|online\s+platb|pay\s+by\s+card|fizet\w+\s+bankkártyával|online\s+fizet|bankkártyás\s+fizet", re.I)
_CART_RE = re.compile(r"do\s+košíka|pridať\s+do\s+košíka|add\s+to\s+cart|košík|pokladňa|checkout|kosárba|kosár|rendelés\s+leadása|woocommerce|shoptet|prestashop|shopify", re.I)
_PHYS_RE = re.compile(r"otváracie\s+hodiny|otváracia\s+doba|prevádzk|predajň|kamenn\w+|navštívte\s+nás|osobný\s+odber|nyitvatart|üzletünk|személyes\s+átvétel|showroom|salón|reštaurác|kaviareň|"
                      r"kaderníctv|kozmetick|ambulanci|ordináci|cukráre|pekáre|vinárstv|ubytovani|penzión|hotel|fodrász|étterem|kávézó|szépségszalon|autószerviz|virágbolt|edzőterem|üzlet", re.I)
_DIGITAL_RE = re.compile(r"e-?book|online\s+kurz\w*|webinár\w*|predplatn\w+|subscription|členstv\w+|licenci\w+|softvér|software|saas|digitáln\w+\s+(?:produkt|obsah)|online\s+školeni\w+|online\s+tanfolyam\w*|előfizet\w+|digitális\s+termék", re.I)


_BOOKING_RE = re.compile(r"id[őo]pont\s*foglal|foglal[aá]s|foglalj|rezerv\w+|objedna[ťt]\s+sa|objednanie|objedn[aá]vk\w+|booking|book\s+(?:an?\s+)?(?:appointment|now|online)|appointment|termín\w*\s+(?:rezerv|objedn)", re.I)
_PRICE_RE = re.compile(r"\d[\d\s.,]*\s*(?:€|eur\b|euro\b|ft\b|huf\b)|cenn[ií]k|[áa]rlista|\bceny?\b|[áa]rak\b|pricing|\bprices?\b", re.I)


def _pay_signals(page_html):
    """mit árulnak és hol fizetnek. shop = van kosár; online_payment = kosár ÉS fizetési kapu; physical = fizikai hely jelei;
    digital_only = online szolgáltatás / előfizetés / digitális termék, fizikai hely nélkül. Csak az oldalon látható jelekből."""
    t = page_html or ""
    shop = bool(_CART_RE.search(t))
    phys = bool(_PHYS_RE.search(t))
    dig = bool(_DIGITAL_RE.search(t))
    return {"shop": shop, "online_payment": bool(shop and _GATEWAY_RE.search(t)), "physical": phys, "digital_only": bool(dig and not phys),
            "booking": bool(_BOOKING_RE.search(t)), "prices": bool(_PRICE_RE.search(t))}


def offer_plan(site):
    """Nincs beépített termékszabály: hogy kinek mit érdemes ajánlani, azt a használó írja le a tudásban."""
    return {"known": False}


def site_summary(url_or_domain, max_chars=2200):
    """A cég weboldalának rövid képe a személyes levélhez: cím, leírás, címsorok, és a nyitó- plusz a 'rólunk' oldal szövege.
    Csak azt adja vissza, ami az oldalon tényleg ott van. Hiba esetén {"reached": False}."""
    domain = _norm_domain(url_or_domain)
    out = {"domain": domain, "reached": False}
    if not domain or "." not in domain:
        return out
    for base in (f"https://{domain}", f"https://www.{domain}", f"http://{domain}"):
        try:
            first = _get(base)
        except (urllib.error.URLError, OSError, ValueError, socket.timeout):
            continue
        if not first:
            continue
        out["reached"] = True
        out["url"] = base
        mt = re.search(r"<title[^>]*>(.*?)</title>", first, re.I | re.S)
        out["title"] = html.unescape(re.sub(r"\s+", " ", mt.group(1))).strip()[:150] if mt else ""
        md = re.search(r"""<meta[^>]+name=["']description["'][^>]+content=["']([^"']*)""", first, re.I) or \
            re.search(r"""<meta[^>]+content=["']([^"']*)["'][^>]+name=["']description["']""", first, re.I)
        out["description"] = html.unescape(md.group(1)).strip()[:300] if md else ""
        heads = [re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", h))).strip()
                 for h in re.findall(r"(?is)<h[1-3][^>]*>(.*?)</h[1-3]>", first)]
        out["headings"] = [h for h in heads if 3 <= len(h) <= 120][:12]
        text = _visible_text(first)
        for p in ("/o-nas", "/about", "/o-mne", "/rolunk", "/about-us", "/kto-sme"):
            try:
                more = _get(base + p, timeout=6)
            except (urllib.error.URLError, OSError, ValueError, socket.timeout):
                continue
            if more:
                text += " | O NÁS: " + _visible_text(more)
                break
        out["text"] = text[:max_chars]
        out.update(_pay_signals(first))
        return out
    return out


def find_email(domain, log=None):
    """Vissza: (email vagy None, szöveg arról, mi történt). Automatikus útvonal: csak a cég saját tartományán lévő cím."""
    d = _norm_domain(domain)
    if not d or "." not in d:
        return None, "nincs weboldal-tartomány"
    r = scan(d)
    if not r["reached"]:
        return None, "a weboldal nem érhető el"
    if not r["emails"]:
        return None, f"nincs nyilvános email a weboldalon ({len(r['pages'])} oldalt néztem át)"
    return r["emails"][0]["email"], f"a weboldalon kiírt cím ({len(r['emails'])} találatból, {len(r['pages'])} oldalból)"


if __name__ == "__main__":
    import sys
    import json
    for d in sys.argv[1:]:
        print(json.dumps(scan(d, allow_foreign=True), ensure_ascii=False, indent=1))
