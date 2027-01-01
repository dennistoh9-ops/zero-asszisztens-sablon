"""Email-cím ellenőrzés KÜLDÉS ELŐTT. Két szint:
1. alak: érvényes cím, nem kitalált/üres/placeholder, nem képfájl-név (a weboldalakról kiszedett címekben ilyen is akad);
2. tartomány: a domain létezik, és tud levelet fogadni (MX vagy A rekord). Nem létező domainre soha nem küldünk (ez volt a visszapattanó levél oka).
A DNS-választ 6 óráig tárolja. Ha a DNS átmenetileg nem érhető el, a cím NEM hibás: "unknown" (a küldés később újrapróbálható, de nem megy ki vakon).
A hálózati kérés csak a cím DOMAIN-jét tartalmazza, a levelet és a személyes adatot nem."""
import re
import socket
import subprocess
import threading
import time

EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@([A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?)*\.[A-Za-z]{2,24})$")
BAD_LOCAL = re.compile(r"^(?:example|test|teszt|nobody|nincs|your-?name|name|email|user|domain|mail)$", re.I)
BAD_DOMAIN = {"example.com", "example.org", "domain.com", "email.com", "test.com", "sentry.io", "wixpress.com", "sentry-next.wixpress.com"}
IMAGE_TAIL = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|css|js|woff2?)$", re.I)
_CACHE = {}
_LOCK = threading.Lock()
TTL = 6 * 3600


def syntax(email):
    """Vissza: (ok, ok_esetén domain / hibaok)."""
    e = str(email or "").strip()
    m = EMAIL.match(e)
    if not m or ".." in e or IMAGE_TAIL.search(e):
        return False, "az email cím alakja hibás"
    local, dom = e.rsplit("@", 1)
    if BAD_LOCAL.match(local) or dom.lower() in BAD_DOMAIN:
        return False, "ez nem valódi cím (minta vagy technikai cím)"
    return True, dom.lower()


def _dns(domain):
    """'ok' | 'none' (a domain nem létezik / nem fogad levelet) | 'unknown' (a DNS nem válaszolt)."""
    try:
        out = subprocess.run(["nslookup", "-type=MX", domain], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        out = ""
    if "mail exchanger" in out:
        return "ok"
    if "non-existent domain" in out or "nxdomain" in out:
        return "none"
    try:                                                      # nincs MX: az A rekord is elég a levélfogadáshoz (RFC 5321)
        socket.setdefaulttimeout(6)
        socket.getaddrinfo(domain, 25)
        return "ok"
    except socket.gaierror as exc:
        return "none" if exc.errno in (11001, 11004, -2, -5) else "unknown"       # a név nem létezik / nincs hozzá cím; minden más: a DNS most nem válaszol
    except OSError:
        return "unknown"
    finally:
        socket.setdefaulttimeout(None)


def check(email):
    """Vissza: {"ok": bool, "state": "valid|invalid|unknown", "reason": str}."""
    ok, info = syntax(email)
    if not ok:
        return {"ok": False, "state": "invalid", "reason": info}
    dom = info
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(dom)
    if hit and now - hit[0] < (TTL if hit[1] != "unknown" else 120):
        res = hit[1]
    else:
        res = _dns(dom)
        with _LOCK:
            _CACHE[dom] = (now, res)
    if res == "ok":
        return {"ok": True, "state": "valid", "reason": ""}
    if res == "none":
        return {"ok": False, "state": "invalid", "reason": f"a(z) {dom} tartomány nem létezik vagy nem fogad levelet"}
    return {"ok": False, "state": "unknown", "reason": f"a(z) {dom} tartományt most nem tudtam ellenőrizni, ezért nem küldöm vakon"}
