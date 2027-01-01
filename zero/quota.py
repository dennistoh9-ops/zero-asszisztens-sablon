"""Napi keret: naponta legfeljebb 20 levél, a bekapcsolt piacok között elosztva (két piac: 10 + 10, egy piac: 20).
Tokenspórolás: csak annyi levél készül, amennyi aznap ki is mehet (igény szerinti írás), és csak annyi lead-keresés indul, amennyi hiányzik.
Egy hely akkor szabadul fel, ha a levél visszapattant, hibás lett vagy visszavonták: ez nem számít bele, a helyére új lead jön."""
import threading
import time

from . import mailer
from .store import Store

_S = Store("quota.json", {"day": "", "HU": {}, "SK": {}})
_LOCK = threading.Lock()
DEAD_CEL = ("failed", "cancelled")


def _day():
    return time.strftime("%Y-%m-%d")


def _enabled():
    from . import autopilot
    return [m for m in autopilot._S.load().get("markets", ["HU", "SK"]) if m in ("HU", "SK")] or ["HU", "SK"]


def per_market(market):
    """Ennyi levél mehet ki ma ebből a piacból (kikapcsolt piacból 0)."""
    mk = _enabled()
    return 0 if market not in mk else max(1, mailer.DAILY_CAP // len(mk))


def _engine():
    from . import host
    return getattr(host, "E", None)


def _valid(market, key, email, bad, cels):
    if email and str(email).lower() in bad:
        return False                                            # visszapattant: nem számít
    if market == "SK" and not str(key).startswith("lead:"):
        t = cels.get(str(key))
        if t and t.get("status") in DEAD_CEL:
            return False
    return True


def _context():
    try:
        bad = mailer.bounced_cached()
    except Exception:
        bad = set()
    cels = {}
    E = _engine()
    if E is not None:
        try:
            with E.CEL_LOCK:
                cels = E._cel_load()
        except Exception:
            cels = {}
    return bad, cels


def _carry_over(d):
    """Napváltáskor: ami ma még kimegy (jóváhagyva, vár) vagy ma ment ki, az mai helyet foglal."""
    t0 = time.mktime(time.strptime(_day(), "%Y-%m-%d"))
    try:
        from . import hu_writer
        for x in hu_writer.list_outbox():
            if x.get("status") == "approved" or (x.get("status") == "sent" and x.get("sent_at", 0) >= t0):
                d["HU"]["out:" + x["id"]] = x.get("to", "")
    except Exception:
        pass
    E = _engine()
    if E is not None:
        try:
            with E.DRAFT_LOCK:
                drafts = dict(E._drafts_load())
            for k, x in drafts.items():
                waiting = x.get("status") == "draft" and (x.get("review") or {}).get("status") == "approved"
                if waiting or (x.get("status") == "sent" and x.get("sent_at", 0) >= t0):
                    d["SK"][str(k)] = x.get("to", "")
        except Exception:
            pass


def _load():
    def roll(d):
        if d.get("day") != _day():
            d.update(day=_day(), HU={}, SK={})
            _carry_over(d)
    _S.update(roll)
    return _S.load()


def used(market):
    """Hány érvényes hely foglalt ma a piacon."""
    d = _load()
    bad, cels = _context()
    return sum(1 for k, e in d[market].items() if _valid(market, k, e, bad, cels))


def free(market):
    return max(0, per_market(market) - used(market))


def allow(market, key, email=""):
    """Kaphat-e a levél (kulcs) ma helyet? Ha igen, a helyet le is foglalja. Ugyanarra a kulcsra újra is igent mond."""
    key = str(key)
    with _LOCK:
        d = _load()
        if key in d[market]:
            return True
        bad, cels = _context()
        n = sum(1 for k, e in d[market].items() if _valid(market, k, e, bad, cels))
        if n >= per_market(market):
            return False
        d[market][key] = str(email or "")
        _S.update(lambda x, m=market, k=key, e=str(email or ""): x[m].__setitem__(k, e))
        return True


def sk_backlog():
    """Szlovák célpontok, amelyeknek még vár írás/ellenőrzés, de még nincs helyük a mai keretben."""
    E = _engine()
    if E is None:
        return 0
    d = _load()
    try:
        with E.JOBS_LOCK:
            jobs = [j for j in E._jobs_load().values() if j["status"] == "pending" and j["type"] in ("plan_draft", "write_draft", "review_draft")]
    except Exception:
        return 0
    return len({str((j.get("payload") or {}).get("deal")) for j in jobs} - set(d["SK"]))
