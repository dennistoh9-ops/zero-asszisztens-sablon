"""Útvonalak, portok és beállítások. Minden felülírható környezeti változóval (a tesztek így izolálnak)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("ZERO_DATA") or ROOT / "data")
WEB = ROOT / "web"
LIBRARY = ROOT / "agents_library"
TELEGRAM_FILE = DATA / "telegram.json"                  # a Zero saját Telegram-beállítása (bot token, chat azonosító); az Ügynök-térben a bot ki van kapcsolva
TELEGRAM_OFFSET = DATA / "telegram_offset.json"
MEMORY_DIR = Path(os.environ.get("ZERO_MEMORY") or ROOT / "memory")
PORT = int(os.environ.get("ZERO_PORT") or 8780)
HOST = "127.0.0.1"                                   # csak helyben érhető el, kívülről soha
ENGINE_URL = os.environ.get("ZERO_ENGINE_URL") or "http://127.0.0.1:8765"
ENGINE_DIR = Path(os.environ.get("ZERO_ENGINE_DIR") or ROOT / "engine" / "agent_ter")        # a Zero saját motorja (önálló, nem függ az Ügynök-tértől)
UPLOAD_MAX = 25 * 1024 * 1024                        # egy feltöltött fájl legfeljebb 25 MB
TEXT_MAX = 200_000                                   # a fájlból kiolvasott szöveg felső határa (karakter)
UA = "ZeroAsszisztens/0.1"
CLAUDE_WEEKLY_STOP = 0.995                           # e fölött Zero nem indít új Claude-futást (az üzlet keretét védi)

DATA.mkdir(parents=True, exist_ok=True)
(DATA / "uploads").mkdir(exist_ok=True)
