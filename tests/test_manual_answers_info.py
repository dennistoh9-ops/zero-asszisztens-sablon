"""Kézzel küldött válaszok beolvasása az Elküldött mappából (hamis postafiókkal) és az Információk fájlkezelés. Nincs hálózat, Claude vagy valódi levél."""
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test_manual_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"
os.environ["ZERO_NO_SEND"] = "1"
os.environ["AGENT_TER_JOBS_FILE"] = os.path.join(TMP, "jobs.json")
os.environ["AGENT_TER_REPLY_FILE"] = os.path.join(TMP, "valaszok.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import config  # noqa: E402

S = None
if (config.ENGINE_DIR / "server.py").exists():
    if str(config.ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(config.ENGINE_DIR))
    spec = importlib.util.spec_from_file_location("agent_ter_server_manual_test", config.ENGINE_DIR / "server.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)
    assert str(S.REPLY_FILE).startswith(TMP), "a teszt nem írhat az éles válaszok fájljába"      # védelem: egyszer a teszt felülírta az élő valaszok.json-t


def _hdr(to, date, mid):
    return f"To: {to}\r\nSubject: Re: x\r\nDate: {date}\r\nMessage-ID: {mid}\r\n\r\n".encode()


class FakeIMAP:
    """Csak azt tudja, amit a sync_manual_answers használ."""
    def __init__(self, msgs):
        self.msgs = msgs                       # {szám: (to, date, mid, body)}
        self.selected = None

    def login(self, *a):
        return "OK", []

    def logout(self):
        return "OK", []

    def list(self):
        return "OK", [b'(\\HasNoChildren \\Sent) "/" "Sent"']

    def select(self, name, readonly=True):
        self.selected = name
        return "OK", []

    def search(self, charset, *crit):
        return "OK", [b" ".join(str(n).encode() for n in self.msgs)]

    def fetch(self, num, what):
        if "HEADER" in what:
            rows = []
            for n, (to, date, mid, _b) in self.msgs.items():
                rows.append((f"{n} (BODY[HEADER.FIELDS (TO)] {{99}}".encode(), _hdr(to, date, mid)))
                rows.append(b")")
            return "OK", rows
        n = int(num)
        to, date, mid, body = self.msgs[n]
        return "OK", [(f"{n} (BODY[] {{99}}".encode(), (f"To: {to}\r\nSubject: Re: x\r\nDate: {date}\r\nMessage-ID: {mid}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}").encode()), b")"]


@unittest.skipIf(S is None, "nincs beágyazott motor")
class TestManualAnswers(unittest.TestCase):
    def setUp(self):
        self.t0 = time.time() - 3600
        S._replies_save({
            "r1": {"id": "r1", "kind": "reply", "from_addr": "ugyfel@pelda.sk", "at": self.t0, "body": "Mennyibe kerül?", "subject": "Re: ajánlat"},
            "r2": {"id": "r2", "kind": "reply", "from_addr": "masik@pelda.sk", "at": self.t0, "body": "Nem érdekel.", "subject": "Re: ajánlat"},
        })
        S.imaplib_orig = None

    def _run(self, msgs):
        import imaplib
        orig = imaplib.IMAP4_SSL
        imaplib.IMAP4_SSL = lambda *a, **k: FakeIMAP(msgs)
        S._config_row = lambda: {"mailbox_address": "me@x.sk", "mailbox_password": "x"}
        try:
            return S.sync_manual_answers()
        finally:
            imaplib.IMAP4_SSL = orig

    def test_manual_reply_after_customer_marks_answered(self):
        later = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(self.t0 + 600))
        n = self._run({1: ("Ügyfél <ugyfel@pelda.sk>", later, "<m1@x>", "Szia, 120 euró.")})
        self.assertEqual(n, 1)
        r = S._replies_load()
        self.assertTrue(r["r1"]["answers"][0]["manual"])
        self.assertIn("120 euró", r["r1"]["answers"][0]["body"])
        self.assertFalse(r["r2"].get("answers"))               # a másik ügyfél válasza érintetlen

    def test_mail_sent_before_the_customer_reply_does_not_count(self):
        earlier = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(self.t0 - 600))
        self.assertEqual(self._run({1: ("ugyfel@pelda.sk", earlier, "<m0@x>", "Régi hidegmail.")}), 0)
        self.assertFalse(S._replies_load()["r1"].get("answers"))

    def test_second_run_does_not_duplicate(self):
        later = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime(self.t0 + 600))
        msgs = {1: ("ugyfel@pelda.sk", later, "<m1@x>", "Válasz.")}
        self._run(msgs)
        self.assertEqual(self._run(msgs), 0)
        self.assertEqual(len(S._replies_load()["r1"]["answers"]), 1)


class TestNoBuiltInOfferRules(unittest.TestCase):
    def test_template_has_no_product_rule(self):
        self.assertEqual(S._offer_problems("bármilyen szöveg", {"reached": True, "online_payment": True}), ([], {}))


@unittest.skipIf(S is None, "nincs beágyazott motor")
class TestBookingWithPricesOffersBoth(unittest.TestCase):
    PAGE = "<h1>Táncstúdió Példa</h1> Időpontfoglalás online. Árak: egy óra 12 € , bérlet 40 EUR. Edzőterem, nyitvatartás hétköznap."
    LAW = "<h1>Ügyvédi iroda</h1> Foglaljon időpontot konzultációra. Díjszabás: 80 EUR / óra. Irodánk a belvárosban."

    def test_signals_detected(self):
        import web_email
        for page in (self.PAGE, self.LAW):
            sig = web_email._pay_signals(page)
            self.assertTrue(sig["booking"] and sig["prices"], page)
            self.assertFalse(sig["online_payment"])




if __name__ == "__main__":
    unittest.main()
