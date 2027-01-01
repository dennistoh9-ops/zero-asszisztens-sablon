"""Információk: az AGY-nak szánt fájlok (termékleírás, árlista, GYIK) és a jelenlegi akciók. A motor olvassa el őket, és a levelek ezekre épülnek."""
import base64

from . import host, memory


def _E():
    return host.E


def _log(what, area, name):
    """Az Információk változásai a Zero memóriájába is bekerülnek (egy bejegyzés, ami frissül)."""
    try:
        import time
        label = "akció" if area == "akcio" else "információ"
        memory.log("decision", "Információk és akciók változásai", f"{time.strftime('%Y-%m-%d %H:%M')} {label} {what}: {name}", tags=["információk", "döntés"])
    except Exception:
        pass


def state():
    E = _E()
    if E is None:
        return {"ok": False, "msg": "A levelező motor most nem érhető el.", "areas": []}
    files = E.agy_files_state()
    return {"ok": True, "areas": [{"id": k, "label": v, "items": files.get(k, [])} for k, v in E.AGY_AREAS.items()],
            "exts": list(E.AGY_EXT), "max_mb": E.AGY_MAX_BYTES // 1_000_000}


def upload(area, name, data):
    E = _E()
    if E is None:
        return {"ok": False, "msg": "A levelező motor most nem érhető el."}
    r = E.agy_upload(area, name, base64.b64encode(data).decode("ascii"))
    if r.get("ok"):
        _log("feltöltve", area, name)
    return r


def delete(area, name):
    E = _E()
    if E is None:
        return {"ok": False, "msg": "A levelező motor most nem érhető el."}
    r = E.agy_file_delete(area, name)
    if r.get("ok"):
        _log("törölve", area, name)
    return r


def preview(area, name):
    E = _E()
    return E.agy_file_preview(area, name) if E is not None else {"ok": False}
