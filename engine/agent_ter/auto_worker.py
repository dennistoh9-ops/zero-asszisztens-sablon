"""Szabályalapú segéd: a lead-keresés rutinkérdéseit (piac- és kulcsszó-becslések, nyilvánvalóan nem döntéshozó beosztások) magától
megválaszolja, a Claude nélkül, vagyis token nélkül. Ami bizonytalan, azt békén hagyja: arra a Claude dönt.

  python agent_ter/auto_worker.py        (fut, amíg le nem állítod; 2 mp-enként nézi a feladatsort)

Az új szerver ugyanezt a szabályt a feladat beadásakor maga is alkalmazza; ez a segéd a régebbi (még nem újraindított) szerver mellett kell.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import munka  # noqa: E402
import server  # noqa: E402


def once():
    jobs = munka.pending({"llm"})
    res = []
    for j in jobs:
        g = server._auto_llm(j["payload"])
        if g is not None:
            res.append({"id": j["id"], "result": g})
    if res:
        out = munka.call("/api/jobs/submit", {"results": res})["results"]
        print(time.strftime("%H:%M:%S"), "automatikusan megválaszolva:", sum(1 for r in out if r["ok"]), flush=True)


if __name__ == "__main__":
    while True:
        try:
            once()
        except Exception as exc:                 # a szerver éppen nem fut vagy újraindul: nem baj
            print(time.strftime("%H:%M:%S"), "várok:", str(exc)[:80], flush=True)
        time.sleep(2)
