"""The speaker service ROS node: service callback + background playback worker."""

import queue
import threading

import rclpy
from rclpy.node import Node

from ros2_speaker_service.srv import Speaker

from .audio import ToneBank
from .player import Player
from .tts import TtsEngine

# Queue sentinels for the worker thread.
_STOP_SENTINEL = 'STOP'        # signals a STOP (resets the worker between jobs)
_SHUTDOWN_SENTINEL = None      # tells the worker to exit

# Map each ring mode to a tone key (VOICE and STOP are handled separately).
_MODE_KEYS = {
    Speaker.Request.BEEP: 'beep',
    Speaker.Request.SHORT: 'short',
    Speaker.Request.MEDIUM: 'medium',
    Speaker.Request.LONG: 'long',
    Speaker.Request.CONTINUOUS: 'medium',
}
_MODE_NAMES = {
    Speaker.Request.BEEP: 'BEEP',
    Speaker.Request.SHORT: 'SHORT',
    Speaker.Request.MEDIUM: 'MEDIUM',
    Speaker.Request.LONG: 'LONG',
    Speaker.Request.CONTINUOUS: 'CONTINUOUS',
    Speaker.Request.VOICE: 'VOICE',
}
# Modes that start playback (everything except STOP).
_PLAY_MODES = set(_MODE_KEYS) | {Speaker.Request.VOICE}


class SpeakerServiceNode(Node):
    """Advertises ``/speaker/play`` and plays sound on a background worker thread."""

    def __init__(self):
        super().__init__('speaker_service_node')
        self._logger = self.get_logger()
        self._srv = self.create_service(Speaker, 'speaker/play', self._handle)

        self._stop_event = threading.Event()
        self._tones = ToneBank()
        self._player = Player(self._logger, self._stop_event)
        self._tts = TtsEngine(self._logger)

        self._cmd_q = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

        self._logger.info(
            "Speaker service ready: /speaker/play "
            "(type ros2_speaker_service/srv/Speaker)")

    # --------------------------------------------------------------- worker
    def _worker_loop(self):
        """Pull commands from the queue and play them one at a time."""
        while True:
            cmd = self._cmd_q.get()
            if cmd is _SHUTDOWN_SENTINEL:
                break
            self._stop_event.clear()
            if cmd is _STOP_SENTINEL:
                self._player.kill_current()
                continue
            try:
                self._dispatch(cmd)
            except Exception as exc:  # noqa: BLE001  keep the worker alive
                self._logger.error(f'Playback error: {exc}')

    def _dispatch(self, req):
        mode = req.mode
        volume = int(req.volume)

        if mode == Speaker.Request.VOICE:
            self._player.set_system_volume(volume)
            self._tts.speak(req.text or '', volume)
            return
        if mode == Speaker.Request.STOP:
            return  # handled by the callback / sentinel

        key = _MODE_KEYS.get(mode)
        if key is None:
            return

        continuous = (mode == Speaker.Request.CONTINUOUS)
        repeat = 1 if continuous else max(1, int(req.repeat))
        pause_time = max(0.0, float(req.pause_time))

        count = 0
        while not self._stop_event.is_set():
            if not continuous and count >= repeat:
                break
            self._player.set_system_volume(volume)
            self._player.play_wav(self._tones.get(key, volume))
            if self._stop_event.is_set():
                break
            # Pause between rings (skip the trailing pause after the last ring).
            if continuous or count < repeat - 1:
                if self._interruptible_sleep(pause_time):
                    break
            count += 1

    def _interruptible_sleep(self, seconds):
        """Sleep up to ``seconds``; return True if the stop flag was raised."""
        if seconds <= 0:
            return self._stop_event.is_set()
        return self._stop_event.wait(timeout=seconds)

    # ------------------------------------------------------- service callback
    def _handle(self, request, response):
        mode = request.mode

        if mode == Speaker.Request.STOP:
            self._stop_event.set()
            self._drain_queue()
            self._player.kill_current()
            self._cmd_q.put(_STOP_SENTINEL)
            response.success = True
            response.message = 'stopped'
            self._logger.info('STOP requested.')
            return response

        if mode not in _PLAY_MODES:
            response.success = False
            response.message = f'unknown mode: {mode}'
            return response
        if mode == Speaker.Request.VOICE and not request.text:
            response.success = False
            response.message = 'VOICE mode requires non-empty text'
            return response

        # Preempt anything currently playing, then enqueue the new command.
        self._stop_event.set()
        self._drain_queue()
        self._player.kill_current()
        self._cmd_q.put(request)

        response.success = True
        response.message = f'started {_MODE_NAMES[mode]}'
        self._logger.info(
            f'Started {_MODE_NAMES[mode]} '
            f'(repeat={request.repeat}, pause={float(request.pause_time):.2f}s, '
            f'volume={request.volume}%).')
        return response

    def _drain_queue(self):
        while True:
            try:
                self._cmd_q.get_nowait()
            except queue.Empty:
                break

    # ------------------------------------------------------------- shutdown
    def shutdown_worker(self):
        self._stop_event.set()
        self._player.kill_current()
        self._drain_queue()
        self._cmd_q.put(_SHUTDOWN_SENTINEL)
        self._worker.join(timeout=1.0)
        self._tones.cleanup()
