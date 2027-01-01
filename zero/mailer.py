"""Levélküldés Zero magyar leveleihez. A szlovák leveleket az Ügynök-tér (AGY) küldi, ez csak a magyarokat.

Védelmek (a motoréval azonos szellemű): élő küldés kapcsoló (alapból KI), csak jóváhagyott levél, érvényes cím, tiltólista és már megkeresettek
(a motor listái alapján), ugyanarra a címre kétszer nem, közös napi korlát (a motor mai küldései + a Zero magyar küldései), két küldés között szünet,
leiratkozás sor a levél alján. Hiba esetén a levél jóváhagyott marad, és érthető üzenet jön.
"""
import re
import smtplib
import sqlite3
import ssl
import threading
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from . import config, engine, events, hu_writer, pipeline, settings

DAILY_CAP = 20
MIN_GAP = 45                                          # két levél között legalább ennyi mp (a szlovák motorral azonos tempó)
_LOCK = threading.Lock()
_LAST = [0.0]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _cfg():
    db = config.ENGINE_DIR.parent / "data" / "db.sqlite3"
    conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        r = conn.execute("SELECT smtp_host, smtp_port, imap_host, imap_port, mailbox_address, mailbox_password, signature, operator_name FROM openoutreach_config_siteconfig LIMIT 1").fetchone()
        return dict(r) if r else {}
    finally:
        conn.close()


_BOUNCES = {"t": 0, "v": set(), "busy": False}


def next_send_label():
    """A következő küldési nap: a napi keret elérése után holnap 8:00 (pl. 2026. 11. 22. 8:00)."""
    return (datetime.now() + timedelta(days=1)).strftime("%Y. %m. %d.") + " 8:00"


def bounced_cached():
    """A visszapattant címek (5 percenként frissül, háttérben, hogy a küldést ne lassítsa)."""
    if time.time() - _BOUNCES["t"] > 300 and not _BOUNCES["busy"]:
        _BOUNCES["busy"] = True

        def refresh():
            try:
                _BOUNCES["v"] = scan_bounces()
                _BOUNCES["t"] = time.time()
            finally:
                _BOUNCES["busy"] = False
        threading.Thread(target=refresh, daemon=True).start()
    return _BOUNCES["v"]


def _t0():
    return time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))


def hu_sent_today():
    bad = bounced_cached()
    return sum(1 for x in hu_writer.list_outbox("sent") if x.get("sent_at", 0) >= _t0() and not x.get("bounced") and str(x.get("to", "")).lower() not in bad)


def engine_sent_today(data):
    """A szlovák (motor) levelek ma, a visszapattantak és a lánc-levelek nélkül. data: a motor tervezetei."""
    bad = bounced_cached()
    t0 = _t0()
    n = 0
    for x in data.values():
        try:
            chain = int(x.get("deal") or 0) >= 900000
        except (TypeError, ValueError):
            chain = False
        if x.get("status") == "sent" and not chain and x.get("sent_at", 0) >= t0 and str(x.get("to", "")).lower() not in bad:
            n += 1
    return n


def sent_today():
    """A postafiókból ma kiment levelek (magyar + szlovák együtt, a tulajdonos napi 20-as korlátjához). A visszapattant levél nem számít."""
    sk = 0
    try:
        from . import host
        if host.E is not None:
            with host.E.DRAFT_LOCK:
                data = host.E._drafts_load()
            sk = engine_sent_today(data)
        else:
            sk = int(engine.summary().get("kuldve_ma") or 0)
    except Exception:
        pass
    return hu_sent_today() + sk


def send_invite(to, subject, body, ics_builder):
    """Naptár-meghívó emailben (.ics melléklet). ics_builder(organizer_email) -> az .ics szövege. Vissza: {"ok", "msg"}. Csak jóváhagyott foglalásnál hívjuk."""
    if not EMAIL_RE.match(to or ""):
        return {"ok": False, "msg": "A meghívó címzettjének email címe hibás."}
    known, blocked = engine.known_contacts()
    if to.lower() in blocked or to.lower().split("@")[-1] in blocked:
        return {"ok": False, "msg": "Ez a cím a tiltólistán van, nem küldök meghívót."}
    try:
        cfg = _cfg()
    except sqlite3.Error:
        return {"ok": False, "msg": "A postafiók beállításai nem olvashatók."}
    if not (cfg.get("mailbox_address") and cfg.get("mailbox_password")):
        return {"ok": False, "msg": "Nincs beállított postafiók."}
    try:
        msg = EmailMessage()
        msg["From"] = formataddr((cfg.get("operator_name") or "", cfg["mailbox_address"]))
        msg["To"] = to
        msg["Subject"] = re.sub(r"\s+", " ", subject)
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=cfg["mailbox_address"].split("@")[-1])
        sig = (cfg.get("signature") or "").strip()
        msg.set_content(body + (("\n\n-- \n" + sig) if sig else ""))
        msg.add_attachment(ics_builder(cfg["mailbox_address"]).encode("utf-8"), maintype="text", subtype="calendar", filename="meghivo.ics", params={"method": "REQUEST"})
        host, port = cfg.get("smtp_host") or "smtp.gmail.com", int(cfg.get("smtp_port") or 465)
        ctx = ssl.create_default_context()
        s = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx) if port == 465 else smtplib.SMTP(host, port, timeout=30)
        try:
            if port != 465:
                s.starttls(context=ctx)
            s.login(cfg["mailbox_address"], cfg["mailbox_password"])
            s.send_message(msg)
        finally:
            try:
                s.quit()
            except Exception:
                pass
    except (smtplib.SMTPException, OSError) as exc:
        return {"ok": False, "msg": "A meghívót nem sikerült elküldeni: " + str(exc)[:120]}
    return {"ok": True, "msg": "A meghívó elment."}


def check(item):
    """Küldhető-e? Vissza: "" ha igen, különben az ok."""
    from . import leakguard
    if leakguard.has_internal(item.get("subject"), item.get("body")):
        return leakguard.REFUSAL                                    # a belső eszköznév elleni védelem minden más kapu előtt fut
    if not settings.get()["live_send"]:
        return "Az élő küldés ki van kapcsolva (a dashboardon kapcsolható be)."
    if item["status"] != "approved":
        return "A levelet előbb jóvá kell hagyni."
    to = (item.get("to") or "").lower()
    if not EMAIL_RE.match(to):
        return "A címzett email cím hibás."
    known, blocked = engine.known_contacts()
    dom = to.split("@")[-1]
    if to in blocked or dom in blocked:
        return "Ez a cím vagy cég a tiltólistán van."
    if any(x.get("to", "").lower() == to and x["status"] == "sent" for x in hu_writer.list_outbox()):
        return "Erre a címre már küldtünk levelet."
    from . import emailcheck
    chk = emailcheck.check(to)
    if not chk["ok"]:
        return "Nem küldöm el: " + chk["reason"] + "."
    if sent_today() >= DAILY_CAP:
        return f"Ma már elérte a napi {DAILY_CAP} levelet, holnap folytatódik (ez védi a postafiók hírnevét)."
    return ""


def _save_sent_copy(cfg, msg):
    """A kiküldött levél másolata a postafiók Sent mappájába (mint a szlovák leveleknél). Vissza: sikerült-e. Hiba esetén a küldés érvényes marad."""
    import imaplib
    try:
        m = imaplib.IMAP4_SSL(cfg.get("imap_host") or "imap.gmail.com", int(cfg.get("imap_port") or 993), timeout=20)
        try:
            m.login(cfg["mailbox_address"], cfg["mailbox_password"])
            typ, _ = m.append("Sent", "\\Seen", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
            return typ == "OK"
        finally:
            try:
                m.logout()
            except Exception:
                pass
    except Exception:
        return False


def backfill_sent_copies():
    """Azok a magyar levelek, amelyek másolata még nincs a postafiók Elküldött mappájában (pl. a korai levelek), pótlólag bekerülnek, az eredeti küldési idővel."""
    import imaplib
    todo = [x for x in hu_writer.list_outbox("sent") if not x.get("sent_copy")]
    if not todo:
        return 0
    try:
        cfg = _cfg()
        m = imaplib.IMAP4_SSL(cfg.get("imap_host") or "imap.gmail.com", int(cfg.get("imap_port") or 993), timeout=25)
    except Exception:
        return 0
    n = 0
    try:
        m.login(cfg["mailbox_address"], cfg["mailbox_password"])
        for it in todo:
            when = it.get("sent_at") or time.time()
            msg = EmailMessage()
            msg["From"] = formataddr((cfg.get("operator_name") or "", cfg["mailbox_address"]))
            msg["To"] = it["to"]
            msg["Subject"] = it["subject"].replace("\n", " ")
            msg["Date"] = formatdate(when, localtime=True)
            msg["Message-ID"] = it.get("message_id") or make_msgid(domain=cfg["mailbox_address"].split("@")[-1])
            sig = (cfg.get("signature") or "").strip()
            msg.set_content(it["body"] + (("\n\n-- \n" + sig) if sig else "") + "\n\nHa nem szeretne több levelet kapni tőlünk, kérem, válaszoljon erre a levélre egy szóval: Leiratkozás.")
            typ, _ = m.append("Sent", "\\Seen", imaplib.Time2Internaldate(when), msg.as_bytes())
            if typ == "OK":
                hu_writer.set_status(it["id"], "sent", sent_copy=True)
                n += 1
    except Exception:
        pass
    finally:
        try:
            m.logout()
        except Exception:
            pass
    return n


def scan_bounces(days=5):
    """Visszapattanó levelek keresése a postafiók INBOX, Spam és Trash mappájában (a felhasználó áthelyezhette). Vissza: a hibás címzettek halmaza (kisbetűs címek)."""
    import imaplib
    import datetime
    em = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
    out = set()
    try:
        cfg = _cfg()
        mine = (cfg.get("mailbox_address") or "").lower()
        m = imaplib.IMAP4_SSL(cfg.get("imap_host") or "imap.gmail.com", int(cfg.get("imap_port") or 993), timeout=25)
        try:
            m.login(cfg["mailbox_address"], cfg["mailbox_password"])
            since = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
            for box in ("INBOX", "Spam", "Trash"):
                try:
                    if m.select(box, readonly=True)[0] != "OK":
                        continue
                    typ, ids = m.search(None, f'(SINCE {since} OR FROM "mailer-daemon" FROM "postmaster")')
                except Exception:
                    continue
                for i in (ids[0].split() if ids and ids[0] else [])[-60:]:
                    typ, d = m.fetch(i, "(BODY.PEEK[TEXT])")
                    txt = d[0][1].decode("utf-8", "ignore") if d and d[0] and isinstance(d[0], tuple) else ""
                    if re.search(r"automatic reply|auto.?reply|out of office|automatická odpoveď|automatikus válasz|szabadság|dovolenk|nem vagyok elérhető", txt, re.I) and not re.search(r"undeliver|could not be delivered|user unknown|nosuchuser|550 ", txt, re.I):
                        continue                                             # automatikus válasz: nem hiba, várunk az igazi válaszra
                    if re.search(r"undeliver|delivery.{0,20}(fail|status)|nem sikerült|kézbesítése nem|could not be delivered|550|nosuchuser|user unknown", txt, re.I):
                        out |= {a.lower() for a in em.findall(txt[:6000])} - {mine}
        finally:
            try:
                m.logout()
            except Exception:
                pass
    except Exception:
        pass
    return out


def send(oid):
    """Egy jóváhagyott levél kiküldése. Vissza: {"ok", "msg"}."""
    item = next((x for x in hu_writer.list_outbox() if x["id"] == oid), None)
    if not item:
        return {"ok": False, "msg": "Nincs ilyen levél."}
    with _LOCK:
        why = check(item)
        if why and sent_today() >= DAILY_CAP and "napi" in why:
            tomorrow = time.mktime(time.localtime()[:3] + (8, 0, 0, 0, 0, -1)) + 86400            # holnap 8:00 (a postafiók hírnevét védő napi korlát után)
            hu_writer.set_status(oid, "approved", wait="Jóváhagyva, elküldés: " + next_send_label())
            return {"ok": False, "retry_in": int(max(600, tomorrow - time.time())), "msg": f"Ma már elérte a napi {DAILY_CAP} levelet. A levél sorban vár, holnap reggel magától kimegy."}
        if why:
            return {"ok": False, "msg": why}
        wait = MIN_GAP - (time.time() - _LAST[0])
        if wait > 0 and _LAST[0]:
            return {"ok": False, "retry_in": int(wait) + 2, "msg": f"A Kiküldő {int(wait) + 2} mp múlva küldi (két levél között rövid szünet védi a postafiókot)."}
        try:
            cfg = _cfg()
        except sqlite3.Error:
            return {"ok": False, "msg": "A postafiók beállításai nem olvashatók."}
        if not (cfg.get("mailbox_address") and cfg.get("mailbox_password")):
            return {"ok": False, "msg": "Nincs beállított postafiók."}
        hu_writer.set_status(oid, "sending")
        try:
            msg = EmailMessage()
            msg["From"] = formataddr((cfg.get("operator_name") or "", cfg["mailbox_address"]))
            msg["To"] = item["to"]
            msg["Subject"] = item["subject"].replace("\n", " ")
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid(domain=cfg["mailbox_address"].split("@")[-1])
            msg["List-Unsubscribe"] = f"<mailto:{cfg['mailbox_address']}?subject=Leiratkozas>"
            sig = (cfg.get("signature") or "").strip()
            msg.set_content(item["body"] + (("\n\n-- \n" + sig) if sig else "") + "\n\nHa nem szeretne több levelet kapni tőlünk, kérem, válaszoljon erre a levélre egy szóval: Leiratkozás.")
            host, port = cfg.get("smtp_host") or "smtp.gmail.com", int(cfg.get("smtp_port") or 465)
            ctx = ssl.create_default_context()
            s = smtplib.SMTP_SSL(host, port, timeout=30, context=ctx) if port == 465 else smtplib.SMTP(host, port, timeout=30)
            try:
                if port != 465:
                    s.starttls(context=ctx)
                s.login(cfg["mailbox_address"], cfg["mailbox_password"])
                refused = s.send_message(msg)                                      # üres szótár: a szerver minden címzettet elfogadott
                if refused:
                    raise smtplib.SMTPRecipientsRefused(refused)
            finally:
                try:
                    s.quit()
                except Exception:
                    pass
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, ConnectionRefusedError) as exc:
            hu_writer.set_status(oid, "approved", error=str(exc)[:160])          # biztosan nem ment el
            return {"ok": False, "msg": "Nem sikerült elküldeni: " + str(exc)[:120]}
        except Exception as exc:
            hu_writer.set_status(oid, "unsure", error=str(exc)[:160])            # lehet, hogy elment: magunktól nem küldjük újra
            return {"ok": False, "msg": "Nem biztos, hogy elment, ezért nem küldöm újra: " + str(exc)[:120]}
        _LAST[0] = time.time()
        copy_saved = _save_sent_copy(cfg, msg)
        hu_writer.set_status(oid, "sending", wait="")
        hu_writer.set_status(oid, "sent", sent_at=time.time(), smtp_accepted=True, sent_copy=copy_saved, message_id=str(msg["Message-ID"]))
        if item.get("lead_id"):
            pipeline.update(item["lead_id"], status="contacted")
        events.emit("mail", f"Elküldtem: {item.get('company') or item['to']}.", agent="sender")
        return {"ok": True, "msg": "Elküldve."}


def recover_sending():
    """Újraindítás után a "Küldés alatt" félbemaradt levelek: nem tudjuk, átvette-e a szerver, ezért NEM küldjük újra vakon, hanem "nem biztos, hogy elment" jelölést kapnak. Vissza: hány levél."""
    n = 0
    for it in hu_writer.list_outbox("sending"):
        hu_writer.set_status(it["id"], "unsure", error="Megszakadt küldés közben (újraindítás): ellenőrizze a Sent mappát, vakon nem küldöm újra.")
        n += 1
    return n
