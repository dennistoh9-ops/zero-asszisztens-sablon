"""Biztonságos kifelé menő kérések (SSRF ellen). A leadek weboldala nem megbízható adat (a térképes forrásból jön),
ezért minden lekérés ezen megy át: csak http(s), csak nyilvános IP-re, legfeljebb 3 átirányítás (mindegyik újra ellenőrizve),
időkorlát és méretkorlát. A helyi gép és a belső hálózat soha nem érhető el így."""
import ipaddress
import socket
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse

from . import config


class Blocked(urllib.error.URLError):
    pass


def host_is_public(host):
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False
    return bool(infos)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def fetch(url, timeout=8, max_bytes=600_000, headers=None, accept_types=("text/html", "application/xhtml", "text/plain", "application/xml", "text/xml")):
    """Letölti az URL tartalmát (bájt, fejlécek). Tiltott cél vagy hiba: kivétel (URLError/Blocked)."""
    hdr = {"User-Agent": config.UA, "Accept": "text/html,*/*;q=0.5", "Accept-Language": "hu,sk;q=0.9,en;q=0.5"}
    hdr.update(headers or {})
    cur = url
    for _ in range(4):
        p = urlparse(cur)
        if p.scheme not in ("http", "https") or not host_is_public(p.hostname):
            raise Blocked("nem engedélyezett cél")
        if p.port not in (None, 80, 443, 8080, 8443):
            raise Blocked("nem engedélyezett port")
        try:
            r = _OPENER.open(urllib.request.Request(cur, headers=hdr), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                cur = urljoin(cur, e.headers["Location"])
                continue
            raise
        with r:
            ctype = (r.headers.get("Content-Type") or "text/html").lower()
            if accept_types and not any(t in ctype for t in accept_types):
                return b"", r.headers
            return r.read(max_bytes), r.headers
    raise Blocked("túl sok átirányítás")
