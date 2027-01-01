"""Zero indítása dupla kattintással (nincs .bat, így az Intelligens alkalmazáskezelés nem tiltja). Ugyanazt csinálja, mint a START_ZERO.bat:
a felügyelőt a Zero saját Python-környezetével háttérben indítja, majd megnyitja a dashboardot. Ha a Zero már fut, csak megnyitja az oldalt."""
import os
import socket
import subprocess
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYW = ROOT / "engine" / ".venv" / "Scripts" / "pythonw.exe"


def running():
    s = socket.socket()
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", 8780)) == 0
    finally:
        s.close()


def main():
    if not running():
        py = str(PYW) if PYW.exists() else "pythonw"
        subprocess.Popen([py, "-X", "utf8", str(ROOT / "zero_supervisor.py")], cwd=str(ROOT), creationflags=0x08000000, close_fds=True)
        for _ in range(20):
            time.sleep(1)
            if running():
                break
    webbrowser.open("http://127.0.0.1:8780")


if __name__ == "__main__":
    main()
