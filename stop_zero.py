"""Zero leállítása és ellenőrzése. Csak a Zero saját folyamatait állítja le (python*, run_zero / zero_supervisor), a fa minden gyerekével;
előbb a felügyelőt (különben újraindítaná). A végén ellenőrzi a folyamatokat és a 8780-as portot. Kilépési kód: 0 = leállt, 1 = valami még fut."""
import json
import os
import socket
import subprocess
import sys
import time

ME = os.getpid()


def _procs():
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' } | "
          "Select-Object ProcessId, CommandLine | ConvertTo-Json -Compress")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()
    if not out:
        return []
    data = json.loads(out)
    return data if isinstance(data, list) else [data]


def find(pat):
    return [p["ProcessId"] for p in _procs() if p.get("CommandLine") and pat in p["CommandLine"] and p["ProcessId"] != ME]


def main():
    for pat in ("zero_supervisor", "run_zero"):
        for pid in find(pat):
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        time.sleep(1)
    time.sleep(2)
    left = find("zero_supervisor") + find("run_zero")
    s = socket.socket()
    s.settimeout(1)
    busy = s.connect_ex(("127.0.0.1", 8780)) == 0
    s.close()
    if left or busy:
        print("NEM ALLT LE TELJESEN. Meg fut:", left, "| a 8780-as port foglalt" if busy else "")
        return 1
    print("A Zero leallt (folyamatok es a 8780-as port ellenorizve).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
