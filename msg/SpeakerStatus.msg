# Latched status of the speaker service, published on /speaker/status.
std_msgs/Header header

bool is_playing            # true while sound is actively being produced
string state               # "idle" | "playing" | "stopped"
string mode                # mode name (BEEP/SHORT/MEDIUM/LONG/CONTINUOUS/VOICE/STOP); empty when idle
string text                # spoken text (VOICE), else empty
uint16 volume              # volume percent of the current/last command
uint16 repeat              # repeat count of the current/last command
float64 pause_time         # pause time (s) of the current/last command
string summary             # one-line human-readable description
