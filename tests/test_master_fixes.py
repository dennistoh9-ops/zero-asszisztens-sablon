"""Master-prompt javítások regressziós tesztjei (AGY megszólítás, feladat-állapot, szivárgás-kapu). Hálózat, Claude és küldés nélkül."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test_master_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"
os.environ["ZERO_NO_SEND"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import llm, mailer, registry, tasks  # noqa: E402

llm.exe = lambda: ""


class TestAgyAddress(unittest.TestCase):
    def test_agy_resolves_to_agy_only(self):
        a, rest = registry.resolve("AGY, nézd át a leveleket")
        self.assertEqual(a["id"], "agy")
        self.assertEqual(rest, "nézd át a leveleket")

    def test_no_two_agents_share_an_address(self):
        seen = {}
        for a in registry.all_agents():
            for n in [a["name"]] + list(a.get("aliases") or []):
                k = registry.norm(n)
                self.assertNotIn(k, seen, f"{n}: {a['id']} és {seen.get(k)} is ezt a nevet használja")
                seen[k] = a["id"]


class TestTaskOutcome(unittest.TestCase):
    def _run(self, fn):
        tid = tasks.submit("sender", "teszt", fn, sync=True)
        return tasks.get(tid)

    def test_plain_text_is_done(self):
        self.assertEqual(self._run(lambda t: "Elküldve.")["status"], "done")

    def test_failure_is_not_done(self):
        r = self._run(lambda t: tasks.Outcome("Nem ment el.", "failed"))
        self.assertEqual(r["status"], "failed")
        self.assertEqual(r["progress"], 0)

    def test_waiting_is_not_done(self):
        self.assertEqual(self._run(lambda t: tasks.Outcome("Vár.", "waiting"))["status"], "waiting")

    def test_unknown_state_cannot_fake_other_status(self):
        self.assertEqual(self._run(lambda t: tasks.Outcome("x", "bogus"))["status"], "done")


class TestLeakFirst(unittest.TestCase):
    def test_leak_blocks_before_other_gates(self):
        from zero import leakguard
        item = {"status": "draft", "to": "rossz", "subject": "Ajánlat", "body": "lásd CLAUDE.md"}
        self.assertEqual(mailer.check(item), leakguard.REFUSAL)


class TestRecoverSending(unittest.TestCase):
    def test_interrupted_send_becomes_unsure_not_resent(self):
        from zero import hu_writer
        rec = hu_writer.save_draft({"id": "L1", "email": "x@example.com", "name": "Teszt Kft."}, "Tárgy", "Szöveg")
        hu_writer.set_status(rec["id"], "sending")
        self.assertEqual(mailer.recover_sending(), 1)
        self.assertEqual(next(x for x in hu_writer.list_outbox() if x["id"] == rec["id"])["status"], "unsure")
        self.assertEqual(mailer.recover_sending(), 0)


class TestQuestionsAndReplies(unittest.TestCase):
    def test_memory_question_listed_answered_and_learned(self):
        from zero import memory, questions
        r = memory.upsert("question", "Mennyi a szállítás ára?", "Nem tudom, mit írjak.", author="zero")
        qid = "m:" + r["entry"]["id"]
        self.assertIn(qid, [q["id"] for q in questions.list_open()])
        self.assertTrue(questions.answer(qid, "Ingyenes")["ok"])
        self.assertNotIn(qid, [q["id"] for q in questions.list_open()])
        self.assertTrue(any(i["kind"] == "decision" and "Ingyenes" in i["body"] for i in memory.list_items()))   # a válasz tartós tudás

    def test_dismiss_removes_question(self):
        from zero import memory, questions
        r = memory.upsert("question", "Elvetendő kérdés?", "x", author="zero")
        qid = "m:" + r["entry"]["id"]
        questions.dismiss(qid)
        self.assertNotIn(qid, [q["id"] for q in questions.list_open()])

    def test_idea_reply_goes_back_to_review(self):
        from zero import notes
        n = notes.add("Teszt ötlet a próbához", "idea", "zero")["note"]
        notes.set_stage(n["id"], "ready")
        out = notes.reply(n["id"], "Mennyibe kerülne ez?")
        self.assertEqual(out["stage"], "review")
        self.assertTrue(out["reply_pending"])
        self.assertEqual(out["replies"][-1]["by"], "owner")
        z = notes.reply(n["id"], "Ingyenes.", by="zero")
        self.assertTrue(z["reply_pending"])                      # Zero válasza nem indít újabb átnézést, de nem is törli a függőt
        self.assertEqual(z["replies"][-1]["by"], "zero")

    def test_ai_learning_is_a_fact_never_a_rule(self):
        from zero import host, memory
        host._remember_fact({"fact": {"q": "Tesztkérdés a tanuláshoz", "a": "Teszt válasz"}})
        its = [i for i in memory.list_items() if "Tesztkérdés a tanuláshoz" in i["title"]]
        self.assertTrue(its)
        self.assertTrue(all(i["kind"] == "fact" for i in its))


class TestRulesOnlyByOwner(unittest.TestCase):
    def test_ai_cannot_create_rule(self):
        from zero import memory
        for author in ("zero", "agy", "ideator"):
            r = memory.upsert("rule", "AI által kitalált szabály " + author, "Ezt az AI találta ki.", author=author)
            self.assertFalse(r["ok"], author)
        self.assertFalse(any("AI által kitalált" in i["title"] for i in memory.list_items()))

    def test_owner_manual_rule_works_and_ai_can_still_learn_facts(self):
        from zero import memory
        self.assertTrue(memory.upsert("rule", "Kézi szabály a tulajdonostól", "Ezt a tulajdonos írta.", author="owner")["ok"])
        self.assertTrue(memory.upsert("fact", "Tanulság az AI-tól", "Hibából tanult.", author="zero")["ok"])

    def test_system_seed_still_works(self):
        from zero import memory
        self.assertTrue(memory.upsert("rule", "Alap szabály a telepítéshez", "Rendszer-alap, nem AI találta ki.", author="zero", system=True)["ok"])

    def test_owner_command_creates_rule_inflected_forms(self):
        from zero import boss, memory
        for i, cmd in enumerate(("Hozz létre szabályt: Soha ne említsd a versenytársak neveit levélben.",
                                 "Rögzítsd szabályt: Hétvégén nem küldünk ajánlatot a pékeknek ma.",
                                 "Legyen szabály: A tárgysorban nincs felkiáltójel soha.")):
            r = boss.handle(cmd, allow_llm=False)
            self.assertTrue(r["ok"], cmd)
        titles = [x["title"] for x in memory.list_items("rule")]
        self.assertTrue(any("versenytársak" in t for t in titles))
        self.assertTrue(any("felkiáltójel" in t for t in titles))

    def test_no_rule_without_command_phrase(self):
        from zero import boss, memory
        before = len(memory.list_items("rule"))
        boss.handle("Mit gondolsz, milyen szabály lenne jó a levelekhez?", allow_llm=False)
        self.assertEqual(len(memory.list_items("rule")), before)


class TestTelegramReserve(unittest.TestCase):
    def test_background_jobs_wait_when_five_hour_window_is_high(self):
        from zero import host
        host._H5.update(at=__import__("time").time(), high=True)
        try:
            self.assertFalse(host._job_allowed({"type": "write_draft", "payload": {}}))
            self.assertFalse(host._job_allowed({"type": "review_draft", "payload": {}}))
        finally:
            host._H5.update(at=0.0, high=False)


if __name__ == "__main__":
    unittest.main()
