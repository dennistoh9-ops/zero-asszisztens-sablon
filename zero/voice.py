"""Zero hangja: ingyenes magyar neurális hang (Edge, Tamás). Nincs Claude-hívás, nincs költség; a szöveg Zero válasza.
A hallgatás (beszédfelismerés) a böngészőben fut (hu-HU), ez a modul csak a beszédet adja."""
import asyncio
import re

VOICE = "hu-HU-TamasNeural"
MAX = 900


def clean(text):
    """Felolvasásra tisztítás: nincs markdown, link, emoji, gondolatjel-felsorolás."""
    t = re.sub(r"https?://\S+", "", str(text or ""))
    t = re.sub(r"[*_`#>]+", "", t)
    t = re.sub(r"[\U00010000-\U0010ffff☀-➿]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:MAX]


async def _synth(text):
    import edge_tts
    out = b""
    async for c in edge_tts.Communicate(text, VOICE, rate="+4%").stream():
        if c["type"] == "audio":
            out += c["data"]
    return out


def speak(text):
    """Vissza: (mp3 bájtok, None) vagy (None, érthető ok)."""
    t = clean(text)
    if not t:
        return None, "Nincs mit felolvasni."
    try:
        data = asyncio.run(asyncio.wait_for(_synth(t), 30))
    except ImportError:
        return None, "A hang csomag (edge-tts) nincs telepítve."
    except Exception:
        return None, "A hang most nem érhető el (internet kell hozzá)."
    return (data, None) if data else (None, "A hang üres lett.")
