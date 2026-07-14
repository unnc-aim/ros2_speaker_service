"""Audio output: play WAVs via paplay/aplay and control the system volume."""

import shutil
import subprocess
import threading

MAX_VOLUME = 1000  # clamp for system sink volume (percent)


class Player:
    """Plays WAV files through paplay/aplay and sets the system output volume.

    Playback is interruptible: pass the shared ``stop_event`` so that a set flag
    stops the currently-playing tone within ~50 ms.
    """

    def __init__(self, logger, stop_event):
        self._logger = logger
        self._stop_event = stop_event
        self._player = shutil.which('paplay') or shutil.which('aplay')
        if self._player is None:
            self._logger.error(
                'No audio player found (paplay/aplay). Sound will not play.')
        self._pactl = shutil.which('pactl')
        self._proc_lock = threading.Lock()
        self._current_proc = None
        self._last_volume = None  # last applied sink volume, to skip no-op pactl calls

    def set_system_volume(self, volume):
        """Raise/lower the default output sink to ``volume`` percent (best-effort)."""
        if not self._pactl:
            return
        vol = max(0, min(int(volume), MAX_VOLUME))
        # Skip the subprocess spawn when the volume is unchanged. Under a burst
        # of identical requests this avoids forking pactl hundreds of times/sec.
        if vol == self._last_volume:
            return
        self._last_volume = vol
        try:
            subprocess.run(
                ['pactl', 'set-sink-volume', '@DEFAULT_SINK@', f'{vol}%'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except Exception as exc:  # noqa: BLE001
            self._logger.warning(f'pactl set-sink-volume failed: {exc}')

    def play_wav(self, wav_path):
        """Play a WAV to completion or until the stop flag is raised."""
        if not self._player:
            return
        try:
            proc = subprocess.Popen(
                [self._player, wav_path],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:  # noqa: BLE001
            self._logger.warning(f'Failed to start audio player: {exc}')
            return

        with self._proc_lock:
            self._current_proc = proc

        # Poll frequently so a STOP is honored within ~50 ms.
        while not self._stop_event.is_set():
            try:
                proc.wait(timeout=0.05)
                break  # finished naturally
            except subprocess.TimeoutExpired:
                continue

        if self._stop_event.is_set() and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                proc.kill()

        with self._proc_lock:
            if self._current_proc is proc:
                self._current_proc = None

    def kill_current(self):
        """Terminate the currently-playing subprocess (if any) immediately."""
        with self._proc_lock:
            proc = self._current_proc
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                proc.kill()
