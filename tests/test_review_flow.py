"""Az AGY ellenőrzési lánc: az Agy nem kérhet kötelező elem törlést (végtelen kör), a terv ütközése a weboldallal a tervezésnél derül ki, Zero nem ellenőriz.
Nincs Claude-hívás, nincs hálózat, nincs levélküldés."""
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test_review_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"
os.environ["ZERO_NO_SEND"] = "1"
os.environ["AGENT_TER_JOBS_FILE"] = os.path.join(TMP, "jobs.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import config, host  # noqa: E402

S = None
if (config.ENGINE_DIR / "server.py").exists():
    if str(config.ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(config.ENGINE_DIR))
    spec = importlib.util.spec_from_file_location("agent_ter_server_review_test", config.ENGINE_DIR / "server.py")
    S = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(S)

NO_SITE_PAY = {"reached": True, "online_payment": False, "shop": False, "physical": True}
SHOP = {"reached": True, "online_payment": True, "shop": True, "physical": True}


class TestInstructionConflicts(unittest.TestCase):
    def test_instruction_is_kept_whole(self):
        txt = "Írd újra a levelet. A záró kérdést cseréld személyesebbre."
        self.assertEqual(S._agy_instruction_conflicts(txt, {}), (txt, 0, True))
        self.assertEqual(S._agy_instruction_conflicts("", {}), ("", 0, False))


@unittest.skipIf(S is None, "nincs beágyazott motor")
class TestSetupGate(unittest.TestCase):
    def test_empty_template_blocks_cold_mail_and_own_rules_work(self):
        old, f = S.beallitas.FILE, Path(TMP) / "beallitas_proba.json"
        S.beallitas.FILE = f
        try:
            self.assertTrue(any("beallitas.json" in p for p in S.beallitas.problems("Tárgy", "Szöveg")))
            f.write_text('{"ceg": "Példa Kft.", "tulajdonos": "Példa Anna", "tiltott_kifejezesek": ["zebra"], "kotelezo_elemek": [{"nev": "ajánlat", "minta": "ajánlat"}]}', encoding="utf-8")
            self.assertEqual(S.beallitas.problems("Tárgy", "Egyéni ajánlat"), [])
            self.assertEqual(len(S.beallitas.problems("Tárgy", "Zebra")), 2)
        finally:
            S.beallitas.FILE = old


GOOD = ("Dobrý deň,\n\n" + "x " * 10)


@unittest.skipIf(S is None, "nincs beágyazott motor")
class TestReviewApply(unittest.TestCase):
    def setUp(self):
        self.store = {"7": {"deal": 7, "status": "draft", "subject": "Tárgy a levélhez", "body": "Dobrý deň, szöveg", "company": "Teszt", "to": "a@b.sk",
                            "weboldal": NO_SITE_PAY, "review": {"status": "pending", "round": 0}}}
        self._orig = {k: getattr(S, k) for k in ("_drafts_load", "_drafts_save", "_email_problems", "_agy_autosend", "_agy_settings", "job_add", "_promo_empty")}
        S._drafts_load = lambda: self.store
        S._drafts_save = lambda d: None
        S._agy_autosend = lambda kind, ref: self.sent.append((kind, ref))
        S._agy_settings = lambda: {"max_rounds": 2, "enabled": True}
        S._promo_empty = lambda: False
        self.queued = []
        S.job_add = lambda t, p, key="": self.queued.append((t, key))
        self.sent = []
        self.probs = []
        S._email_problems = lambda subject, body, site=None: list(self.probs)

    def tearDown(self):
        for k, v in self._orig.items():
            setattr(S, k, v)

    def _job(self):
        d = self.store["7"]
        return {"type": "review_draft", "payload": {"deal": 7, "round": 0, "draft": {"subject": d["subject"], "body": d["body"]}}}


    def test_real_objection_still_goes_back_to_writer(self):
        res = {"verdict": "rewrite", "notes": "Nyelvtani hiba van a második mondatban.", "instruction": "Javítsd ki a második mondat nyelvtanát: a 'mám' helyett 'máme' kell."}
        S._apply_review_draft(self._job(), res)
        self.assertEqual(self.store["7"]["review"]["status"], "rewriting")
        self.assertEqual(self.queued, [("write_draft", "7")])
        self.assertEqual(self.sent, [])

    def test_hard_rule_failure_is_never_overridden(self):
        self.probs = ["Saját szabály megsértve"]
        res = {"verdict": "approve", "notes": "Rendben van a levél, jóváhagyom."}
        S._apply_review_draft(self._job(), res)
        self.assertNotEqual(self.store["7"]["review"]["status"], "approved")   # a kemény szabályokat az Agy sem írhatja felül

    def test_mandatory_objection_with_failing_rules_is_not_approved(self):
        self.probs = ["Valami szabály elbukik"]
        res = {"verdict": "rewrite", "notes": "Vegyük ki a kiegészítőket.", "instruction": "Töröld a kiegészítőkre vonatkozó mondatot (príslušenstvo)."}
        S._apply_review_draft(self._job(), res)
        self.assertNotEqual(self.store["7"]["review"]["status"], "approved")




class TestRoles(unittest.TestCase):
    def test_zero_does_not_review_or_plan_the_mail(self):
        self.assertEqual(host.SHARED_TYPES, set())                   # Zero csak a tulajdonos üzeneteit viszi, az ellenőrzés és a tervezés az AGY-é
        for t in ("review_draft", "review_reply", "plan_draft", "plan_reply"):
            self.assertEqual(host._job_agent({"type": t}), "agy", t)
        self.assertEqual(host._job_agent({"type": "write_draft"}), "writer_sk")      # az írást a Levélíró végzi


if __name__ == "__main__":
    unittest.main()
