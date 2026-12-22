"""Steadier scores, fewer false alarms.

Each score on its own reacts to a single page, so a 20-second look at something else could
raise an alarm. Two fixes:
  1. Smoothing: the shown score is an average of recent scores that weighs the last minute
     most (time-based exponential average, about 45 seconds).
  2. Two thresholds: "distracted" switches on above one level and off only below a lower one,
     so it does not flicker on and off around a single cut-off.
A gap of 10 minutes starts fresh, so old scores do not linger, and a new start begins in the middle."""
import math

TAU_S = 45          # how quickly the average follows new scores
GAP_RESET_S = 600   # after this long without scores, start fresh
RELEASE = 0.12      # "distracted" ends only this far below the threshold
START = 0.5         # a new session starts in the middle, so its first page alone cannot raise an alarm
STEP_S = 3          # the first score counts as if 3 seconds had passed

_state: dict = {}   # session id -> (average, last time in seconds, flagged)


def update(session_id: str, raw: float, t_s: float, threshold: float) -> tuple[float, bool]:
    avg, last, flagged = _state.get(session_id, (None, None, False))
    if avg is None or t_s - last > GAP_RESET_S:
        avg, last, flagged = START, t_s - STEP_S, False   # start from the middle, not from one score
    w = 1 - math.exp(-max(0.0, t_s - last) / TAU_S)
    avg = avg + w * (raw - avg)
    if flagged:
        flagged = avg > threshold - RELEASE
    else:
        flagged = avg > threshold
    _state[session_id] = (avg, t_s, flagged)
    return avg, flagged


def forget(session_id: str):
    _state.pop(session_id, None)
