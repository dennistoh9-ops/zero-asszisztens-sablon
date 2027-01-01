"""Zero beállításai: élő küldés kapcsoló, a 'Nap' számláló kezdete és célja, és a tulajdonos eredmény-naplója (megnyert ügyfelek, bevétel)."""
import time
import uuid

from .store import Store

_S = Store("settings.json", {"live_send": False, "start_ts": 0, "goal_days": 30, "goal_customers": 10, "deals": [], "claude_stop": 99.5})


def get():
    d = _S.load()
    if not d.get("start_ts"):
        _S.update(lambda x: x.update(start_ts=time.time()))
        d = _S.load()
    return dict(d)


def public():
    d = get()
    day = int((time.time() - d["start_ts"]) // 86400) + 1
    won = [x for x in d["deals"] if x.get("status") == "won"]
    return {"live_send": d["live_send"], "day": day, "goal_days": d["goal_days"], "goal_customers": d["goal_customers"],
            "claude_stop": claude_stop(), "customers": len(won), "revenue": round(sum(float(x.get("amount", 0)) for x in won), 2), "deals": d["deals"][-50:]}


def claude_stop():
    """A heti Claude-keretnek az a százaléka, amelynél Zero megáll és szól (a keretet a végéig használjuk, 99,5%)."""
    v = get().get("claude_stop", 99.5)
    return float(v) if isinstance(v, (int, float)) and 50 <= v <= 100 else 99.5


def set_claude_stop(v):
    if not isinstance(v, (int, float)) or not 50 <= v <= 100:
        return {"ok": False, "msg": "A keret határa 50 és 100 százalék között legyen."}
    _S.update(lambda x: x.update(claude_stop=float(v)))
    return {"ok": True}


def set_live_send(on):
    _S.update(lambda x: x.update(live_send=bool(on)))
    return bool(on)


def set_goal(days=None, customers=None):
    def fn(x):
        if isinstance(days, int) and 1 <= days <= 365:
            x["goal_days"] = days
        if isinstance(customers, int) and 1 <= customers <= 100000:
            x["goal_customers"] = customers
    _S.update(fn)


def add_deal(company, amount, status="won"):
    company = str(company or "").strip()[:120]
    try:
        amount = round(float(amount), 2)
    except (TypeError, ValueError):
        return {"ok": False, "msg": "Az összeg nem szám."}
    if not company:
        return {"ok": False, "msg": "A cég neve kell."}
    if not 0 <= amount <= 10_000_000:
        return {"ok": False, "msg": "Az összeg 0 és 10 millió között legyen."}
    if status not in ("won", "open", "lost"):
        status = "won"
    deal = {"id": uuid.uuid4().hex[:10], "company": company, "amount": amount, "status": status, "at": time.time()}
    _S.update(lambda x: x["deals"].append(deal))
    return {"ok": True, "deal": deal}
