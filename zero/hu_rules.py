"""A magyar levelek ellenőrzése. Beépített tartalmi szabály nincs: a szabályokat a használó adja meg (beallitas.json, valamint a Tudás és szabályok oldal).
Üres lista = a levél jó."""
import re

from . import beallitas, memory


def words(text):
    return len(re.findall(r"\w+", text))


def problems(subject, body, site_terms=(), min_words=20, max_words=1000, plan=None):
    """A levél hibái magyarul. A site_terms és a plan a hívók miatt maradt meg, beépített szabály nem használja."""
    out = []
    s, b = (subject or "").strip(), (body or "").strip()
    if not 8 <= len(s) <= 90:
        out.append("A tárgy 8 és 90 karakter között legyen.")
    n = words(b)
    if not min_words <= n <= max_words:
        out.append(f"A levél hossza {n} szó, {min_words} és {max_words} között legyen.")
    greets = [g for g in memory.style().get("greetings", []) if g]
    if greets and not re.match(r"(?:" + "|".join(re.escape(g).replace(r"\ ", r"\s+") for g in greets) + ")", b):
        out.append("A levél ezek egyikével kezdődjön: " + ", ".join(greets) + ".")
    for ph in memory.banned_phrases():
        if ph.lower() in (b + " " + s).lower():
            out.append(f"Tiltott kifejezés a szabályok szerint: '{ph}'.")
    return out + beallitas.problems(s, b)
