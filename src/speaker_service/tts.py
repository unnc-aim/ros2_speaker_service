"""Text-to-speech via pyttsx3 (lazily initialized, thread-safe)."""

import threading


class TtsEngine:
    """Wraps pyttsx3; lazily creates the engine on first use."""

    def __init__(self, logger):
        self._logger = logger
        self._engine = None
        self._lock = threading.Lock()

    def speak(self, text, volume):
        """Speak ``text`` at ``volume`` percent. Returns True on success."""
        try:
            import pyttsx3
        except ImportError:
            self._logger.error(
                'pyttsx3 not installed (pip install pyttsx3). Cannot speak.')
            return False

        with self._lock:
            if self._engine is None:
                try:
                    self._engine = pyttsx3.init()
                except Exception as exc:  # noqa: BLE001
                    self._logger.error(
                        f'pyttsx3 init failed ({exc}). Is espeak-ng installed?')
                    return False
            engine = self._engine

        try:
            engine.setProperty('volume', max(0.0, min(1.0, volume / 100.0)))
            engine.say(text)
            engine.runAndWait()
            return True
        except Exception as exc:  # noqa: BLE001
            self._logger.warning(f'TTS failed: {exc}')
            return False
