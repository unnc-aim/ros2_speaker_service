"""The speaker service ROS node: service callback + background playback worker.

Publishes /speaker/status (ros2_speaker_service/msg/SpeakerStatus) continuously:
on every state change AND on a periodic heartbeat timer (default 2 Hz, set via
the `status_rate` parameter), so subscribers always see fresh data.
"""

import queue
import threading

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSProfile, QoSReliabilityPolicy

from ros2_speaker_service.msg import SpeakerStatus
from ros2_speaker_service.srv import Speaker

from .audio import ToneBank
from .player import Player
from .tts import TtsEngine

# Queue sentinels for the worker thread.
_STOP_SENTINEL = 'STOP'        # signals a STOP (resets the worker between jobs)
_SHUTDOWN_SENTINEL = None      # tells the worker to exit

# Default rate (Hz) at which /speaker/status is republished as a heartbeat.
DEFAULT_STATUS_RATE = 2.0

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
    """Advertises /speaker/play and plays sound on a background worker thread.

    Publishes a latched /speaker/status topic — both on state changes and on a
    periodic heartbeat — so subscribers can read the current state (playing vs
    idle) and what is being played.
    """

    def __init__(self):
        super().__init__('speaker_service_node')
        self._logger = self.get_logger()
        self._clock = self.get_clock()
        self._srv = self.create_service(Speaker, 'speaker/play', self._handle)

        # Latched (transient_local) so late subscribers immediately receive the
        # last known status, and reliable so the heartbeat stream is lossless.
        status_qos = QoSProfile(
            depth=1,
            reliability=QoSReliabilityPolicy.RELIABLE,
            durability=QoSDurabilityPolicy.TRANSIENT_LOCAL,
        )
        self._status_pub = self.create_publisher(
            SpeakerStatus, 'speaker/status', status_qos)

        # Current status, updated on change and republished by the heartbeat.
        # Guarded by _status_lock because the worker thread writes it while the
        # executor thread fires the heartbeat timer.
        self._status_lock = threading.Lock()
        self._cur_is_playing = False
        self._cur_state = 'idle'
        self._cur_mode_name = ''
        self._cur_req = None
        self._status_timer = None

        # Dedup of in-flight commands. A caller stuck in a tight retry loop
        # (e.g. an "RC signal lost" handler) can fire /speaker/play thousands
        # of times per second with identical content. Without collapsing those,
        # each call preempts and restarts playback so nothing ever finishes and
        # the single-threaded executor starves every other request. Guarded by
        # _active_lock because the worker clears it while the callback reads it.
        self._active_lock = threading.Lock()
        self._active_key = None  # req key currently being played by the worker

        # Periodic heartbeat so the topic streams continuously (not only on
        # state changes). status_rate <= 0 disables it.
        self.declare_parameter('status_rate', DEFAULT_STATUS_RATE)
        rate_value = self.get_parameter('status_rate').value
        self._status_rate = (
            float(rate_value) if rate_value is not None else DEFAULT_STATUS_RATE)
        self._set_status_period(self._status_rate)

        self._stop_event = threading.Event()
        self._tones = ToneBank()
        self._player = Player(self._logger, self._stop_event)
        self._tts = TtsEngine(self._logger)

        self._cmd_q = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

        self._set_status(is_playing=False, state='idle')
        rate_txt = f'{self._status_rate:g} Hz' if self._status_rate > 0 else 'on-change'
        self._logger.info(
            "Speaker service ready: /speaker/play "
            "(type ros2_speaker_service/srv/Speaker); status on /speaker/status "
            f"({rate_txt})")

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
                self._set_status(is_playing=False, state='stopped')
                continue
            mode_name = _MODE_NAMES.get(cmd.mode, 'UNKNOWN')
            self._set_status(
                is_playing=True, state='playing', mode_name=mode_name, req=cmd)
            with self._active_lock:
                self._active_key = self._req_key(cmd)
            try:
                self._dispatch(cmd)
            except Exception as exc:  # noqa: BLE001  keep the worker alive
                self._logger.error(f'Playback error: {exc}')
            with self._active_lock:
                self._active_key = None
            self._set_status(is_playing=False, state='idle')

    def _dispatch(self, req):
        mode = req.mode
        volume = int(req.volume)
        repeat = max(1, int(req.repeat))
        pause_time = max(0.0, float(req.pause_time))

        if mode == Speaker.Request.VOICE:
            self._player.set_system_volume(volume)
            text = req.text or ''
            for i in range(repeat):
                if self._stop_event.is_set():
                    break
                self._tts.speak(text, volume)
                if self._stop_event.is_set():
                    break
                # Pause between repeats (skip the trailing pause after the last).
                if i < repeat - 1 and self._interruptible_sleep(pause_time):
                    break
            return
        if mode == Speaker.Request.STOP:
            return  # handled by the callback / sentinel

        key = _MODE_KEYS.get(mode)
        if key is None:
            return

        continuous = (mode == Speaker.Request.CONTINUOUS)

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
    def _req_key(self, req):
        """Identity key for dedup: requests with the same key sound identical."""
        return (int(req.mode), str(req.text or ''), int(req.volume),
                int(req.repeat), float(req.pause_time))

    def _handle(self, request, response):
        mode = request.mode

        if mode == Speaker.Request.STOP:
            self._stop_event.set()
            self._drain_queue()
            self._player.kill_current()
            self._cmd_q.put(_STOP_SENTINEL)
            with self._active_lock:
                self._active_key = None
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

        # Collapse duplicate in-flight commands: if the worker is already
        # playing this exact request, acknowledge and drop the redundant call
        # instead of preempting and restarting playback. This is what keeps a
        # misbehaving caller's retry flood from starving the service.
        req_key = self._req_key(request)
        with self._active_lock:
            if self._active_key is not None and self._active_key == req_key:
                response.success = True
                response.message = f'already playing {_MODE_NAMES[mode]}'
                return response
            self._active_key = req_key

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

    # --------------------------------------------------------------- status
    def _set_status_period(self, rate_hz):
        """Create/cancel the heartbeat timer. rate_hz <= 0 disables it."""
        if self._status_timer is not None:
            self._status_timer.cancel()
            self._status_timer = None
        if rate_hz > 0.0:
            self._status_timer = self.create_timer(1.0 / rate_hz, self._emit_status)

    def _set_status(self, is_playing, state, mode_name='', req=None):
        """Record a status change and publish it immediately."""
        with self._status_lock:
            self._cur_is_playing = is_playing
            self._cur_state = state
            self._cur_mode_name = mode_name
            self._cur_req = req
            self._emit_status_locked()

    def _emit_status(self):
        """Heartbeat callback: republish the current status with a fresh stamp."""
        with self._status_lock:
            self._emit_status_locked()

    def _emit_status_locked(self):
        """Build and publish a SpeakerStatus from the current fields (caller holds lock)."""
        msg = SpeakerStatus()
        msg.header.stamp = self._clock.now().to_msg()
        msg.is_playing = self._cur_is_playing
        msg.state = self._cur_state
        msg.mode = self._cur_mode_name
        req = self._cur_req
        if req is not None:
            msg.text = req.text or ''
            msg.volume = int(req.volume)
            msg.repeat = int(req.repeat)
            msg.pause_time = float(req.pause_time)
            msg.summary = self._summarize(self._cur_mode_name, req)
        else:
            msg.text = ''
            msg.volume = 0
            msg.repeat = 0
            msg.pause_time = 0.0
            msg.summary = self._cur_state
        self._status_pub.publish(msg)

    def _summarize(self, mode_name, req):
        if mode_name == 'VOICE':
            return f'VOICE "{req.text}" @ {req.volume}%'
        if mode_name == 'CONTINUOUS':
            return f'CONTINUOUS @ {req.volume}%'
        return f'{mode_name} x{req.repeat} @ {req.volume}%'

    # ------------------------------------------------------------- shutdown
    def shutdown_worker(self):
        self._stop_event.set()
        self._player.kill_current()
        self._drain_queue()
        self._cmd_q.put(_SHUTDOWN_SENTINEL)
        self._worker.join(timeout=1.0)
        self._tones.cleanup()
