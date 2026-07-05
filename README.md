# ros2_speaker_service

A ROS 2 (Humble) package providing a service that plays sound: beeps, timed rings
(short / medium / long) with repeat + pause, continuous ringing, and English TTS
speech. A STOP request interrupts whatever is currently playing, and a `volume`
field lets callers boost output well above 100% (e.g. 500%).

## Project layout

```
ros2_speaker_service/                 # ament_cmake ROS package
├── package.xml / CMakeLists.txt      # build: rosidl srv + ament_cmake_python
├── pyproject.toml                    # Python project metadata + deps (pyttsx3)
├── srv/Speaker.srv                   # custom service interface
├── msg/SpeakerStatus.msg             # latched status topic message
├── src/main.py                       # entry-point script (rclpy init/spin/shutdown)
└── src/speaker_service/              # the node (importable Python module)
    ├── __init__.py
    ├── audio.py                      # tone synthesis + WAV cache (ToneBank)
    ├── player.py                     # paplay/aplay playback + system volume
    ├── tts.py                        # pyttsx3 wrapper (TtsEngine)
    └── node.py                       # SpeakerServiceNode (service + worker)
```

The Python module is named `speaker_service` — distinct from the ROS package name
on purpose, so it does not collide with the rosidl-generated
`ros2_speaker_service` srv package.

## Service

- **Name:** `/speaker/play`
- **Type:** `ros2_speaker_service/srv/Speaker`

| Field | Type | Default | Meaning |
|-------|------|---------|---------|
| `mode` | `uint8` | — | `0`=BEEP, `1`=SHORT, `2`=MEDIUM, `3`=LONG, `4`=CONTINUOUS, `5`=VOICE, `6`=STOP |
| `repeat` | `uint16` | `1` | Repeat count (ignored for CONTINUOUS/STOP) |
| `pause_time` | `float64` | `0.3` | Seconds of silence between repeats |
| `text` | `string` | `""` | Text to speak (VOICE only) |
| `volume` | `uint16` | `100` | Volume percent; `>100` boosts (system + software) |

Response: `bool success`, `string message`.

Ring durations: SHORT 0.2 s, MEDIUM 0.5 s, LONG 1.5 s. The service is
**non-blocking** — it returns immediately and plays in the background, so a STOP
can interrupt a CONTINUOUS ring at any time.

## Status topic

The node publishes a **latched** topic describing what it's doing right now, so
any subscriber can tell whether sound is playing and what it is.

- **Topic:** `/speaker/status`
- **Type:** `ros2_speaker_service/msg/SpeakerStatus`
- **QoS:** RELIABLE / TRANSIENT_LOCAL — late subscribers receive the last value immediately

| Field | Meaning |
|-------|---------|
| `is_playing` | `true` while sound is actively being produced |
| `state` | `idle` \| `playing` \| `stopped` |
| `mode` | mode name (`BEEP`/`SHORT`/`MEDIUM`/`LONG`/`CONTINUOUS`/`VOICE`/`STOP`); empty when idle |
| `text` | spoken text (VOICE), else empty |
| `volume` / `repeat` / `pause_time` | the current/last command's parameters |
| `summary` | one-line description, e.g. `LONG x2 @ 100%` or `VOICE "hello" @ 80%` |

```bash
ros2 topic echo /speaker/status       # watch state changes live
```

## Prerequisites (one-time)

```bash
sudo apt install espeak-ng      # TTS engine that pyttsx3 drives on Linux
pip install pyttsx3             # Python TTS API (also declared in pyproject.toml)
# paplay / aplay / pactl are used for playback & volume (already on Ubuntu)
```

## Build & run

```bash
cd ros2_speaker_service
colcon build --packages-select ros2_speaker_service
source install/setup.bash
ros2 run ros2_speaker_service speaker_service_node
```

## Call it from the CLI (another terminal, after sourcing)

```bash
# Beep (defaults: repeat 1, volume 100)
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 0}"

# SHORT ring x3
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 1, repeat: 3}"

# MEDIUM, then LONG x2 with a longer pause
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 2}"
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 3, repeat: 2, pause_time: 0.4}"

# Loud: SHORT at 500% volume
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 1, volume: 500}"

# Speak
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 5, text: 'hello world'}"

# Continuous ring, then stop it
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 4}"
ros2 service call /speaker/play ros2_speaker_service/srv/Speaker "{mode: 6}"
```

## Notes

- `volume > 100` raises the system output volume via `pactl set-sink-volume`
  (a global side effect while playing) **and** applies soft-clipped gain to the
  generated tone, so it is genuinely louder. Volume is clamped to 1000%.
- STOP interrupts tones/continuous ringing within ~50 ms. An in-progress TTS
  utterance finishes before stop takes effect (pyttsx3 limitation).

## License

Apache-2.0.
