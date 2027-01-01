"""Értesítés a tulajdonosnak a fontos eseményekről (Telegram), és a fontos részek naplózása.

Mindig ír a fontos.log fájlba (időbélyeggel). Ha a Telegram be van állítva (ertesites.json: bot token + chat id), onnan üzenetet is küld.
Stdlib, a hálózati hívás háttérszálon fut, hiba esetén csendben marad (az értesítés sosem akaszthatja meg a rendszert).
"""
import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETTINGS = HERE / "ertesites.json"
LOG = HERE / "fontos.log"
_LOCK = threading.Lock()
_RECENT = {}


def load():
    try:
        d = json.loads(SETTINGS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"enabled": bool(d.get("enabled")), "token": str(d.get("token") or ""), "chat_id": str(d.get("chat_id") or "")}


def save(enabled, token, chat_id):
    cur = load()
    new = {"enabled": bool(enabled), "token": (token or cur["token"]).strip(), "chat_id": (chat_id or cur["chat_id"]).strip()}
    with _LOCK:
        SETTINGS.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    return public()


def public():
    d = load()
    return {"enabled": d["enabled"], "token_set": bool(d["token"]), "token_tail": d["token"][-4:] if d["token"] else "", "chat_id": d["chat_id"]}


def _post(token, chat_id, text, button=None):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    fields = {"chat_id": chat_id, "text": text[:3800], "disable_web_page_preview": "true"}
    if button:
        if isinstance(button, tuple):
            rows = [[button]]
        elif button and isinstance(button[0], list):
            rows = button                                   # több sor gomb
        else:
            rows = [list(button)]
        fields["reply_markup"] = json.dumps({"inline_keyboard": [[{"text": b[0], "callback_data": b[1]} for b in row] for row in rows]}, ensure_ascii=False)
    data = urllib.parse.urlencode(fields).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def send_now(text):
    """Teszt: azonnal küld, és vissza is adja az eredményt (a beállítások ellenőrzéséhez)."""
    d = load()
    if not (d["token"] and d["chat_id"]):
        return {"ok": False, "msg": "Add meg a bot tokent és a chat azonosítót."}
    try:
        res = _post(d["token"], d["chat_id"], text)
        return {"ok": bool(res.get("ok")), "msg": "Elküldve a Telegramra." if res.get("ok") else str(res)[:200]}
    except Exception as exc:
        return {"ok": False, "msg": "A Telegram nem érhető el vagy hibás az adat: " + str(exc)[:140]}


EMOJI = (("FONTOS", "🔥"), ("Agy kérdez", "❓"), ("Nemet mondott", "🚫"), ("Új levél", "📩"), ("Napi levélkorlát", "⏳"),
         ("Idegen üzenet", "⚠️"), ("hiba", "❗"), ("Hiba", "❗"), ("Telegram", "📝"))


def _emoji(kind):
    for k, e in EMOJI:
        if kind.startswith(k) or k in kind:
            return e
    return "🔔"


def notify(kind, text, key="", telegram=True, button=None, urgent=False):
    """Naplóz és (ha be van állítva) Telegramra küld. Azonos (kind, key) 90 másodpercen belül egyszer megy.
    urgent=True (sürgős ügyfél, panasz, vád): utána még kétszer jelez, hogy a telefon többször pittyegjen."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{kind}] {text}".replace("\n", " ")
    now = time.time()
    k = (kind, key or text[:80])
    with _LOCK:
        if now - _RECENT.get(k, 0) < 90:
            return
        _RECENT[k] = now
        try:
            with LOG.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
    d = load()
    if not telegram or not (d["enabled"] and d["token"] and d["chat_id"]):
        return

    def run():
        try:
            _post(d["token"], d["chat_id"], f"{'🚨 SÜRGŐS! ' if urgent else ''}{_emoji(kind)} {kind}\n{text}", button)
            for _ in range(2 if urgent else 0):
                time.sleep(15)
                _post(d["token"], d["chat_id"], "🚨 Sürgős ügyfél, kérem, nézze meg a fenti üzenetet!")
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()


# ---------------- Telegram -> Ügynök-tér: a te üzeneteid utasításként érkeznek ----------------
OFFSET_FILE = HERE / "telegram_offset.json"
_STOP = threading.Event()


def _offset():
    try:
        return int(json.loads(OFFSET_FILE.read_text(encoding="utf-8")).get("offset", 0))
    except (OSError, ValueError):
        return 0


def _save_offset(n):
    try:
        OFFSET_FILE.write_text(json.dumps({"offset": n}), encoding="utf-8")
    except OSError:
        pass


def reply_text(text):
    """Válasz a Telegramra (az utasítást adó chatre)."""
    d = load()
    if not (d["token"] and d["chat_id"]):
        return False
    try:
        return bool(_post(d["token"], d["chat_id"], text).get("ok"))
    except Exception:
        return False


IMG_DIR = HERE / "telegram_kepek"
_IMG_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


def _image_file_ids(m):
    """A Telegram-üzenet képei: fotó (a legnagyobb méret), vagy képként küldött fájl (png, jpg, webp, gif)."""
    ids = []
    photos = m.get("photo") or []
    if photos:
        ids.append(max(photos, key=lambda p: p.get("file_size", 0) or p.get("width", 0) * p.get("height", 0)).get("file_id"))
    doc = m.get("document") or {}
    if doc.get("file_id") and (doc.get("mime_type") or "") in _IMG_EXT:
        ids.append(doc["file_id"])
    return [i for i in ids if i]


def download_image(token, file_id, update_id, idx=0):
    """Letölti a képet az agent_ter/telegram_kepek mappába (legfeljebb 15 MB), és a szerver-gyökérhez képesti útvonalat adja vissza.
    Az AGY 2 a Read eszközzel olvassa. Hiba esetén None. A 7 napnál régebbi képeket takarítja."""
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getFile?file_id={urllib.parse.quote(file_id)}", timeout=15) as r:
            info = json.loads(r.read().decode("utf-8")).get("result") or {}
        fp = info.get("file_path") or ""
        if not fp or int(info.get("file_size") or 0) > 15 * 1024 * 1024:
            return None
        ext = Path(fp).suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            return None
        IMG_DIR.mkdir(exist_ok=True)
        dest = IMG_DIR / f"{int(update_id)}_{idx}{ext}"
        with urllib.request.urlopen(f"https://api.telegram.org/file/bot{token}/{fp}", timeout=30) as r:
            data = r.read(15 * 1024 * 1024 + 1)
        if len(data) > 15 * 1024 * 1024:
            return None
        dest.write_bytes(data)
        cutoff = time.time() - 7 * 86400
        for old in IMG_DIR.iterdir():
            try:
                if old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError:
                pass
        return str(dest.relative_to(HERE.parent)).replace("\\", "/")
    except Exception:
        return None


def poll_loop(handler, on_button=None):
    """Hosszú lekérdezéssel figyeli a botnak írt üzeneteket. CSAK a beállított chat azonosítóról érkező szöveget adja tovább;
    mindenki más üzenetét eldobja és naplózza. A handler(text, update_id) a feladatsorba teszi az utasítást."""
    backoff = 5
    if not OFFSET_FILE.exists():                         # első indulás: a korábbi üzeneteket nem dolgozza fel (csak az újakat)
        d0 = load()
        if d0["token"]:
            try:
                with urllib.request.urlopen(f"https://api.telegram.org/bot{d0['token']}/getUpdates?offset=-1", timeout=15) as r:
                    last = json.loads(r.read().decode("utf-8")).get("result", [])
                _save_offset(last[-1]["update_id"] if last else 0)
            except Exception:
                pass
    while not _STOP.is_set():
        d = load()
        if not (d["enabled"] and d["token"] and d["chat_id"]):
            time.sleep(10)
            continue
        try:
            url = f"https://api.telegram.org/bot{d['token']}/getUpdates?timeout=25&offset={_offset() + 1}&allowed_updates=%5B%22message%22%2C%22callback_query%22%5D"
            with urllib.request.urlopen(url, timeout=35) as r:
                res = json.loads(r.read().decode("utf-8"))
            backoff = 5
            for u in res.get("result", []):
                _save_offset(u["update_id"])
                cq = u.get("callback_query")
                if cq:                                              # gombnyomás az értesítésen
                    cchat = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
                    try:
                        urllib.request.urlopen(urllib.request.Request(f"https://api.telegram.org/bot{d['token']}/answerCallbackQuery",
                                               data=urllib.parse.urlencode({"callback_query_id": cq["id"]}).encode()), timeout=10)
                    except Exception:
                        pass
                    if cchat == d["chat_id"] and on_button:
                        try:
                            txt = on_button(cq.get("data") or "")
                            if txt:
                                reply_text(txt)
                        except Exception as exc:
                            notify("Telegram-gomb hiba", str(exc)[:200])
                    continue
                m = u.get("message") or {}
                chat = str((m.get("chat") or {}).get("id", ""))
                text = (m.get("text") or m.get("caption") or "").strip()
                file_ids = _image_file_ids(m)
                if not text and not file_ids:
                    continue
                if chat != d["chat_id"]:
                    notify("Idegen üzenet a botnak (eldobva)", f"chat {chat}: {text[:80] or '[kép]'}", key=chat)
                    continue
                images = [p for p in (download_image(d["token"], fid, u["update_id"], i) for i, fid in enumerate(file_ids)) if p]
                if file_ids and not images:
                    reply_text("📷 A képet nem sikerült letölteni a Telegramról (túl nagy vagy nem elérhető). Kérem, küldje el újra, vagy írja le szövegben.")
                    if not text:
                        continue
                try:
                    handler(text or "(kép feliratozás nélkül: nézze meg és értelmezze)", u["update_id"], images) if images else handler(text, u["update_id"])
                except Exception as exc:
                    notify("Telegram-utasítás hiba", str(exc)[:200])
        except Exception:
            time.sleep(backoff)
            backoff = min(backoff * 2, 120)
