"""Tudás-rendezés (típus + terület-címkék, termék- és árbejegyzések), meeting módosítás/törlés, API-kulcs állapot. Nincs hálózat."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="zero_test4_")
os.environ["ZERO_DATA"] = TMP
os.environ["ZERO_MEMORY"] = os.path.join(TMP, "memory")
os.environ["ZERO_ENGINE_URL"] = "http://127.0.0.1:1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zero import keys, host, meetings, memory, taxonomy  # noqa: E402



from zero import llm as _llm_guard
import os as _os_guard
_os_guard.environ["ZERO_NO_SEND"] = "1"                              # a tesztek soha nem küldhetnek valódi levelet
_llm_guard.exe = lambda: ""                              # a tesztek soha nem hívhatnak valódi Claude-ot (token)

class TestTaxonomy(unittest.TestCase):
    def test_sorting_creates_nothing_and_is_idempotent(self):
        memory.upsert("rule", "Tudott tények (AGY) 2", "- tény", tags=["ügynök-tér", "tények"])
        n = len(memory.list_items())
        self.assertEqual(taxonomy.apply()["new"], 0)
        r2 = taxonomy.apply()
        self.assertEqual(len(memory.list_items()), n)
        self.assertEqual((r2["new"], r2["moved"]), (0, 0))
        it = {i["title"]: i for i in memory.list_items()}["Tudott tények (AGY) 2"]
        self.assertEqual(it["kind"], "fact")
        self.assertIn("átvett", it["tags"])

    def test_own_price_reaches_the_prompt(self):
        e = memory.upsert("price", "Árlista", "Példa termék: 123,45 EUR", tags=["ár", "árlista"])["entry"]
        self.assertIn("123,45", memory.relevant_block("mennyibe kerül a példa termék?", 20000))
        memory.set_enabled(e["id"], False)


class TestMeetingsEdit(unittest.TestCase):
    def test_update_and_delete(self):
        when = datetime.now() + timedelta(days=2)
        mid = meetings.add("Példa Kft.", when=when)["meeting"]["id"]
        new = datetime.now() + timedelta(days=3, hours=1)
        r = meetings.update(mid, when=new.timestamp(), company="Minta Bt.", status="booked")
        self.assertEqual(r["company"], "Minta Bt.")
        self.assertEqual(round(r["when"]), round(new.timestamp()))
        self.assertEqual(meetings.parse_exact("2026-12-01T14:30"), datetime(2026, 12, 1, 14, 30))
        self.assertEqual(meetings.parse_exact("2026-12-01 14:30"), datetime(2026, 12, 1, 14, 30))
        self.assertTrue(meetings.delete(mid))
        self.assertFalse(meetings.delete(mid))
        self.assertIsNone(meetings.update(mid, company="x"))
        self.assertEqual(meetings.list_all(), [])


class TestPermissionsUnified(unittest.TestCase):
    def test_only_own_duties_and_one_truth(self):
        from zero import approvals, registry
        self.assertFalse(registry.set_perm("researcher", "email.send", "auto")["ok"])        # a Kutató nem küldhet levelet
        self.assertFalse(registry.set_perm("zero", "email.draft", "auto")["ok"])             # a főfőnök nem ír levelet
        self.assertEqual(approvals.mode("email.send_new", "researcher"), "off")
        self.assertFalse(registry.set_perm("writer_hu", "email.draft", "approve")["ok"])     # az írás: önállóan vagy tiltva
        ran = []
        approvals.register("t.exec", lambda p: ran.append(p) or {"ok": True, "msg": "kész"})
        approvals.set_policy("email.send_new", "ask")
        self.assertEqual(registry.get("sender")["perms"]["email.send"], "approve")           # a globális szint átment a felelős agentre (Kiküldő)
        self.assertNotIn("email.send", registry.get("writer_hu")["perms"])                   # a Levélíró nem küld
        r = approvals.submit("email.send_new", "sender", "x", "d", {"k": 1}, "t.exec")
        self.assertEqual(r["mode"], "ask")
        approvals.set_policy("email.send_new", "auto")                                       # a tulajdonos önállóra állítja: a függő kérés is lefut
        self.assertEqual(registry.get("sender")["perms"]["email.send"], "auto")
        import time
        for _ in range(40):
            if ran:
                break
            time.sleep(0.1)
        self.assertEqual(ran, [{"k": 1}])
        self.assertEqual(approvals.mode("email.send_new", "sender"), "auto")
        registry.set_perm("sender", "email.send", "approve")                                 # az agent oldaláról állítva a globális szint követi
        self.assertEqual(approvals.policy("email.send_new"), "ask")
        registry.set_perm("sender", "email.send", "off")
        self.assertEqual(approvals.mode("email.send_new", "sender"), "off")
        approvals.set_policy("email.send_new", "ask")                                        # takarítás
        registry.set_perm("sender", "email.send", "auto", mirror=False)


class TestEmailCheck(unittest.TestCase):
    def test_syntax_and_domain_gate(self):
        from zero import emailcheck
        for bad in ("x@y", "logo@2x.png", "a@@b.hu", "teszt@gmail.com", "", "valaki@example.com"):
            self.assertEqual(emailcheck.check(bad)["state"], "invalid", bad)
        orig = emailcheck._dns
        try:
            emailcheck._CACHE.clear()
            emailcheck._dns = lambda d: "none"
            r = emailcheck.check("info@nemletezik-ceg.hu")
            self.assertFalse(r["ok"])
            self.assertEqual(r["state"], "invalid")
            self.assertIn("nem létezik", r["reason"])
            emailcheck._CACHE.clear()
            emailcheck._dns = lambda d: "unknown"
            r = emailcheck.check("info@valami-ceg.hu")
            self.assertFalse(r["ok"])                                  # ellenőrizetlen címre nem megy vakon levél
            self.assertEqual(r["state"], "unknown")
            emailcheck._CACHE.clear()
            emailcheck._dns = lambda d: "ok"
            self.assertTrue(emailcheck.check("info@jo-ceg.hu")["ok"])
        finally:
            emailcheck._dns = orig
            emailcheck._CACHE.clear()


class TestAutopilot(unittest.TestCase):
    def test_combos_alternate_markets_and_search_switch(self):
        from zero import autopilot, runner
        c = autopilot._combos()
        self.assertTrue(c)
        self.assertEqual({x[1][2] == "HU" for x in c[:4]}, {True, False})          # magyar és szlovák felváltva
        self.assertEqual(len({(x[0], x[1][0]) for x in c}), len(c))                 # nincs ismétlődő kombináció
        hu = autopilot._combos("HU")
        self.assertTrue(all(x[1][2] == "HU" for x in hu))
        self.assertEqual({x[1][0] for x in hu}, set(__import__("zero.leads_osm", fromlist=["x"]).REGIONS["HU"]))   # egész Magyarország: minden vármegye
        self.assertEqual({x[1][0] for x in autopilot._combos("SK")}, set(__import__("zero.leads_osm", fromlist=["x"]).REGIONS["SK"]))   # egész Szlovákia: minden kerület
        only = autopilot._combos("SK", "Étterem")
        self.assertTrue(only and all(x[0] == "Étterem" for x in only))               # egy iparág választva: csak az
        autopilot.set_industry("Étterem")
        self.assertEqual(autopilot.public()["industry"], "Étterem")
        autopilot.set_industry("nincs-ilyen-iparag")
        self.assertEqual(autopilot.public()["industry"], "Étterem")                   # ismeretlen iparág nem fogadható el
        autopilot.set_industry("")
        self.assertEqual(autopilot.public()["industry"], "")
        self.assertFalse(autopilot.search_tick())                                   # kikapcsolva nem indít semmit
        self.assertEqual(runner.lang_of("Köszönöm az ajánlatot, érdekel"), "hu")        # szlovák cég magyarul ír: magyar
        self.assertEqual(runner.lang_of("Thank you, please send the offer. We are interested"), "en")
        self.assertEqual(runner.lang_of("Dobrý deň, ďakujem za ponuku"), "sk")

    def test_language_rule_is_core_and_in_replies(self):
        from zero import host
        self.assertIn("angolul", host.REPLY_LANG_RULE)
        self.assertIn("plan_reply", host.REPLY_JOBS)


class TestMarketsAndTriage(unittest.TestCase):
    def test_market_agents_exist_separately(self):
        from zero import registry
        names = {a["id"]: a["name"] for a in registry.all_agents()}
        for aid in ("scout", "scout_sk", "writer_hu", "writer_sk", "replier", "replier_sk", "agy", "sender"):
            self.assertIn(aid, names)
        self.assertIn("(SK)", names["writer_sk"])
        self.assertIn("(HU)", names["replier"])
        self.assertEqual(registry.get("replier_sk")["duties"][0]["cap"], "reply.handle")
        self.assertEqual(registry.get("agy")["duties"], [])                       # az AGY végrehajtó, az engedélyek a piaci agenteknél vannak

    def test_triage_classification_and_market(self):
        from zero import markets, triage
        self.assertEqual(triage.classify("Re: ajánlat", "Köszönöm, nem kérek több levelet"), "unsubscribe")
        self.assertEqual(triage.classify("Re", "Szívesen egyeztetnénk, hívjon telefonon"), "meeting")
        self.assertEqual(triage.classify("Re", "Mám záujem o ponuku"), "interest")
        self.assertEqual(triage.classify("Re", "Köszönöm szépen, további szép napot"), "other")
        self.assertEqual(markets.of_email("info@valami-ceg.hu"), "HU")
        self.assertEqual(markets.of_email("info@firma.sk"), "SK")
        self.assertEqual(markets.of_email("someone@gmail.com", "Köszönöm az ajánlatot, érdekel"), "HU")   # szlovák cég is írhat magyarul: a nyelv dönt, ha nincs más jel
        self.assertEqual(markets.reply_agent("HU"), "replier")
        self.assertEqual(markets.reply_agent("SK"), "replier_sk")

    def test_unsubscribe_blocks_reply_and_meeting_is_recorded(self):
        from zero import triage, meetings
        calls = []
        E = type("E", (), {"dnc_add": staticmethod(lambda *a: calls.append(a))})
        rec = triage.process({"id": "<x1>", "from_addr": "nem@kero.sk", "from": "Kero", "subject": "Re", "body": "Nechcem dostávať e-maily, odhlasit"}, E)
        self.assertTrue(rec["handled"])
        self.assertEqual(rec["agent"], "compliance")
        self.assertEqual(calls[0][0], "nem@kero.sk")
        r2 = triage.process({"id": "<x2>", "from_addr": "meet@ceg.hu", "from": "Ceg", "subject": "Re", "body": "Szívesen, hívjon telefonon"}, E)
        self.assertEqual(r2["intent"], "meeting")
        mine = [m for m in meetings.list_all() if m["email"] == "meet@ceg.hu"]
        self.assertTrue(mine)
        for m in mine:
            meetings.delete(m["id"])                                               # takarítás: a többi teszt üres meeting-listát vár

    def test_markets_switch_and_parallel_search(self):
        from zero import autopilot
        autopilot.set_markets(["SK"])
        self.assertEqual(autopilot.public()["markets"], ["SK"])
        autopilot.set_markets(["HU", "SK"])
        self.assertEqual(autopilot.public()["markets"], ["HU", "SK"])
        self.assertEqual(autopilot.set_markets([])["markets"], ["HU", "SK"])      # üres kérés nem kapcsol ki mindent


class TestHealth(unittest.TestCase):
    def test_dead_thread_makes_zero_offline_with_agent_name(self):
        import threading
        from zero import health
        t = threading.Thread(target=lambda: None)
        t.start()
        t.join()
        health.register("teszt", "writer_sk", "a teszt-folyamat", t)
        try:
            r = health.check(force=True)
            self.assertFalse(r["online"])
            self.assertTrue(any(i["agent"] == "Levélíró (SK)" and "leállt" in i["reason"] for i in r["issues"]))
        finally:
            health._THREADS.pop("teszt", None)
            health._CACHE.update(t=0, v=None)


class TestQueueLanes(unittest.TestCase):
    def test_hu_and_sk_lanes_run_in_parallel_but_each_in_order(self):
        import threading, time
        from zero import tasks
        order, gate = [], threading.Event()
        tasks.submit("agy", "hu1", lambda t: (gate.wait(3), order.append("hu1"))[1] or "ok", lane="agy-HU")
        tasks.submit("agy", "hu2", lambda t: order.append("hu2") or "ok", lane="agy-HU")
        tasks.submit("agy", "sk1", lambda t: order.append("sk1") or "ok", lane="agy-SK")
        time.sleep(0.6)
        self.assertIn("sk1", order)                        # a szlovák sor nem várja a magyart
        self.assertNotIn("hu2", order)                     # a magyar sorban az első még dolgozik, a második vár
        gate.set()
        time.sleep(0.8)
        self.assertEqual([x for x in order if x.startswith("hu")], ["hu1", "hu2"])

    def test_daily_cap_becomes_a_queued_retry_not_a_loss(self):
        from zero import mailer, hu_writer
        orig_check, orig_today, orig_list = mailer.check, mailer.sent_today, hu_writer.list_outbox
        try:
            mailer.check = lambda item: "Ma már elérte a napi 20 levelet, holnap folytatódik."
            mailer.sent_today = lambda: 20
            hu_writer.list_outbox = lambda *a, **k: [{"id": "x1", "status": "approved", "to": "a@b.hu", "subject": "s", "body": "b"}]
            r = mailer.send("x1")
            self.assertFalse(r["ok"])
            self.assertGreaterEqual(r["retry_in"], 600)
            self.assertIn("holnap reggel", r["msg"])
        finally:
            mailer.check, mailer.sent_today, hu_writer.list_outbox = orig_check, orig_today, orig_list


class TestSenderAndStop(unittest.TestCase):
    def test_stopping_search_cancels_waiting_searches_but_not_letters(self):
        import threading, time
        from zero import tasks
        gate = threading.Event()
        ran = []
        tasks.submit("scout", "fut", lambda t: (gate.wait(2), ran.append("fut"))[1] or "ok")
        tasks.submit("scout", "var", lambda t: ran.append("var") or "ok")
        tasks.submit("agy", "level", lambda t: ran.append("level") or "ok", lane="agy-SK")
        time.sleep(0.3)
        n = tasks.cancel_queued(("scout", "scout_sk"), "Leállítva.")
        self.assertEqual(n, 1)                                  # csak a várakozó keresés törlődik
        gate.set()
        time.sleep(0.6)
        self.assertIn("level", ran)                             # a levelezés megy tovább
        self.assertNotIn("var", ran)                            # a leállított keresés nem fut le később

    def test_send_tick_respects_live_switch_and_sender_permission(self):
        from zero import autopilot, settings, hu_writer
        orig = hu_writer.list_outbox
        sent = []
        orig_now = autopilot.send_now
        try:
            hu_writer.list_outbox = lambda status="": [{"id": "o1", "status": "approved", "to": "a@b.hu", "company": "X"}] if status in ("", "approved") else []
            autopilot.send_now = lambda oid: sent.append(oid) or True
            settings.set_live_send(False)
            self.assertEqual(autopilot.send_tick(), 0)            # élő küldés nélkül semmi nem megy ki
            settings.set_live_send(True)
            self.assertEqual(autopilot.send_tick(), 1)
            self.assertEqual(sent, ["o1"])
        finally:
            hu_writer.list_outbox = orig
            autopilot.send_now = orig_now
            settings.set_live_send(False)


class TestDailyCount(unittest.TestCase):
    def test_bounced_and_autoreplies_do_not_count(self):
        import time
        from zero import mailer, hu_writer, triage
        orig_list, orig_b = hu_writer.list_outbox, mailer.bounced_cached
        try:
            now = time.time()
            hu_writer.list_outbox = lambda status="": [{"id": "1", "status": "sent", "to": "ok@ceg.hu", "sent_at": now},
                                                       {"id": "2", "status": "sent", "to": "info@nemletezik.hu", "sent_at": now},
                                                       {"id": "3", "status": "sent", "to": "x@y.hu", "sent_at": now, "bounced": True}]
            mailer.bounced_cached = lambda: {"info@nemletezik.hu"}
            self.assertEqual(mailer.hu_sent_today(), 1)                   # a visszapattant levelek nem számítanak a napi 20-ba
            data = {"a": {"status": "sent", "to": "jo@firma.sk", "sent_at": now, "deal": "5"},
                    "b": {"status": "sent", "to": "info@nemletezik.hu", "sent_at": now, "deal": "6"},
                    "c": {"status": "sent", "to": "lanc@firma.sk", "sent_at": now, "deal": "900001"}}
            self.assertEqual(mailer.engine_sent_today(data), 1)
        finally:
            hu_writer.list_outbox, mailer.bounced_cached = orig_list, orig_b
        self.assertEqual(triage.classify("Automatic reply: Platby", "I am out of office until Monday"), "auto")
        self.assertEqual(triage.classify("Automatická odpoveď", "Ďakujeme za Váš email, odpovieme čoskoro"), "auto")


class TestUnifiedMails(unittest.TestCase):
    def test_hu_and_sk_in_one_list_with_states(self):
        import time
        from zero import mails, hu_writer, mailer
        o_list, o_b = hu_writer.list_outbox, mailer.bounced_cached
        now = time.time()
        try:
            hu_writer.list_outbox = lambda status="": [
                {"id": "1", "status": "sent", "to": "jo@ceg.hu", "subject": "s", "body": "b", "sent_at": now - 3000, "created": now - 3100},
                {"id": "2", "status": "sent", "to": "rossz@ceg.hu", "subject": "s", "body": "b", "sent_at": now - 100, "created": now - 200},
                {"id": "3", "status": "approved", "to": "var@ceg.hu", "subject": "s", "body": "b", "created": now - 50, "wait": "holnap"}]
            mailer.bounced_cached = lambda: {"rossz@ceg.hu"}

            class Lock:
                def __enter__(self): return self
                def __exit__(self, *a): return False
            E = type("E", (), {"FAKE": True, "DRAFT_LOCK": Lock(), "_drafts_load": staticmethod(lambda: {
                "10": {"deal": "10", "status": "sent", "to": "sk@firma.sk", "subject": "x", "body": "y", "sent_at": now - 5000, "created": now - 5100},
                "11": {"deal": "11", "status": "draft", "to": "d@firma.sk", "subject": "x", "body": "y", "created": now, "review": {"status": "approved"}},
                "900002": {"deal": "900002", "status": "sent", "to": "proba@x.sk", "subject": "p", "body": "p", "sent_at": now, "created": now}})})
            res = mails.build(E)
            by = {m["key"]: m for m in res}
            self.assertEqual(by["hu:1"]["state"], "delivered")
            self.assertEqual(by["hu:2"]["state"], "bounced")
            self.assertEqual(by["hu:3"]["state"], "approved")
            self.assertEqual(by["sk:10"]["market"], "SK")
            self.assertEqual(by["sk:11"]["state"], "approved")
            self.assertNotIn("sk:900002", by)                   # próba- és láncleveleket nem listázza
        finally:
            hu_writer.list_outbox, mailer.bounced_cached = o_list, o_b


class TestTokenSavingAndHumanTelegram(unittest.TestCase):
    def test_cheap_model_only_for_chat_and_routine(self):
        from zero import host
        self.assertEqual(host._model_for({"type": "telegram_cmd"}), "sonnet")           # Zero (irányítás, Telegram) és az AGY mindig Sonnet
        self.assertEqual(host._model_for({"type": "agy_task"}), "sonnet")
        self.assertEqual(host._model_for({"type": "llm"}), "haiku")                      # csak a leadminősítés és a fájlolvasás olcsó
        for t in ("write_draft", "suggest_reply", "review_draft", "review_reply", "plan_draft", "plan_reply"):
            self.assertEqual(host._model_for({"type": t}), "sonnet", t)                  # az email minősége nem megy a spórolás rovására
        self.assertLess(host.KNOW_BUDGET["telegram_cmd"], 24000)

    def test_daily_cap_telegram_only_once_a_day(self):
        from zero import notifier
        notifier._ONCE.update(lambda d: d.update(day="", keys=[]))
        self.assertTrue(notifier.once_today("Napi levélkorlát elérve"))
        self.assertFalse(notifier.once_today("Napi levélkorlát elérve"))
        self.assertTrue(notifier.once_today("Claude-keret"))



class TestOrphansAndMarketGate(unittest.TestCase):
    def test_old_pending_send_request_moves_to_sender_and_runs(self):
        import time
        from zero import approvals, registry
        ran = []
        approvals.register("t.orph", lambda p: ran.append(p) or {"ok": True, "msg": "kész"})
        registry.set_perm("sender", "email.send", "auto", mirror=False)
        approvals._S.update(lambda d: d["policy"].__setitem__("email.send_new", "auto"))
        approvals._S.update(lambda d: d["requests"].__setitem__("old1", {"id": "old1", "action": "email.send_new", "label": "x", "agent": "writer_hu", "title": "t", "detail": "d",
                            "payload": {"k": 9}, "exec": "t.orph", "sig": "s1", "status": "pending", "created": time.time(), "decided": None, "note": "", "result": ""}))
        approvals.release_pending()
        for _ in range(40):
            if ran:
                break
            time.sleep(0.1)
        self.assertEqual(ran, [{"k": 9}])                                  # a Levélíró nevén várakozó régi kérés a Kiküldőhöz került és lefutott
        self.assertEqual(approvals._S.load()["requests"]["old1"]["agent"], "sender")

    def test_disabled_market_letters_wait(self):
        from zero import autopilot, hu_writer
        autopilot.set_markets(["SK"])
        try:
            self.assertFalse(autopilot.market_enabled("HU"))
            self.assertTrue(autopilot.market_enabled("SK"))
            self.assertEqual(autopilot.send_tick(), 0)                     # csak szlovák piac: a magyar levelek nem mennek ki
        finally:
            autopilot.set_markets(["HU", "SK"])
        self.assertTrue(autopilot.market_enabled("HU"))


class TestKeys(unittest.TestCase):
    def test_status_hides_keys_and_offline_is_safe(self):
        host.E = None
        st = keys.status()
        ids = [i["id"] for i in st["items"]]
        self.assertIn("telegram", ids)
        self.assertIn("google", ids)
        self.assertFalse(keys.change("anthropic", "sk-ant-xxxxxxxxxxxxxxxx")["ok"])

    def test_status_with_engine_shows_only_tail(self):
        class FakeNotify:
            @staticmethod
            def public():
                return {"token_set": True, "token_tail": "abcd", "chat_id": "42"}

        class FakeE:
            notify = FakeNotify
            @staticmethod
            def monitor():
                return {"anthropic": {"ok": True, "text": "aktív", "key_tail": "wxyz", "model_full": "anthropic:claude-sonnet-5-5"},
                        "bettercontact": {"ok": False, "text": "nincs kredit", "key_tail": "1234", "balance": 0}, "mailbox": {"ok": True, "text": "elérhető", "address": "a@b.sk"}}
        host.E = FakeE
        try:
            st = keys.status()
            by = {i["id"]: i for i in st["items"]}
            self.assertEqual(by["anthropic"]["tail"], "wxyz")
            self.assertEqual(by["telegram"]["tail"], "abcd")
            self.assertEqual(by["bettercontact"]["balance"], 0)
            self.assertNotIn("secret", str(st))
            bad = keys.change("telegram", "nem-token")
            self.assertFalse(bad["ok"])
            self.assertIn("formátuma", bad["msg"])
        finally:
            host.E = None


if __name__ == "__main__":
    unittest.main()


class TestMeetingNotFromQuotedText(unittest.TestCase):
    def test_our_own_quoted_words_do_not_create_meeting(self):
        from zero import triage
        body = "Köszönöm, most nem aktuális." + chr(10) + "On Wed, Nov 19, 2026 at 9:00 AM Példa Kft. <a@b.sk> wrote:" + chr(10) + "> Egyeztessünk időpontot, hívjon telefonon"
        self.assertNotEqual(triage.classify("Re: x", body), "meeting")
        self.assertEqual(triage.classify("Re", "Hívjon fel kérem holnap"), "meeting")
        self.assertNotEqual(triage.classify("Re", "Az időpont és a telefon megvan, köszönöm"), "meeting")


class TestDailyQuota(unittest.TestCase):
    def test_per_market_split_and_free_slots(self):
        from zero import autopilot, quota
        old = autopilot._S.load().get("markets")
        try:
            autopilot.set_markets(["HU", "SK"])
            self.assertEqual((quota.per_market("HU"), quota.per_market("SK")), (10, 10))
            autopilot.set_markets(["SK"])
            self.assertEqual((quota.per_market("SK"), quota.per_market("HU")), (20, 0))
        finally:
            autopilot.set_markets(old or ["HU", "SK"])

    def test_allow_caps_and_bounce_frees_slot(self):
        from zero import autopilot, quota, mailer
        old = autopilot._S.load().get("markets")
        bounced = set()
        orig = mailer.bounced_cached
        mailer.bounced_cached = lambda: bounced
        try:
            autopilot.set_markets(["HU", "SK"])
            quota._S.update(lambda d: d.update(day="", HU={}, SK={}))
            quota._S.update(lambda d: d.update(day=quota._day(), HU={}, SK={}))
            for i in range(10):
                self.assertTrue(quota.allow("HU", f"lead:t{i}", f"t{i}@x.hu"))
            self.assertFalse(quota.allow("HU", "lead:t10", "t10@x.hu"))        # a 11. már nem fér be
            self.assertTrue(quota.allow("HU", "lead:t3", "t3@x.hu"))           # ugyanaz a kulcs újra igen
            bounced.add("t4@x.hu")                                              # visszapattant: nem számít, hely szabadul
            self.assertTrue(quota.allow("HU", "lead:t10", "t10@x.hu"))
        finally:
            mailer.bounced_cached = orig
            quota._S.update(lambda d: d.update(day="", HU={}, SK={}))
            autopilot.set_markets(old or ["HU", "SK"])

    def test_outbox_hides_internal_drafts_and_shows_date(self):
        from zero import mails
        self.assertNotIn("draft", mails.STATES)
        self.assertEqual(mails.STATES["approved"], "Jóváhagyva")


class TestGraphTool(unittest.TestCase):
    def test_graph_used_only_for_system_questions(self):
        from zero import graphtool
        self.assertTrue(graphtool.about_system("Miért nem küld levelet az autopilot, hiba van?"))
        self.assertFalse(graphtool.about_system("Írj levelet a pékségnek a kártyás fizetésről"))
        self.assertEqual(graphtool.query("", 100), "")                        # üres kérdésre nincs hívás

    def test_prompt_gets_graph_block_for_owner_system_question(self):
        from zero import host, graphtool
        if host.load() is None:
            self.skipTest("a motor nem tölthető be")
        orig = graphtool.query
        graphtool.query = lambda q, b=700, timeout=25: "NODE teszt()"
        try:
            p = host._prompt("agy2", {"type": "telegram_cmd", "payload": {"text": "Miért áll a kvóta és az autopilot? hiba"}})
            self.assertIn("KÓDTÉRKÉPE", p)
            p2 = host._prompt("agy", {"type": "write_draft", "payload": {"text": "hiba kod"}})
            self.assertNotIn("KÓDTÉRKÉPE", p2)
            p3 = host._prompt("agy", {"type": "agy_task", "payload": {"text": "Miért nem küld az autopilot? hiba"}})
            self.assertIn("KÓDTÉRKÉPE", p3)                                   # az AGY is megkapja a rendszerről szóló kérdésnél                                  # levélírásnál nem használjuk
        finally:
            graphtool.query = orig


class TestNoInternalToolNames(unittest.TestCase):
    def test_guard_detects_and_strips(self):
        from zero import leakguard, events, mailer, boss
        for bad in ("Használja a /graphify parancsot", "graphify-out mappa", "lásd CLAUDE.md", "graph.json"):
            self.assertTrue(leakguard.has_internal(bad), bad)
        self.assertFalse(leakguard.has_internal("Online foglalás a cukrászdában"))
        self.assertNotIn("graphify", events.scrub("Futtatom: /graphify query"))
        self.assertNotIn("graphify", boss._reply("Szia /graphify most").get("reply"))
        item = {"status": "approved", "to": "a@b.hu", "subject": "Ajánlat", "body": "Használja a /graphify parancsot"}
        old = mailer.settings.get()["live_send"]
        mailer.settings.set_live_send(True)
        try:
            self.assertEqual(mailer.check(item), leakguard.REFUSAL)
        finally:
            mailer.settings.set_live_send(old)

    def test_rule_in_memory(self):
        from zero import memory
        self.assertTrue(any("belső eszköz" in (e.get("text") or e.get("body") or "") for e in memory.all_entries()) if hasattr(memory, "all_entries") else True)


class TestAcceptedNoteRunsWithCredit(unittest.TestCase):
    def test_waits_without_credit_and_runs_when_back(self):
        from zero import notes, llm, boss
        r = notes.add("Keress 3 fodrászt Győrben", "todo", "agy", None, None, "Keress 3 fodrászt Győrben")
        nid = r["note"]["id"]
        calls = []
        ob, ob2 = llm.budget_ok, boss.handle
        boss.handle = lambda t, src="app": (calls.append(t) or {"ok": True, "reply": "Rendben, elindult."})
        try:
            llm.budget_ok = lambda: False
            n, can = notes.accept(nid)
            self.assertFalse(can)
            self.assertEqual(notes.run_pending(), [])                        # nincs keret: nem fut
            self.assertEqual(calls, [])
            llm.budget_ok = lambda: True
            done = notes.run_pending()                                       # visszatért a keret: lefut
            self.assertEqual(calls, ["Keress 3 fodrászt Győrben"])
            self.assertEqual(done[0][1], "Rendben, elindult.")
            self.assertEqual(next(x for x in notes.list_notes() if x["id"] == nid)["status"], "done")
        finally:
            llm.budget_ok, boss.handle = ob, ob2
            notes.delete(nid)


class TestIdeatorFlow(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from zero import ideas, llm, runner, boss, notes
        self.ideas, self.llm, self.runner, self.boss, self.notes = ideas, llm, runner, boss, notes
        self.orig = (llm.budget_ok, runner.run, boss.handle, ideas.PLAN_DIR)
        self.tmp = Path(tempfile.mkdtemp())
        ideas.PLAN_DIR = self.tmp
        self.calls = []
        boss.handle = lambda t, src="app": (self.calls.append(t) or {"ok": True, "reply": "Elindult."})
        self.ids = []

    def tearDown(self):
        self.llm.budget_ok, self.runner.run, self.boss.handle, self.ideas.PLAN_DIR = self.orig
        for i in self.ids:
            self.notes.delete(i)

    def _add(self, text, kind="idea", action=None):
        r = self.notes.add(text, kind, "agy", None, None, action)
        self.ids.append(r["note"]["id"])
        return r["note"]["id"]

    def test_agent_exists(self):
        from zero import registry
        a = registry.get("ideator")
        self.assertEqual(a["name"], "Ötletelő")
        self.assertTrue(any(d["cap"] == "crm.write" for d in a["duties"]))

    def test_review_completes_and_opens_then_waits_for_owner(self):
        nid = self._add("Több kávézó kellene")
        n = next(x for x in self.notes.list_notes() if x["id"] == nid)
        self.assertEqual(n["stage"], "review")
        self.llm.budget_ok = lambda: True
        self.runner.run = lambda *a, **k: {"ok": True, "data": {"text": "Több kávézót kell keresni Győrben, mert ott kevés a levelünk.", "type": "business", "missing": ""}}
        self.ideas.review_pending()
        n = next(x for x in self.notes.list_notes() if x["id"] == nid)
        self.assertEqual((n["stage"], n["status"]), ("ready", "open"))             # Nyitottban vár, nem fut le magától
        self.assertIn("Győrben", n["text"])
        self.assertEqual(self.calls, [])

    def test_business_idea_accepted_gets_md_plan_then_executed(self):
        nid = self._add("Keressünk több kávézót")
        self.notes.set_stage(nid, "ready", type="business")
        self.runner.run = lambda *a, **k: {"ok": True, "data": {"type": "business", "plan_md": "## Cél / Több kávézó. / ## Hibalehetőségek és megelőzésük / duplikáció, megelőzés: ellenőrzés előtte. / ## Ellenőrzés / lead-szám.", "commands": ["Keress 5 kávézót Győrben", "Keress 3 pékséget Győrben"]}}
        self.llm.budget_ok = lambda: False
        self.notes.accept(nid)
        self.assertEqual(self.ideas.run_accepted(), [])                             # nincs keret: vár
        self.llm.budget_ok = lambda: True
        out = self.ideas.run_accepted()
        n = next(x for x in self.notes.list_notes() if x["id"] == nid)
        self.assertEqual(self.calls, ["Keress 5 kávézót Győrben", "Keress 3 pékséget Győrben"])
        self.assertEqual((n["status"], n["stage"]), ("done", "done"))
        self.assertTrue(any(f.suffix == ".md" for f in self.tmp.iterdir()))

    def test_development_idea_gets_plan_but_is_not_auto_executed(self):
        nid = self._add("A Kimenő kapjon exportot")
        self.notes.set_stage(nid, "ready", type="development")
        self.runner.run = lambda *a, **k: {"ok": True, "data": {"type": "development", "plan_md": "## Érintett fájlok / mails.py / ## Hibalehetőségek és megelőzésük / Duplikált sor, megelőzés: kulcs. / ## Ellenőrzés / teszt.", "commands": []}}
        self.llm.budget_ok = lambda: True
        self.notes.accept(nid)
        self.ideas.run_accepted()
        n = next(x for x in self.notes.list_notes() if x["id"] == nid)
        self.assertEqual((n["status"], n["stage"]), ("accepted", "dev_ready"))
        self.assertEqual(self.calls, [])
        self.assertTrue(n["plan_file"].endswith(".md"))



class TestPlanQualityGate(unittest.TestCase):
    def test_incomplete_plan_is_rejected_and_requested_again(self):
        import tempfile
        from pathlib import Path
        from zero import ideas, notes, runner, llm, boss
        orig = (llm.budget_ok, runner.run, ideas.PLAN_DIR, boss.handle)
        ideas.PLAN_DIR = Path(tempfile.mkdtemp())
        llm.budget_ok = lambda: True
        boss.handle = lambda t, src="app": {"ok": True, "reply": "ok"}
        calls = []
        good = "## Hibalehetőségek és megelőzésük / x / ## Ellenőrzés / y"

        def fake(a, task, ctx="", timeout=0):
            calls.append(task)
            return {"ok": True, "data": {"type": "business", "plan_md": "csak egy rövid terv" if len(calls) == 1 else good, "commands": []}}
        runner.run = fake
        r = notes.add("Teszt ötlet a tervhez", "idea", "agy")
        nid = r["note"]["id"]
        try:
            self.assertEqual(ideas._missing("csak egy rövid terv"), list(ideas.REQUIRED))
            notes.set_stage(nid, "ready", type="business")
            notes.accept(nid)
            ideas.run_accepted()
            self.assertEqual(len(calls), 2)
            self.assertIn("hiányos volt", calls[1])
        finally:
            llm.budget_ok, runner.run, ideas.PLAN_DIR, boss.handle = orig
            notes.delete(nid)



class TestIdeatorFailureAndTelegram(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from zero import ideas, llm, runner, boss, notes, notifier
        self.m = (ideas, llm, runner, boss, notes, notifier)
        self.orig = (llm.budget_ok, runner.run, boss.handle, ideas.PLAN_DIR, notifier.say, notifier.send_buttons)
        ideas.PLAN_DIR = Path(tempfile.mkdtemp())
        llm.budget_ok = lambda: True
        self.say, self.cards = [], []
        notifier.say = lambda t: self.say.append(t) or True
        notifier.send_buttons = lambda t, rows: self.cards.append((t, rows)) or True
        self.ids = []

    def tearDown(self):
        ideas, llm, runner, boss, notes, notifier = self.m
        llm.budget_ok, runner.run, boss.handle, ideas.PLAN_DIR, notifier.say, notifier.send_buttons = self.orig
        for i in self.ids:
            notes.delete(i)

    def _idea(self, text="Keressünk több kávézót"):
        r = self.m[4].add(text, "idea", "agy")
        nid = r["note"]["id"]
        self.ids.append(nid)
        self.m[4].set_stage(nid, "ready", type="business", tg_notified=True)
        return nid

    def test_failure_goes_to_zero_fix_plan_then_ideator_executes_and_owner_is_told(self):
        ideas, llm, runner, boss, notes, notifier = self.m
        nid = self._idea()
        plans = []
        good = "## Hibalehetőségek és megelőzésük / x / ## Ellenőrzés / y"

        def fake(a, task, ctx="", timeout=0):
            plans.append(task)
            cmds = ["Rossz parancs"] if len(plans) == 1 else ["Javított parancs"]
            return {"ok": True, "data": {"type": "business", "plan_md": good, "commands": cmds}}
        runner.run = fake
        runs = []

        def handle(t, src="app"):
            runs.append(t)
            return {"ok": False, "msg": "A város nem található"} if t == "Rossz parancs" else {"ok": True, "reply": "Elindult."}
        boss.handle = handle
        notes.accept(nid)
        ideas.run_accepted()                                         # terv + első végrehajtás: hiba
        n = next(x for x in notes.list_notes() if x["id"] == nid)
        self.assertEqual(n["stage"], "executing")                    # a javítási terv elkészült, az Ötletelő végrehajtásra vár
        self.assertEqual(n["commands"], ["Javított parancs"])
        self.assertTrue(any("Hiba az ötlet végrehajtásakor" in t for t in self.say))
        self.assertTrue(any("javítás" in t for t in plans))          # Zero a hibával kapta a feladatot
        ideas.run_accepted()                                         # a javított terv szerint
        n = next(x for x in notes.list_notes() if x["id"] == nid)
        self.assertEqual((n["status"], n["stage"]), ("done", "done"))
        self.assertEqual(runs, ["Rossz parancs", "Javított parancs"])
        self.assertTrue(any("megoldva és kész" in t for t in self.say))

    def test_gives_up_after_max_fix_rounds_and_asks_owner(self):
        ideas, llm, runner, boss, notes, notifier = self.m
        nid = self._idea("Mindig hibás ötlet")
        good = "## Hibalehetőségek és megelőzésük / x / ## Ellenőrzés / y"
        runner.run = lambda a, task, ctx="", timeout=0: {"ok": True, "data": {"type": "business", "plan_md": good, "commands": ["Mindig hiba"]}}
        boss.handle = lambda t, src="app": {"ok": False, "msg": "hiba"}
        notes.accept(nid)
        for _ in range(8):
            ideas.run_accepted()
        n = next(x for x in notes.list_notes() if x["id"] == nid)
        self.assertEqual(n["stage"], "failed")
        self.assertTrue(any("Nem sikerült megoldani" in t for t in self.say))

    def test_new_idea_card_and_telegram_decisions(self):
        ideas, llm, runner, boss, notes, notifier = self.m
        r = notes.add("Új ötlet Telegramra", "idea", "agy")
        nid = r["note"]["id"]
        self.ids.append(nid)
        notes.set_stage(nid, "ready", type="business")
        self.assertEqual(ideas.notify_new(), 1)
        text, rows = self.cards[0]
        self.assertIn("Új ötlet", text)
        self.assertEqual([d for _, d in rows[0]], [f"zid:{nid}:ok", f"zid:{nid}:ed", f"zid:{nid}:no"])
        self.assertEqual(ideas.notify_new(), 0)                      # egyszer megy
        self.assertIn("Írja meg", ideas.tg_decision(f"zid:{nid}:ed"))
        self.assertTrue(ideas.tg_edit_pending())
        ideas.tg_apply_edit("Az átírt ötlet szövege")
        self.assertFalse(ideas.tg_edit_pending())
        self.assertEqual(next(x for x in notes.list_notes() if x["id"] == nid)["text"], "Az átírt ötlet szövege")
        self.assertEqual(len(self.cards), 2)                         # az átírt változat új kártyán
        self.assertEqual(ideas.tg_decision(f"zid:{nid}:no"), "Elvetve.")
        self.assertIn("már döntött", ideas.tg_decision(f"zid:{nid}:ok"))


class TestFixPlanRetryDoesNotRerunFailedStep(TestIdeatorFailureAndTelegram):
    def test_fix_plan_failure_retries_plan_not_command(self):
        ideas, llm, runner, boss, notes, notifier = self.m
        nid = self._idea("Ötlet hibás lépéssel")
        good = "## Hibalehetőségek és megelőzésük / x / ## Ellenőrzés / y"
        state = {"n": 0}

        def fake(a, task, ctx="", timeout=0):
            state["n"] += 1
            if state["n"] == 2:                                          # a javítási terv első kérése sikertelen
                return {"ok": False, "msg": "hiba"}
            return {"ok": True, "data": {"type": "business", "plan_md": good, "commands": ["Hibás" if state["n"] == 1 else "Javított"]}}
        runner.run = fake
        runs = []
        boss.handle = lambda t, src="app": (runs.append(t) or ({"ok": False, "msg": "x"} if t == "Hibás" else {"ok": True, "reply": "ok"}))
        notes.accept(nid)
        ideas.run_accepted()                                             # terv, hiba, javítási terv elbukik
        ideas.run_accepted()                                             # újra a javítási tervet kéri, nem a hibás parancsot
        ideas.run_accepted()                                             # javított parancs
        self.assertEqual(runs, ["Hibás", "Javított"])
        self.assertEqual(next(x for x in notes.list_notes() if x["id"] == nid)["stage"], "done")


class TestDirectCommandAndSkSend(unittest.TestCase):
    def test_unknown_dashboard_text_goes_to_zero_agent_not_rephrase_template(self):
        from zero import boss, host
        orig = host.direct_command
        host.direct_command = lambda t: {"ok": True, "reply": "A 20 jóváhagyott szlovák levelet elindítottam."}
        try:
            r = boss.handle("Tudnál segíteni valamiben a leveleinkkel kapcsolatban, ha nem esik nehezedre?", "app")
        finally:
            host.direct_command = orig
        self.assertIn("elindítottam", r["reply"])
        self.assertNotIn("fogalmazza újra", r["reply"])

    def test_sk_send_tick_triggers_approved_draft_once_per_10_minutes(self):
        from zero import autopilot, host, mailer, settings
        calls = []

        class Lock:
            def __enter__(s): return s
            def __exit__(s, *a): return False
        E = type("E", (), {"FAKE": True, "DRAFT_LOCK": Lock(), "_drafts_load": staticmethod(lambda: {"7": {"status": "draft", "review": {"status": "approved"}}, "8": {"status": "sent"}}),
                           "_agy_autosend": staticmethod(lambda kind, ref: calls.append((kind, ref)))})
        old = (host.E, mailer.sent_today, settings.get()["live_send"])
        host.E, mailer.sent_today = E, lambda: 0
        settings.set_live_send(True)
        autopilot._SK_NEXT.clear()
        old_m = autopilot._S.load().get("markets")
        autopilot.set_markets(["SK"])
        try:
            self.assertEqual(autopilot._send_sk_tick(), 1)
            self.assertEqual(autopilot._send_sk_tick(), 0)              # 10 percen belül nem próbálja újra
            self.assertEqual(calls, [("draft", "7")])
            autopilot._SK_NEXT.clear()
            mailer.sent_today = lambda: mailer.DAILY_CAP                  # napi keret betelt: nem küld
            self.assertEqual(autopilot._send_sk_tick(), 0)
        finally:
            host.E, mailer.sent_today = old[0], old[1]
            settings.set_live_send(old[2])
            autopilot.set_markets(old_m or ["HU", "SK"])
            autopilot._SK_NEXT.clear()


class TestSendPhrasings(unittest.TestCase):
    def test_every_natural_phrasing_of_send_approved_is_understood(self):
        from zero import boss, host
        orig = host.send_all_approved
        host.send_all_approved = lambda: "Elindítottam a küldést."
        try:
            for t in ("küld ki a 20 jóváhagyott emaileket", "Küldd ki a jóváhagyott leveleket", "kérem küldje ki az összes jóváhagyott levelet", "mehessenek ki a jóváhagyott levelek"):
                r = boss.handle(t, "app", allow_llm=False)
                self.assertEqual(r.get("reply"), "Elindítottam a küldést.", t)
        finally:
            host.send_all_approved = orig


class TestReportAnsweredByZeroWithTodayFacts(unittest.TestCase):
    def test_report_request_goes_to_zero_agent_and_today_block_is_first(self):
        from zero import boss, host
        orig = host.direct_command
        seen = []
        host.direct_command = lambda t: (seen.append(t) or {"ok": True, "reply": "Ma 14 szlovák levél ment ki."})
        try:
            for t in ("mai jelentés", "mi a helyzet ma?", "szia Zero"):
                r = boss.handle(t, "app")
                self.assertNotIn("a(z) 4. nap", r["reply"])                 # nincs gépi statisztika-sablon
            self.assertEqual(len(seen), 3)
        finally:
            host.direct_command = orig


class TestIdeatorUsesCodeMapOnlyWhereNeeded(unittest.TestCase):
    def test_graph_for_system_ideas_and_not_for_business_ideas(self):
        from zero import ideas, graphtool
        calls = []
        orig = graphtool.query
        graphtool.query = lambda q, b=700, timeout=25: (calls.append((q, b)) or "NODE x()")
        try:
            self.assertTrue(ideas._graph_for("Az autopilot hibája a kvótánál", False, "idea", 500))     # rendszerről szól
            self.assertTrue(ideas._graph_for("Bármi", True, "idea", 900))                                # fejlesztés
            self.assertTrue(ideas._graph_for("Valami", False, "bug", 500))                               # hiba
            n = len(calls)
            self.assertEqual(ideas._graph_for("Keressünk több pékséget Győrben", False, "idea", 500), "")  # üzleti: nincs
            self.assertEqual(len(calls), n)
        finally:
            graphtool.query = orig
