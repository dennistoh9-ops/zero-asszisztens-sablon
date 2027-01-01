"""Fájlolvasás: PDF, Word (docx), Excel (xlsx), CSV, szöveg, és nyilvános Google Sheet. Csak standard könyvtár + pypdf (ha van).

Védelem: méretkorlát, zip-bomba és XML-entitás ellenőrzés, a Google Sheet csak google.com hostról tölthető le, a fájlnév tisztítva.
Hiba esetén mindig érthető magyar üzenet, soha nem kivétel.
"""
import csv
import io
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import urlparse

from . import config

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
      "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
ALLOWED = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".json", ".tsv"}
ZIP_UNPACKED_MAX = 80 * 1024 * 1024


def safe_name(name):
    n = re.sub(r"[^\w.\- ()ÁÉÍÓÖŐÚÜŰáéíóöőúüű]", "_", str(name or "fajl").replace("\\", "/").split("/")[-1])
    return (n.strip(" .") or "fajl")[:120]


def ext_of(name):
    m = re.search(r"\.[A-Za-z0-9]{1,5}$", name or "")
    return m.group(0).lower() if m else ""


def _err(msg, name=""):
    return {"ok": False, "name": name, "msg": msg}


def _xml(data):
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data[:2000] and b"ENTITY" in data[:4000]:
        raise ValueError("A fájl gyanús XML-szerkezetet tartalmaz.")
    return ET.fromstring(data)


def _check_zip(z):
    total = sum(i.file_size for i in z.infolist())
    if total > ZIP_UNPACKED_MAX or len(z.infolist()) > 2000:
        raise ValueError("A fájl kicsomagolva túl nagy, ezért nem olvasom be.")


def read_docx(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        _check_zip(z)
        root = _xml(z.read("word/document.xml"))
    out = []

    def para(p):
        t = []
        for el in p.iter():
            if el.tag == f"{{{NS['w']}}}t" and el.text:
                t.append(el.text)
            elif el.tag in (f"{{{NS['w']}}}tab",):
                t.append("\t")
            elif el.tag in (f"{{{NS['w']}}}br",):
                t.append("\n")
        return "".join(t).strip()

    body = root.find("w:body", NS)
    for el in (body if body is not None else []):
        if el.tag == f"{{{NS['w']}}}p":
            s = para(el)
            if s:
                out.append(s)
        elif el.tag == f"{{{NS['w']}}}tbl":
            for tr in el.iter(f"{{{NS['w']}}}tr"):
                cells = [" ".join(para(p) for p in tc.iter(f"{{{NS['w']}}}p")).strip() for tc in tr.findall("w:tc", NS)]
                if any(cells):
                    out.append(" | ".join(cells))
    return "\n".join(out)


def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref or "")
    n = 0
    for ch in (letters.group(0) if letters else "A"):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(data):
    """Vissza: [(lapnév, sorok)]. Soronként legfeljebb 60 oszlop, laponként legfeljebb 20 000 sor."""
    sheets = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        _check_zip(z)
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in _xml(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        wb = _xml(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in _xml(z.read("xl/_rels/workbook.xml.rels"))}
        for sh in wb.find("m:sheets", NS):
            rid = sh.get(f"{{{NS['r']}}}id")
            target = (rels.get(rid) or "").lstrip("/")
            path = target if target.startswith("xl/") else "xl/" + target
            if path not in names:
                continue
            rows = []
            for row in _xml(z.read(path)).iter(f"{{{NS['m']}}}row"):
                cells = {}
                for c in row.findall("m:c", NS):
                    idx = _col_index(c.get("r"))
                    if idx >= 60:
                        continue
                    t, v = c.get("t"), c.find("m:v", NS)
                    if t == "s" and v is not None and v.text and v.text.isdigit() and int(v.text) < len(shared):
                        val = shared[int(v.text)]
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
                    else:
                        val = v.text if v is not None and v.text is not None else ""
                    cells[idx] = val.strip()
                if cells:
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
                if len(rows) >= 20000:
                    break
            sheets.append((sh.get("name") or "Lap", rows))
    return sheets


def read_pdf(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise ValueError("A PDF-olvasó (pypdf) nincs telepítve.")
    rd = PdfReader(io.BytesIO(data))
    if rd.is_encrypted:
        try:
            if not rd.decrypt(""):
                raise ValueError("A PDF jelszóval védett, ezért nem tudom elolvasni.")
        except Exception:
            raise ValueError("A PDF jelszóval védett, ezért nem tudom elolvasni.")
    pages = []
    for i, p in enumerate(rd.pages):
        if i >= 300:
            break
        try:
            pages.append((p.extract_text() or "").strip())
        except Exception:
            pages.append("")
    return pages, len(rd.pages)


def _decode(data):
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def read_csv(data):
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=";,\t|")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if text[:2000].count(";") > text[:2000].count(",") else ","
    rows = [[c.strip() for c in r[:60]] for r in csv.reader(io.StringIO(text), dialect)]
    return [r for r in rows if any(r)][:20000]


def _table_text(rows, limit=400):
    return "\n".join(" | ".join(r) for r in rows[:limit])


def read_bytes(name, data):
    """Fájl tartalma bájtokból. Vissza: {"ok","name","kind","text","rows"(táblázatnál),"meta":{...}} vagy {"ok":False,"msg"}."""
    name = safe_name(name)
    ext = ext_of(name)
    if len(data) > config.UPLOAD_MAX:
        return _err("A fájl 25 MB-nál nagyobb, ezért nem olvasom be.", name)
    if not data:
        return _err("A fájl üres.", name)
    if ext not in ALLOWED:
        return _err("Ezt a fájltípust nem tudom olvasni. Elfogadott: PDF, Word (docx), Excel (xlsx), CSV, TXT, MD, JSON.", name)
    try:
        meta, rows, kind = {}, None, ext[1:]
        if ext == ".pdf":
            pages, total = read_pdf(data)
            text = "\n\n".join(f"[{i + 1}. oldal]\n{p}" for i, p in enumerate(pages) if p)
            meta = {"oldal": total}
            if not text.strip():
                return _err("A PDF-ben nincs olvasható szöveg (valószínűleg szkennelt kép). Kérem, töltse fel szöveges formában.", name)
        elif ext == ".docx":
            text = read_docx(data)
            if not text.strip():
                return _err("A Word-fájl üres, vagy nem tartalmaz szöveget.", name)
        elif ext == ".xlsx":
            sheets = read_xlsx(data)
            if not sheets or not any(r for _, r in sheets):
                return _err("Az Excel-fájl üres.", name)
            rows = max((r for _, r in sheets), key=len)
            text = "\n\n".join(f"[{n}]\n{_table_text(r)}" for n, r in sheets)
            meta = {"lapok": [n for n, _ in sheets], "sorok": sum(len(r) for _, r in sheets)}
        elif ext in (".csv", ".tsv"):
            rows = read_csv(data)
            text = _table_text(rows)
            meta = {"sorok": len(rows)}
        elif ext == ".json":
            text = _decode(data)
        else:
            text = _decode(data)
        truncated = len(text) > config.TEXT_MAX
        return {"ok": True, "name": name, "kind": kind, "text": text[:config.TEXT_MAX], "rows": rows, "truncated": truncated, "meta": meta}
    except zipfile.BadZipFile:
        return _err("A fájl sérült, vagy nem valódi " + ext[1:].upper() + " fájl.", name)
    except (ET.ParseError, KeyError):
        return _err("A fájl szerkezete hibás, ezért nem tudom elolvasni.", name)
    except ValueError as exc:
        return _err(str(exc), name)
    except Exception:
        return _err("A fájlt nem sikerült elolvasni.", name)


# ---- Google Sheet (csak nyilvános, csak google.com) ----

class _Redir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        host = (urlparse(newurl).hostname or "").lower()
        if not (host.endswith("google.com") or host.endswith("googleusercontent.com")):
            raise urllib.error.URLError("nem engedélyezett átirányítás")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read_google_sheet(url):
    u = urlparse(str(url or "").strip())
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_\-]{20,})", u.path)
    if u.scheme != "https" or (u.hostname or "").lower() != "docs.google.com" or not m:
        return _err("Ez nem egy érvényes Google Sheet hivatkozás.")
    gid = re.search(r"gid=(\d+)", (u.query or "") + "&" + (u.fragment or ""))
    export = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv" + (f"&gid={gid.group(1)}" if gid else "")
    try:
        op = urllib.request.build_opener(_Redir)
        with op.open(urllib.request.Request(export, headers={"User-Agent": config.UA}), timeout=20) as r:
            data = r.read(config.UPLOAD_MAX + 1)
            ctype = (r.headers.get("Content-Type") or "").lower()
    except Exception:
        return _err("A Google Sheet nem érhető el. Ellenőrizze, hogy a megosztása 'Bárki, aki rendelkezik a linkkel' (megtekintő) legyen.")
    if "csv" not in ctype and b"<html" in data[:400].lower():
        return _err("A Google Sheet nem nyilvános, ezért nem tudom elolvasni. Állítsa a megosztását 'Bárki, aki rendelkezik a linkkel'.")
    return read_bytes("google_sheet.csv", data)


# ---- Táblázatból leadek ----

HEADERS = {
    "company": ("cegnev", "ceg", "nev", "company", "firma", "nazov", "vallalkozas", "business", "name", "obchodnemeno", "uzlet"),
    "email": ("email", "emailcim", "e-mail", "mail", "emailovaadresa", "emailaddress"),
    "website": ("web", "weboldal", "website", "url", "honlap", "domain", "stranka", "webstranka"),
    "phone": ("telefon", "tel", "phone", "telefonszam", "mobil", "telefonne"),
    "city": ("varos", "city", "mesto", "telepules", "obec"),
    "category": ("kategoria", "category", "tipus", "iparag", "industry", "odvetvie", "branza"),
    "contact": ("kapcsolattarto", "contact", "kontakt", "kontaktnaosoba", "tulajdonos", "owner", "vezeto"),
}


def _hn(s):
    import unicodedata
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower())


def leads_from_rows(rows):
    """Táblázatsorokból lead-jelöltek. Az első olyan sor a fejléc, amelyben legalább két ismert oszlopnév van. Fejléc nélkül nem találgat."""
    if not rows:
        return [], "A táblázat üres."
    hdr_i, mapping = None, {}
    for i, r in enumerate(rows[:10]):
        mp = {}
        for ci, cell in enumerate(r):
            h = _hn(cell)
            for field, names in HEADERS.items():
                if field not in mp and h in names:
                    mp[field] = ci
        if len(mp) >= 2:
            hdr_i, mapping = i, mp
            break
    if hdr_i is None:
        return [], "Nem találtam fejlécet (például: Cégnév, Email, Weboldal). Kérem, adjon fejlécet az első sorba."
    out, seen = [], set()
    for r in rows[hdr_i + 1:]:
        g = lambda k: (r[mapping[k]].strip() if k in mapping and mapping[k] < len(r) else "")
        email = g("email").lower()
        web = g("website")
        company = g("company")
        if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", email):
            email = ""
        if not (company or email or web):
            continue
        key = email or web.lower() or company.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": company, "email": email, "website": web, "phone": g("phone"), "city": g("city"), "category": g("category"), "contact": g("contact")})
    return out, ""
