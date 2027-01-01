"""Zero felügyelő: elindítja a Zerót, és ha leáll, 5 másodperc múlva újraindítja (a Telegram és a postafiók-figyelés így nem szakad meg).
Futtatás háttérben: START_ZERO.bat. Leállítás: STOP_ZERO.bat (a felügyelőt is leállítja, különben újraindítaná)."""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "data" / "zero.log"


def main():
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "supervisor.pid").write_text(str(os.getpid()))
    py = sys.executable.replace("pythonw.exe", "python.exe")
    fast = 0
    while True:
        t0 = time.time()
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} Zero indul\n")
            f.flush()
            p = subprocess.run([py, "-X", "utf8", str(ROOT / "run_zero.py")], cwd=str(ROOT), stdout=f, stderr=f, creationflags=0x08000000,
                               env=dict(os.environ, PYTHONUTF8="1"))
        fast = fast + 1 if time.time() - t0 < 30 else 0
        time.sleep(5 if fast < 5 else 60)                         # ha folyamatosan azonnal elhasal, ne pörögjön


if __name__ == "__main__":
    main()
