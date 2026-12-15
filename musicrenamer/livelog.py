"""Live-Protokoll: jede Einzelmeldung als Zeile in einer Datei, die das Live-Fenster mitliest."""
import os
import threading
import time

NAME = "live-protokoll.txt"
# Darüber beginnt sofort eine neue Datei, auch mitten in einem Lauf; die vorige bleibt als .alt.
# Zusammen belegen beide also höchstens etwa das Doppelte.
MAX_BYTES = 15 * 1024 * 1024


class LiveLog:
    def __init__(self, folder):
        self.path = os.path.join(folder, NAME)
        self._lock = threading.Lock()
        self._file = None
        self._size = 0

    def rotate(self):
        """Hält die Datei klein; die vorige bleibt als .alt erhalten."""
        with self._lock:
            self._rotate_if_full()

    def _rotate_if_full(self):
        try:
            if os.path.getsize(self.path) <= MAX_BYTES:
                return
        except OSError:  # fehlt noch
            return
        if self._file:
            self._file.close()
            self._file = None
        try:
            os.replace(self.path, self.path + ".alt")
        except OSError:  # unter Windows etwa gerade von einem Betrachter geöffnet: dann leeren
            try:
                open(self.path, "w").close()
            except OSError:
                pass

    def ensure(self):
        """Legt die Datei an, damit das Live-Fenster sie sofort öffnen kann."""
        self.write("")
        return self.path

    def write(self, text):
        line = f"{time.strftime('%H:%M:%S')}  {text}\n" if text else ""
        with self._lock:
            try:
                if self._file is None:
                    os.makedirs(os.path.dirname(self.path), exist_ok=True)
                    self._file = open(self.path, "a", encoding="utf-8")
                    self._size = self._file.tell()
                self._file.write(line)
                self._file.flush()
                self._size += len(line.encode("utf-8"))
                if self._size > MAX_BYTES:
                    self._rotate_if_full()
            except OSError:  # ein volles Laufwerk darf keinen Lauf beenden
                pass

    def close(self):
        with self._lock:
            if self._file:
                self._file.close()
                self._file = None
