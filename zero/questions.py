"""Kérdések: ami a tulajdonos válaszára vár, egy helyen (az AGY és a Zero kérdései). A válasz tartós tudás lesz (az AGY ténylistájába, illetve a Zero memóriájába)."""
from . import host, memory


def list_open():
    out = []
    for m in memory.list_items():
        if m["kind"] == "question" and m.get("status") == "open":
            out.append({"id": "m:" + m["id"], "who": "Zero", "text": m["title"], "detail": m["body"], "created": m["created"]})
    E = host.E
    if E is not None:
        try:
            with E.AGY_LOCK:
                d = E._agy_load()
            for q in d["questions"].values():
                if q["status"] == "open":
                    out.append({"id": "a:" + str(q["id"]), "who": "AGY", "text": q["question"], "detail": "", "created": q.get("created") or 0})
        except Exception:
            pass
    out.sort(key=lambda x: -(x["created"] or 0))
    return out


def open_count():
    try:
        return len(list_open())
    except Exception:
        return 0


def answer(qid, text):
    src, _, ref = str(qid).partition(":")
    if src == "m":
        return memory.answer_question(ref, text)
    if src == "a" and host.E is not None:
        return host.E.agy_answer(ref, text, remember=True)          # a válasz örökre megmarad (az AGY ténylistájába kerül)
    return {"ok": False, "msg": "Nincs ilyen kérdés."}


def dismiss(qid):
    src, _, ref = str(qid).partition(":")
    if src == "m":
        def fn(d):
            it = d["items"].get(ref)
            if it and it["kind"] == "question":
                it["status"] = "dismissed"
        memory._S.update(fn)
        return {"ok": True}
    if src == "a" and host.E is not None:
        return host.E.agy_dismiss(ref)
    return {"ok": False, "msg": "Nincs ilyen kérdés."}
