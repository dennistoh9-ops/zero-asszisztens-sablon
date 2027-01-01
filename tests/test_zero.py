"""Zero tesztek (nincs hálózat, nincs Claude-hívás, izolált adatmappa). Futtatás: python -m unittest discover -s tests"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"        # a motor "nem elérhető": a tesztek így izoláltak
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import boss, events, files, hu_rules, leads_osm, meetings, netsafe, pipeline, qualify, registry, settings  # noqa: E402


def make_docx(paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", xml)
    return b.getvalue()


def make_xlsx(rows):
    ss, cells = [], []
    for r, row in enumerate(rows, 1):
        cs = ""
        for c, v in enumerate(row):
            ss.append(v)
            cs += f'<c r="{chr(65 + c)}{r}" t="s"><v>{len(ss) - 1}</v></c>'
        cells.append(f'<row r="{r}">{cs}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Lap1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{s}</t></si>" for s in ss) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(cells)}</sheetData></worksheet>')
    return b.getvalue()


GOOD_HU = """Tisztelt Hölgyem/Uram!

Láttam, hogy a Szalon Példa fodrászatban személyre szabott hajápolást kínálnak. Példa Anna vagyok, a Példa Kft. ügyvezetője, és egyéni ajánlatot készítek önöknek, ha kíváncsiak rá.

Mikor lenne alkalmas egy rövid beszélgetés?"""



from zero import llm as _llm_guard
import os as _os_guard
_os_guard.environ["ZERO_NO_SEND"] = "1"                              # a tesztek soha nem küldhetnek valódi levelet
_llm_guard.exe = lambda: ""                              # a tesztek soha nem hívhatnak valódi Claude-ot (token)

class TestFiles(unittest.TestCase):
    def test_docx(self):
        r = files.read_bytes("a.docx", make_docx(["Első sor", "Második sor"]))
        self.assertTrue(r["ok"])
        self.assertIn("Második sor", r["text"])

    def test_xlsx_and_leads(self):
        r = files.read_bytes("l.xlsx", make_xlsx([["Cégnév", "Email", "Weboldal"], ["Példa Kft", "info@pelda.hu", "pelda.hu"], ["Másik Bt", "", "masik.hu"]]))
        self.assertTrue(r["ok"])
        leads, why = files.leads_from_rows(r["rows"])
        self.assertEqual(len(leads), 2)
        self.assertEqual(leads[0]["email"], "info@pelda.hu")

    def test_csv_semicolon_and_cp1250(self):
        data = "Cégnév;Email;Város\nÁrvíztűrő Kft;info@arvizturo.hu;Győr\n".encode("cp1250")
        r = files.read_bytes("x.csv", data)
        self.assertTrue(r["ok"])
        leads, _ = files.leads_from_rows(r["rows"])
        self.assertEqual(leads[0]["name"], "Árvíztűrő Kft")

    def test_no_header(self):
        leads, why = files.leads_from_rows([["a", "b"], ["c", "d"]])
        self.assertEqual(leads, [])
        self.assertIn("fejléc", why)

    def test_bad_inputs(self):
        self.assertFalse(files.read_bytes("x.exe", b"MZ")["ok"])
        self.assertFalse(files.read_bytes("x.docx", b"not a zip")["ok"])
        self.assertFalse(files.read_bytes("x.pdf", b"%PDF-broken")["ok"])
        self.assertFalse(files.read_bytes("x.txt", b"")["ok"])

    def test_entity_bomb_rejected(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("word/document.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>')
        self.assertFalse(files.read_bytes("x.docx", b.getvalue())["ok"])

    def test_safe_name(self):
        self.assertEqual(files.safe_name("../../etc/passwd"), "passwd")
        self.assertNotIn("\\", files.safe_name("C:\\a\\b.csv"))

    def test_google_sheet_url_checks(self):
        self.assertFalse(files.read_google_sheet("http://docs.google.com/spreadsheets/d/" + "a" * 30)["ok"])
        self.assertFalse(files.read_google_sheet("https://evil.com/spreadsheets/d/" + "a" * 30)["ok"])


class TestSecurity(unittest.TestCase):
    def test_ssrf_blocked(self):
        for u in ("http://127.0.0.1:8765/api/state", "http://localhost/", "http://169.254.169.254/latest/meta-data", "http://10.0.0.5/", "file:///etc/passwd", "http://[::1]/"):
            with self.assertRaises(Exception, msg=u):
                netsafe.fetch(u, timeout=2)

    def test_scrub(self):
        t = events.scrub('Hívd meg: /api/find {"n":10} a C:\\Users\\valaki\\x.txt fájlt sk-abcdefghijklmnopqrstuv')
        self.assertNotIn("/api/", t)
        self.assertNotIn("{", t)
        self.assertNotIn("C:\\", t)
        self.assertNotIn("sk-abcdef", t)


class TestRegistry(unittest.TestCase):
    def test_rename_rules(self):
        self.assertTrue(registry.rename("scout", "Amir")["ok"])
        self.assertEqual(registry.get("scout")["name"], "Amir")
        self.assertIn("Felderítő (HU)", registry.get("scout")["aliases"])
        self.assertFalse(registry.rename("qualifier", "amir")["ok"])          # ütközés kisbetűvel
        self.assertFalse(registry.rename("qualifier", "Ámir")["ok"])          # ütközés ékezettel
        self.assertFalse(registry.rename("qualifier", "stop")["ok"])
        self.assertFalse(registry.rename("qualifier", "A")["ok"])
        self.assertFalse(registry.rename("qualifier", "x" * 41)["ok"])
        self.assertFalse(registry.rename("qualifier", "Bob<script>")["ok"])
        self.assertTrue(registry.rename("scout", "Felderítő")["ok"])

    def test_resolve(self):
        registry.rename("meeting", "Jane")
        a, rest = registry.resolve("Jane, foglalj időpontot")
        self.assertEqual(a["id"], "meeting")
        self.assertEqual(rest, "foglalj időpontot")
        a, rest = registry.resolve("Janenek, foglalj időpontot")
        self.assertEqual(a and a["id"], "meeting")
        a, rest = registry.resolve("@Zero mi a helyzet")
        self.assertEqual(a["id"], "zero")
        a, rest = registry.resolve("Keress fodrászt Győrben")
        self.assertIsNone(a)
        a, rest = registry.resolve("Valaki, csináljon valamit")
        self.assertIsNone(a)
        a, rest = registry.resolve("régi név")
        self.assertIsNone(a)
        registry.rename("meeting", "Meeting")

    def test_boss_cannot_be_disabled_and_perms(self):
        self.assertFalse(registry.set_enabled("zero", False)["ok"])
        registry.set_enabled("scout", False)
        self.assertEqual(registry.can("scout", "leads.search"), "off")
        registry.set_enabled("scout", True)
        self.assertFalse(registry.set_perm("scout", "nincs.ilyen", "auto")["ok"])
        self.assertFalse(registry.set_perm("scout", "leads.search", "mindent")["ok"])


class TestLeads(unittest.TestCase):
    def _cfg(self, **kw):
        from zero import beallitas
        old, beallitas.FILE = beallitas.FILE, Path(tempfile.mkdtemp()) / "beallitas.json"
        self.addCleanup(setattr, beallitas, "FILE", old)
        beallitas.FILE.write_text(json.dumps(kw), encoding="utf-8")

    def test_target_group_comes_only_from_settings(self):
        a, b = ({"name": "Példa Egy", "category": c, "website": "http://pelda-egy.hu"} for c in ("Kávézó", "Ügyvéd"))
        self._cfg()
        self.assertEqual(qualify.score(a)["score"], qualify.score(b)["score"])
        self._cfg(celcsoport=["Ügyvéd"])
        self.assertLess(qualify.score(a)["score"], qualify.score(b)["score"])

    def test_category_and_chains(self):
        self.assertEqual(leads_osm.find_category("keress fodrászt")[0], "Fodrász / borbély")
        self.assertEqual(leads_osm.find_category("kávézók")[0], "Kávézó")
        self.assertIsNone(leads_osm.find_category("valami teljesen más"))
        self.assertFalse(qualify.is_chain("Nagylánc Expressz"))               # üres sablon: nincs kizárt cég
        self._cfg(kizart_cegek=["Nagylánc", "Aldi"])
        self.assertTrue(qualify.is_chain("Nagylánc Expressz"))
        self.assertFalse(qualify.is_chain("Kovács Fodrászat"))
        self.assertFalse(qualify.is_chain("Aldiana Szalon"))

    def test_qualify(self):
        good = {"name": "Szalon Példa", "category": "Fodrász / borbély", "website": "https://szalonpelda.hu", "email": "info@szalonpelda.hu", "phone": "+36 1", "has_hours": True}
        self._cfg(kizart_cegek=["Nagylánc"])
        q = qualify.score(good)
        self.assertGreaterEqual(q["score"], 70)
        self.assertEqual(q["tier"], "A")
        self.assertTrue(qualify.score({"name": "Nagylánc", "category": "Pékség"})["reject"])
        self.assertTrue(qualify.score(good, known={"szalonpelda.hu"})["reject"])
        self.assertTrue(qualify.score(good, blocked_domains={"szalonpelda.hu"})["reject"])
        self.assertTrue(qualify.score({"name": "", "category": "Kávézó"})["reject"])
        self.assertTrue(qualify.score({"name": "Podnik.", "category": "Kávézó", "website": "http://x.sk"})["reject"])
        self.assertFalse(qualify.score({"name": "Kaviareň Príklad", "category": "Kávézó", "website": "http://kaviaren-priklad.sk"})["reject"])
        self.assertTrue(qualify.score(dict(good, closed=True))["reject"])
        self.assertEqual(qualify.chain_domains_in([{"website": "http://lanc.hu/a"}] * 3), {"lanc.hu"})

    def test_pipeline_dedupe(self):
        a = {"name": "Teszt Szalon", "category": "Fodrász / borbély", "website": "http://teszt-szalon.hu", "email": "info@teszt-szalon.hu", "city": "Győr", "country": "HU", "osm_id": "n1"}
        r1 = pipeline.add_many([a])
        r2 = pipeline.add_many([dict(a, osm_id="n2")])             # ugyanaz a weboldal
        self.assertEqual(r1["added"], 1)
        self.assertEqual(r2["duplicate"], 1)
        self.assertEqual(len(pipeline.list_leads(country="HU")), 1)
        self.assertEqual(pipeline.list_leads(country="SK"), [])
        self.assertEqual(len(pipeline.list_leads(q="teszt")), 1)

    def test_osm_parse(self):
        els = [{"type": "node", "id": 5, "lat": 47.6, "lon": 17.6, "tags": {"name": "Haj Stúdió", "website": "hajstudio.hu", "email": "ROSSZ", "opening_hours": "Mo-Fr 9-17"}},
               {"type": "node", "id": 6, "tags": {"shop": "hairdresser"}}]
        out = leads_osm.parse_elements(els, "HU", "Fodrász / borbély", "Győr")
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["website"], "http://hajstudio.hu")
        self.assertEqual(out[0]["email"], "")
        self.assertTrue(out[0]["has_hours"])


class TestHuRules(unittest.TestCase):
    """A sablonban nincs beépített tartalmi szabály: csak a használó beallitas.json fájlja és a memória szabályai élnek."""

    def setUp(self):
        from zero import beallitas
        self.b, self.old = beallitas, beallitas.FILE
        beallitas.FILE = Path(tempfile.mkdtemp()) / "beallitas.json"

    def tearDown(self):
        self.b.FILE = self.old

    def _rules(self, **kw):
        self.b.FILE.write_text(json.dumps(dict({"ceg": "Példa Kft.", "tulajdonos": "Példa Anna"}, **kw)), encoding="utf-8")

    def test_empty_template_blocks_sending(self):
        self.assertTrue(any("beallitas.json" in p for p in hu_rules.problems("Rövid kérdés a szalonról", GOOD_HU)))

    def test_configured_without_rules_is_good(self):
        self._rules()
        self.assertEqual(hu_rules.problems("Rövid kérdés a szalonról", GOOD_HU), [])

    def test_own_rules(self):
        self._rules(tiltott_kifejezesek=["beszélgetés"], tiltott_targyszavak=["kérdés"], kotelezo_elemek=["garancia"])
        self.assertEqual(len(hu_rules.problems("Rövid kérdés a szalonról", GOOD_HU)), 3)

    def test_structure(self):
        self._rules()
        self.assertTrue(any("tárgy" in p for p in hu_rules.problems("Hi", GOOD_HU)))
        self.assertTrue(any("hossza" in p for p in hu_rules.problems("Rövid kérdés a szalonról", "Rövid.")))


class TestSetup(unittest.TestCase):
    def test_empty_db_then_mail_settings(self):
        import sqlite3
        import setup_zero
        db = Path(tempfile.mkdtemp()) / "data" / "db.sqlite3"
        self.assertTrue(setup_zero.create_db(db))
        self.assertFalse(setup_zero.create_db(db))
        keys = ("name", "address", "password", "smtp_host", "smtp_port", "imap_host", "imap_port", "signature")
        setup_zero.save_mail(dict(zip(keys, ("Példa", "a@pelda.hu", "proba", "smtp.pelda.hu", 587, "imap.pelda.hu", 993, "Üdv"))), db)
        c = sqlite3.connect(db)
        row = c.execute("select mailbox_address, smtp_port, llm_api_key from openoutreach_config_siteconfig").fetchall()
        others = sum(c.execute(f'select count(*) from "{n}"').fetchone()[0] for (n,) in c.execute("select name from sqlite_master where type='table' and name not like 'sqlite%'").fetchall())
        c.close()
        self.assertEqual(row[0][:2], ("a@pelda.hu", "587"))
        self.assertFalse(row[0][2])
        self.assertEqual(others, 1)                       # a beállítás-soron kívül minden tábla üres


class TestMeetings(unittest.TestCase):
    def test_parse_when(self):
        now = datetime(2026, 11, 18, 9, 0)                       # szerda
        self.assertEqual(meetings.parse_when("holnap 10:00", now), datetime(2026, 11, 19, 10, 0))
        self.assertEqual(meetings.parse_when("ma 14 óra", now), datetime(2026, 11, 18, 14, 0))
        self.assertEqual(meetings.parse_when("péntek 9:30", now), datetime(2026, 11, 20, 9, 30))
        self.assertEqual(meetings.parse_when("holnapután", now), datetime(2026, 11, 20, 10, 0))
        self.assertEqual(meetings.parse_when("2026-12-01 15:00", now), datetime(2026, 12, 1, 15, 0))
        self.assertIsNone(meetings.parse_when("valamikor", now))
        self.assertIsNone(meetings.parse_when("2026-13-45", now))

    def test_add_and_ics(self):
        when = datetime.now() + timedelta(days=2)
        r = meetings.add("Példa Kft", when=when.replace(hour=11, minute=0, second=0, microsecond=0))
        self.assertTrue(r["ok"])
        ics = meetings.ics(r["meeting"]["id"])
        self.assertIn("BEGIN:VEVENT", ics)
        self.assertIn("Példa Kft", ics)
        self.assertFalse(meetings.add("", when=when)["ok"])
        self.assertFalse(meetings.add("Múlt Kft", when=datetime.now() - timedelta(days=1))["ok"])
        r2 = meetings.add("Időpont nélkül")
        self.assertEqual(r2["meeting"]["status"], "requested")
        self.assertEqual(len(r2["meeting"]["slots"]), 3)
        self.assertIsNone(meetings.ics(r2["meeting"]["id"]))


class TestBoss(unittest.TestCase):
    def test_search_needs_city_and_category(self):
        r = boss.handle("Keress fodrászt")
        self.assertIn("városban", r["reply"])
        r = boss.handle("Keress valamit Győrben")
        self.assertIn("vállalkozást", r["reply"])

    def test_cities(self):
        names = [c[0] for c in boss.find_cities("keress kávézót Győrben és Dunaszerdahelyen")]
        self.assertEqual(names, ["Győr", "Dunaszerdahely"])
        self.assertEqual(boss.find_cities("gyors fodrász"), [])                  # a 'gyors' nem Győr
        self.assertEqual(boss.parse_count("keress 40 fodrászt Győrben"), 40)
        self.assertEqual(boss.parse_count("keress fodrászt"), 30)
        self.assertEqual(boss.parse_count("keress 5000 fodrászt"), 100)

    def test_live_send_cannot_be_toggled_by_voice(self):
        r = boss.handle("kapcsold be az élő küldést")
        self.assertIn("dashboard", r["reply"])
        self.assertFalse(settings.get()["live_send"])

    def test_help_and_empty(self):
        self.assertIn("Keress", boss.handle("mit tudsz?")["reply"])
        self.assertFalse(boss.handle("   ")["ok"])
        self.assertFalse(boss.handle("x" * 2000)["ok"])

    def test_rename_by_command(self):
        r = boss.handle("Nevezd át a Kutatót Mátyásra")
        self.assertIn("mostantól Mátyás.", r["reply"])
        self.assertEqual(registry.get("researcher")["name"], "Mátyás")
        registry.rename("researcher", "Kutató")

    def test_rename_suffix_and_explicit_form(self):
        self.assertEqual(boss._strip_case("Amirra"), "Amir")
        self.assertEqual(boss._strip_case("Mátyásra"), "Mátyás")
        boss.handle("Nevezd át a Kutatót így: Sárára")
        self.assertEqual(registry.get("researcher")["name"], "Sárára")
        registry.rename("researcher", "Kutató")

    def test_freemail_target_rejected(self):
        r = boss.handle("Írj levelet a gmail.com oldalnak")
        self.assertIn("nem egy cég weboldala", r["reply"])

    def test_meeting_command(self):
        r = boss.handle("Foglalj meetinget a Teszt Kft.-vel 2030-01-15 10:00-ra")
        self.assertIn("Teszt Kft", r["reply"])


class TestSettings(unittest.TestCase):
    def test_deals(self):
        self.assertFalse(settings.add_deal("", 100)["ok"])
        self.assertFalse(settings.add_deal("X", "nem szám")["ok"])
        self.assertFalse(settings.add_deal("X", -5)["ok"])
        before = settings.public()["customers"]
        self.assertTrue(settings.add_deal("Valódi Kft", 250)["ok"])
        self.assertEqual(settings.public()["customers"], before + 1)


if __name__ == "__main__":
    unittest.main()


class TestPolish(unittest.TestCase):
    def test_on(self):
        from zero import leakguard
        self.assertEqual(leakguard.polish("Az Ön levele kész. Önnek is jó? Kedves Önök!"), "Az ön levele kész. Önnek is jó? Kedves Önök!")
        self.assertEqual(leakguard.polish("Tisztelt Ön!"), "Tisztelt Ön!")
