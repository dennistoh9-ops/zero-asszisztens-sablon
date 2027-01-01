"""Zero tesztek, 2. rész: memória, engedélyek, jegyzetek, naptár, értesítő. Hálózat és Claude nélkül, izolált mappákkal."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test2_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import approvals, cal, hu_rules, memory, notes, notifier, registry  # noqa: E402

CALLS = []


def _reset(grants=False):
    def fn(d):
        d["requests"].clear()
        d["policy"].clear()
        if grants:
            d["grants"].clear()
    approvals._S.update(fn)

approvals.register("test.exec", lambda p: (CALLS.append(p) or {"ok": True, "msg": "kész"}))
approvals.register("test.fail", lambda p: {"ok": False, "msg": "nem ment"})



from zero import llm as _llm_guard
import os as _os_guard
_os_guard.environ["ZERO_NO_SEND"] = "1"                              # a tesztek soha nem küldhetnek valódi levelet
_llm_guard.exe = lambda: ""                              # a tesztek soha nem hívhatnak valódi Claude-ot (token)

class TestMemory(unittest.TestCase):
    def test_seed_and_mirror(self):
        items = memory.list_items()
        self.assertFalse({"Cégadatok", "Minden hidegemailben szerepel", "Tiltott tartalom a levelekben"} & {i["title"] for i in items})     # üres sablon
        self.assertTrue(any(i["kind"] == "question" and i["status"] == "open" for i in items))
        self.assertTrue((memory.MIRROR / "MEMORY.md").exists())

    def test_edit_history_conflict(self):
        r = memory.upsert("rule", "Próba szabály", "tiltott: nagyonrossz", tags=["Teszt", " levél "])
        self.assertTrue(r["ok"])
        e = r["entry"]
        self.assertEqual(e["tags"], ["teszt", "levél"])
        r2 = memory.upsert("rule", "Próba szabály", "tiltott: nagyonrossz, másikrossz", tags=["teszt"], id=e["id"], base_version=e["version"])
        self.assertTrue(r2["ok"])
        self.assertEqual(len(memory.history(e["id"])), 1)
        r3 = memory.upsert("rule", "Próba szabály", "régi alapon", id=e["id"], base_version=e["version"])
        self.assertFalse(r3["ok"])
        self.assertTrue(r3["conflict"])
        self.assertFalse(memory.upsert("rule", "x", "y")["ok"])
        self.assertFalse(memory.upsert("nincs", "Cím", "x")["ok"])

    def test_banned_phrases_and_toggle(self):
        e = memory.upsert("rule", "Tiltás teszt", "tiltott: zebrapajzs, kutyaütő", tags=["teszt"])["entry"]
        self.assertIn("zebrapajzs", memory.banned_phrases())
        pr = hu_rules.problems("Tárgy a szalonról", "Tisztelt Uram! zebrapajzs")
        self.assertTrue(any("zebrapajzs" in p for p in pr))
        memory.set_enabled(e["id"], False)
        self.assertNotIn("zebrapajzs", memory.banned_phrases())

    def test_style_changes_rules(self):
        st = memory.list_items("style")[0]
        memory.upsert("style", st["title"], st["body"], tags=st["tags"], data={"greetings": ["Tiszteletem"], "cta_word": "Igen"}, id=st["id"])
        self.assertEqual(memory.style()["greetings"], ["Tiszteletem"])
        pr = hu_rules.problems("Gyorsabb fizetés a szalonban", "Tisztelt Uram! Rövid.")
        self.assertTrue(any("Tiszteletem" in p for p in pr))
        memory.upsert("style", st["title"], st["body"], tags=st["tags"], data={"greetings": ["Tisztelt", "Jó napot kívánok"], "cta_word": "Érdekel"}, id=st["id"])

    def test_answer_question(self):
        q = [i for i in memory.list_items("question") if i["status"] == "open"][0]
        self.assertTrue(memory.answer_question(q["id"], "30 perc, hétköznap")["ok"])
        self.assertEqual(memory.get(q["id"])["status"], "answered")
        self.assertTrue(any(i["kind"] == "decision" and "30 perc" in i["body"] for i in memory.list_items("decision")))
        self.assertFalse(memory.answer_question(q["id"], "")["ok"])

    def test_archive_and_filter(self):
        e = memory.upsert("playbook", "Archiválandó", "x" * 10, tags=["arch"])["entry"]
        memory.archive(e["id"])
        self.assertFalse(any(i["id"] == e["id"] for i in memory.list_items()))
        self.assertTrue(any(i["id"] == e["id"] for i in memory.list_items(archived=True)))


class TestApprovals(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        _reset(grants=True)
        approvals.ACTIONS.setdefault("test.act", ("Teszt művelet", None))

    def test_ask_then_approve(self):
        r = approvals.submit("test.act", "scout", "Teszt kérés", "részlet", {"a": 1}, "test.exec")
        self.assertEqual(r["mode"], "ask")
        self.assertEqual(CALLS, [])
        again = approvals.submit("test.act", "scout", "Teszt kérés", "részlet", {"a": 1}, "test.exec")
        self.assertEqual(again["request"]["id"], r["request"]["id"])
        self.assertEqual(approvals.pending_count(), 1)
        self.assertTrue(approvals.approve(r["request"]["id"])["ok"])
        self.assertEqual(CALLS, [{"a": 1}])
        self.assertFalse(approvals.approve(r["request"]["id"])["ok"])

    def test_deny_saves_reason_to_memory(self):
        r = approvals.submit("test.act", "scout", "Elutasítandó", "d", {"b": 2}, "test.exec")
        approvals.deny(r["request"]["id"], "túl korai")
        self.assertEqual(CALLS, [])
        self.assertTrue(any("túl korai" in i["body"] for i in memory.list_items("decision")))

    def test_policy_levels(self):
        approvals._S.update(lambda d: d["policy"].__setitem__("test.act", "off"))
        self.assertFalse(approvals.submit("test.act", "scout", "x", "d", {"c": 3}, "test.exec")["ok"])
        approvals._S.update(lambda d: d["policy"].__setitem__("test.act", "auto"))
        r = approvals.submit("test.act", "scout", "auto", "d", {"c": 4}, "test.exec")
        self.assertTrue(r["ok"])
        self.assertEqual(CALLS, [{"c": 4}])
        self.assertFalse(approvals.set_policy("phone.call", "auto")["ok"])
        self.assertFalse(approvals.set_policy("nincs", "ask")["ok"])
        self.assertFalse(approvals.set_policy("lead.search", "mindent")["ok"])

    def test_grants(self):
        registry.set_perm("sender", "email.send", "approve", mirror=False)
        self.assertEqual(approvals.mode("email.send_new", "sender"), "ask")
        g = approvals.grant("email.send_new", "sender", hours=1)
        self.assertTrue(g["ok"])
        self.assertEqual(approvals.mode("email.send_new", "sender"), "auto")
        self.assertEqual(approvals.mode("email.send_new", "scout"), "off")       # a Felderítőnek nincs levélküldési engedélye
        self.assertEqual(approvals.mode("email.send_new", "writer_hu"), "off")   # a Levélíró ír, a küldés a Kiküldőé
        self.assertEqual(approvals.mode("email.send_new", "zero"), "off")        # a főfőnök nem küld levelet
        self.assertFalse(approvals.grant("email.send_new", "writer_hu", hours=1)["ok"])
        self.assertFalse(approvals.grant("email.send_new", None, hours=1)["ok"])  # mindenkinek nem adható
        approvals.revoke(g["grant"]["id"])
        self.assertEqual(approvals.mode("email.send_new", "sender"), "ask")
        self.assertFalse(approvals.grant("email.send_new", None, hours=-5)["ok"])
        self.assertFalse(approvals.grant("phone.call")["ok"])
        registry.set_perm("sender", "email.send", "auto", mirror=False)

    def test_agent_perm_only_tightens(self):
        approvals._S.update(lambda d: d["policy"].__setitem__("email.send_new", "auto"))
        registry.set_perm("sender", "email.send", "off", mirror=False)
        self.assertEqual(approvals.mode("email.send_new", "sender"), "off")
        registry.set_perm("sender", "email.send", "approve", mirror=False)
        self.assertEqual(approvals.mode("email.send_new", "sender"), "ask")
        registry.set_perm("sender", "email.send", "auto", mirror=False)
        approvals._S.update(lambda d: d["policy"].__setitem__("email.send_new", "ask"))

    def test_failed_executor(self):
        approvals._S.update(lambda d: d["policy"].__setitem__("test.act", "auto"))
        r = approvals.submit("test.act", "scout", "hibás", "d", {"d": 5}, "test.fail")
        self.assertFalse(r["ok"])
        self.assertEqual(approvals.list_requests("failed")[0]["result"], "nem ment")


class TestNotes(unittest.TestCase):
    def test_dedupe_and_dismiss(self):
        r1 = notes.add("Ez egy ötlet a teszthez", "idea", author="growth", key="t:1")
        self.assertFalse(r1.get("duplicate"))
        self.assertTrue(notes.add("Ez egy ötlet a teszthez", "idea", author="growth", key="t:1")["duplicate"])
        notes.update(r1["note"]["id"], status="dismissed")
        self.assertTrue(notes.add("Ez egy ötlet a teszthez", "idea", author="growth", key="t:1")["duplicate"])
        self.assertFalse(notes.add("ab")["ok"])

    def test_own_note_edit_pin(self):
        n = notes.add("Saját jegyzet szövege", "own")["note"]
        notes.update(n["id"], text="Módosított szöveg", pinned=True, color="rose")
        got = [x for x in notes.list_notes() if x["id"] == n["id"]][0]
        self.assertEqual((got["text"], got["pinned"], got["color"]), ("Módosított szöveg", True, "rose"))

    def test_sentinel_flags_offline_engine(self):
        notes.scan()
        self.assertTrue(any("nem érhető el" in x["text"] for x in notes.list_notes()))


class TestCalendar(unittest.TestCase):
    def test_validation(self):
        self.assertFalse(cal.save_client("x", "y")["ok"])
        self.assertTrue(cal.save_client("abc.apps.googleusercontent.com", "titok-hosszu-1234")["ok"])
        self.assertTrue(cal.auth_url().startswith("https://accounts.google.com/"))
        self.assertFalse(cal.save_defaults(5, "09:00", "17:00")["ok"])
        self.assertFalse(cal.save_defaults(30, "18:00", "09:00")["ok"])
        self.assertFalse(cal.save_defaults(30, "9:00", "17:00")["ok"])
        self.assertTrue(cal.save_defaults(45, "08:30", "16:30")["ok"])
        self.assertTrue(cal.save_defaults(30, "09:00", "17:00")["ok"])
        self.assertNotIn("titok-hosszu", str(cal.public()))

    def test_state_wrong(self):
        ok, msg = cal.finish_auth("kod", "rossz-state")
        self.assertFalse(ok)

    def test_hours_and_slots(self):
        self.assertTrue(cal.within_hours(datetime(2026, 11, 18, 10, 0)))
        self.assertFalse(cal.within_hours(datetime(2026, 11, 21, 10, 0)))
        self.assertFalse(cal.within_hours(datetime(2026, 11, 18, 18, 0)))
        slots = cal.free_slots(n=3)
        self.assertEqual(len(slots), 3)
        self.assertTrue(all(cal.within_hours(s) for s in slots))

    def test_book_without_google_and_email(self):
        when = (datetime.now() + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
        r = cal.book({"company": "Próba Kft", "when": when.timestamp()})
        self.assertTrue(r["ok"])
        self.assertIn("Zero naptárába", r["msg"])
        self.assertFalse(cal.book({"company": "X", "when": (datetime.now() - timedelta(days=1)).timestamp()})["ok"])
        self.assertFalse(cal.book({"company": "X"})["ok"])

    def test_booking_goes_through_approval(self):
        _reset(grants=True)
        when = (datetime.now() + timedelta(days=4)).replace(hour=14, minute=0, second=0, microsecond=0)
        r = cal.request_booking("Jóváhagyandó Kft", when)
        self.assertEqual(r["mode"], "ask")
        self.assertTrue(approvals.approve(r["request"]["id"])["ok"])


class TestNotifier(unittest.TestCase):
    def test_not_configured(self):
        from zero import config
        config.ENGINE_DIR = Path(TMP)
        self.assertFalse(notifier.public()["configured"])
        self.assertFalse(notifier.send("approval", "teszt"))
        self.assertFalse(notifier.test()["ok"])
        notifier.configure(events_map={"approval": False})
        self.assertFalse(notifier.public()["events"]["approval"])
        notifier.configure(events_map={"approval": True})


if __name__ == "__main__":
    unittest.main()
