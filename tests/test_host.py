"""A beágyazott motor segédfüggvényei: tudás-átvétel, feladat-formátum kinyerése, kép-útvonal védelem. Nincs Claude-hívás, nincs hálózat."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test3_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import config, host, legacy, memory  # noqa: E402



from zero import llm as _llm_guard
import os as _os_guard
_os_guard.environ["ZERO_NO_SEND"] = "1"                              # a tesztek soha nem küldhetnek valódi levelet
_llm_guard.exe = lambda: ""                              # a tesztek soha nem hívhatnak valódi Claude-ot (token)

class TestLegacy(unittest.TestCase):
    def test_sections(self):
        s = legacy._sections("# Cím\nbevezető szöveg itt\n\n## Első rész\nszöveg egy\n\n## Második rész.\nszöveg kettő\n")
        self.assertEqual([h for h, _ in s], ["Bevezető", "Első rész", "Második rész"])

    def test_chunks(self):
        ch = legacy._chunks("\n".join(["sor " * 20] * 200), 1000)
        self.assertTrue(all(len(c) <= 1100 for c in ch))
        self.assertGreater(len(ch), 3)

    def test_import_is_idempotent(self):
        if not (config.ENGINE_DIR / "agy_tudas.md").exists():
            self.skipTest("nincs Ügynök-tér mappa")
        n1 = legacy.import_all(True, {"tudott_tenyek": ["egy tény, amely elég hosszú a bejegyzéshez", "másik tény, szintén elég hosszú"]})
        n2 = legacy.import_all(True, {"tudott_tenyek": ["egy tény, amely elég hosszú a bejegyzéshez", "másik tény, szintén elég hosszú"]})
        self.assertGreater(n1, 0)
        self.assertEqual(n2, 0)
        self.assertTrue(legacy.imported())
        self.assertTrue(any(i["title"].startswith("Tudott tények") for i in memory.list_items()))


class TestHost(unittest.TestCase):
    def test_format_for_known_types(self):
        if not (config.ENGINE_DIR / "AGY_MUNKAUTASITAS.md").exists():
            self.skipTest("nincs Ügynök-tér mappa")
        for t in ("plan_draft", "review_draft", "telegram_cmd", "agy_task", "plan_reply"):
            self.assertGreater(len(host._format_for(t)), 40, t)
        self.assertEqual(host._format_for("nincs_ilyen"), "")

    def test_images_stay_inside_project(self):
        root = config.ENGINE_DIR.parent
        inside = root / "agent_ter" / "server.py"
        got = host._images({"kepek": ["agent_ter/server.py", "../../../Windows/win.ini", "nincs/ilyen.png"]})
        self.assertEqual([Path(p).name for p in got], ["server.py"] if inside.exists() else [])

    def test_telegram_direct_commands_need_no_claude(self):
        from zero import boss
        for chat in ("Mi a helyzet?", "Szia", "Mit tudsz?"):          # beszélgetés: nincs sablonválasz, Claude válaszol emberien (olcsó modellel)
            self.assertTrue(boss.handle(chat, "telegram", allow_llm=False)["unknown"], chat)
        self.assertFalse(boss.handle("Mi a helyzet?", "app", allow_llm=False).get("unknown"))      # a dashboardon a gyors összefoglaló marad
        u = boss.handle("blabla teljesen értelmetlen mondat Gyuri", "telegram", allow_llm=False)
        self.assertTrue(u["unknown"])                       # beszélgetés: a Zero-sávra (Claude) megy
        self.assertEqual(boss.handle("Mi vár engedélyre?", "telegram", allow_llm=False)["agent"], "zero")

    def test_display_only_replies_go_to_conversation(self):
        from zero import boss
        r = boss.handle("Mutasd a magyar leadeket", "telegram", allow_llm=False)
        self.assertTrue(r["ui_only"])                        # Telegramon nem "Megmutatom": a beszélgetés válaszol tartalommal
        self.assertNotIn("ui_only", boss.handle("Mi a helyzet?", "telegram", allow_llm=False))

    def test_persona_is_one_human_assistant(self):
        host.E = type("X", (), {"LANES": {"agy2": {"role": "régi"}, "agy": {"role": "régi"}}})
        try:
            role = host._role("agy2")
        finally:
            host.E = None
        self.assertIn("Te Zero vagy", role)
        self.assertIn("nincs emoji", role)
        self.assertIn("megírtam", role)                      # egyes szám első személy, nem "átadtam az AGY-nak"

    def test_long_instruction_is_not_a_direct_command(self):
        sent, queued = [], []

        class FakeE:
            notify = type("N", (), {"reply_text": staticmethod(lambda t: sent.append(t))})
            _tg_pending_edit = staticmethod(lambda: None)
            _telegram_handler = staticmethod(lambda text, uid, images=None: queued.append(text))
        host.E = FakeE
        orig = host.llm.budget_ok
        host.llm.budget_ok = lambda: True
        try:
            long = ("Ird a valasz emailt amiket fogaz irni de Fontos mindig az ugyfel megszolitasa alapjan fogalmazd a valaszokat es a valaszt emailt ez nem sablon! "
                    "Mindig mas legyen a megszolitas. Emberiesen!")
            host._tg_handler(long, 1)
            self.assertEqual(sent, [])                       # nem a gyors, sablonos úton ment
            self.assertEqual(queued, [long])                 # hanem a beszélgetéshez (Claude), ahol értelmezik
            sent.clear()
            queued.clear()
            host._tg_handler("Küldd ki a jóváhagyott leveleket", 2)
        finally:
            host.E = None
            host.llm.budget_ok = orig

    def test_banned_sentences_with_commas_and_relevant_memory(self):
        e = memory.upsert("rule", "Tiltott meeting-mondatok", "tiltott: Rád sa s Vami stretnem, najprv online; Termín stretnutia dohodnem osobne ja", tags=["levél", "tiltás"])["entry"]
        bp = memory.banned_phrases()
        self.assertIn("Rád sa s Vami stretnem, najprv online", bp)
        self.assertIn("Termín stretnutia dohodnem osobne ja", bp)
        blk = memory.relevant_block("hogyan válaszoljunk meeting kérésre a levélben", 700)
        self.assertIn("Tiltott meeting-mondatok", blk)
        memory.set_enabled(e["id"], False)

    def test_learned_fact_goes_to_memory(self):
        host._remember_fact({"fact": {"q": "válaszlevelek megszólítása", "a": "Minden válasz megszólítása az ügyfélhez igazodik, nem sablon."}})
        self.assertTrue(any(i["title"].startswith("Tanulság: válaszlevelek") for i in memory.list_items("fact")))      # az AI tanul (tény), szabályt magától nem hoz létre
        self.assertFalse(any(i["title"].startswith("A tulajdonos szabálya: válaszlevelek") for i in memory.list_items("rule")))
        host._remember_fact({"fact": None})
        host._remember_fact("nem dict")

    def test_button_parsing(self):
        calls = []
        host.E = type("X", (), {"_mail_button_text": staticmethod(lambda d: calls.append(d) or "régi")})
        try:
            self.assertEqual(host._tg_button("valami:masik"), "régi")
            self.assertEqual(host._tg_button("zap:nincsilyen:no"), "Elutasítva.")
            self.assertTrue(host._tg_button("zap:nincsilyen:ok").startswith("Nem sikerült"))
        finally:
            host.E = None

    def test_claude_cap_adjustable(self):
        from zero import engine, llm, settings
        self.assertEqual(settings.claude_stop(), 99.5)
        self.assertFalse(settings.set_claude_stop(10)["ok"])
        self.assertFalse(settings.set_claude_stop("sok")["ok"])
        orig = engine.summary
        try:
            engine.summary = lambda: {"claude": {"d7": 98}}
            self.assertTrue(llm.budget_ok())                     # 98% alatt a bot szabadon dolgozik
            engine.summary = lambda: {"claude": {"d7": 99.7}}
            self.assertFalse(llm.budget_ok())                    # 99,5% fölött megáll és szól
            settings.set_claude_stop(100)
            engine.summary = lambda: {"claude": {"d7": 99.7}}
            self.assertTrue(llm.budget_ok())
        finally:
            engine.summary = orig
            settings.set_claude_stop(99.5)

    def test_run_actions_dispatch_and_limits(self):
        log = []

        class FakeE:
            @staticmethod
            def cel_add(web, email, name, company, note, send=True, confirm=False):
                log.append(("cel", web, email, send, confirm))
                return {"ok": True, "msg": "felvettem"}

            @staticmethod
            def dnc_add(*a):
                log.append(("dnc", a[0]))

            @staticmethod
            def send_reply(rid, body, confirm, **k):
                log.append(("reply", rid, confirm))
                return {"ok": True, "msg": "ütemezve"}

            @staticmethod
            def replies_list():
                return {"items": [{"id": "<m1>", "kind": "reply", "from_addr": "a@b.hu", "at": 5}]}

            @staticmethod
            def reply_delete(rid, d):
                log.append(("del", rid))
        host.E = FakeE
        try:
            out = host.run_actions([{"action": "cel_add", "web": "pelda.sk", "email": "info@pelda.sk"}, {"action": "dnc_add", "email": "x@y.sk"},
                                    {"action": "reply_send", "id": "<m1>", "body": "Szia"}, {"action": "reply_delete", "id": "<m2>"}, {"action": "nincs"}, "hibás elem"])
            self.assertEqual(len(out), 5)
            self.assertIn(("cel", "pelda.sk", "info@pelda.sk", True, True), log)
            self.assertIn(("reply", "<m1>", True), log)
            FakeE.replies_list = staticmethod(lambda: {"items": [{"id": "<régi>", "kind": "reply", "from_addr": "valaki@pelda.hu", "at": 1}, {"id": "<új>", "kind": "reply", "from_addr": "valaki@pelda.hu", "at": 9}]})
            log.clear()
            o2 = host.run_actions([{"action": "reply_send", "addr": "Valaki@Pelda.hu", "body": "Jó napot"}, {"action": "reply_send", "id": "<nincs>", "addr": "senki@x.hu", "body": "x"}])
            self.assertIn(("reply", "<új>", True), log)                       # a feladó címe alapján a legfrissebb levél
            self.assertIn("nem találtam", o2[1])
            self.assertIn("Ismeretlen művelet", out[-1])
            self.assertEqual(len(host.run_actions([{"action": "dnc_add", "email": f"{i}@y.sk"} for i in range(20)])), 6)   # legfeljebb 6 művelet egy feladatból
        finally:
            host.E = None
        self.assertEqual(host.ACTION_JOBS, {"telegram_cmd", "agy_task"})        # a levélíró/ellenőr feladatok (külső szöveg) nem kérhetnek műveletet

    def test_port_busy_false_for_unused(self):
        self.assertFalse(host.port_busy(1))


if __name__ == "__main__":
    unittest.main()
