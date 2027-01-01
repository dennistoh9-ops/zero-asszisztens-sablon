"""Biztonságos JSON-tár: zárolt, atomi írás (ideiglenes fájl + csere), sérült fájlnál mentés a .bad másolatba."""
import json
import os
import threading
import time
from pathlib import Path

from . import config


class Store:
    def __init__(self, name, default):
        self.path = config.DATA / name
        self.default = default
        self.lock = threading.RLock()
        self._cache = None
        self._mtime = 0

    def _fresh_default(self):
        return json.loads(json.dumps(self.default))

    def load(self):
        with self.lock:
            try:
                st = self.path.stat()
            except OSError:
                self._cache, self._mtime = self._fresh_default(), 0
                return self._cache
            if self._cache is not None and st.st_mtime_ns == self._mtime:
                return self._cache
            try:
                self._cache = json.loads(self.path.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                try:                                              # sérült fájl: megőrizzük, és tiszta lappal indulunk
                    os.replace(self.path, self.path.with_suffix(f".bad{int(time.time())}"))
                except OSError:
                    pass
                self._cache = self._fresh_default()
            self._mtime = st.st_mtime_ns
            return self._cache

    def save(self, data=None):
        with self.lock:
            if data is not None:
                self._cache = data
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._cache, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
            try:
                self._mtime = self.path.stat().st_mtime_ns
            except OSError:
                pass

    def update(self, fn):
        """Olvasás-módosítás-írás egyetlen zárban. fn(data) a helyben módosított adatot (vagy újat) adja."""
        with self.lock:
            data = self.load()
            res = fn(data)
            self.save(data if res is None else res)
            return res if res is not None else data
