"""YumaWatch baselines: rolling median / MAD / z-score / EMA helpers.

Pure stdlib, no ML. All functions take plain lists of floats.
Design note (phase2-design.md §4): baseline windows are adaptive — use
whatever history exists (up to 7 days), and require MIN_POINTS tempo
points before a baseline is trusted; below that the subnet is
"warming_up" and produces no alerts.
"""
import math
import statistics

MIN_POINTS = 10          # minimum tempo points before a baseline is trusted
WINDOW_DAYS = 7          # rolling window cap (in tempos: ~140 at 72 min/tempo)


def rolling_median(values):
    """Median of a list; None when empty."""
    if not values:
        return None
    return statistics.median(values)


def mad(values, med=None):
    """Median absolute deviation; None when empty."""
    if not values:
        return None
    if med is None:
        med = statistics.median(values)
    return statistics.median([abs(v - med) for v in values])


def robust_z(value, history):
    """Robust z-score of `value` against `history` (median/MAD based).

    Returns None when history is too short or MAD is 0 (flat series —
    a flat baseline carries no information, so no z-score is reported
    rather than inventing one).
    """
    if len(history) < MIN_POINTS:
        return None
    med = statistics.median(history)
    m = mad(history, med)
    if m is None or m == 0:
        return None
    return 0.6745 * (value - med) / m


def rel_change(value, baseline):
    """Relative change vs a baseline value; None when baseline is 0/None."""
    if baseline is None or baseline == 0:
        return None
    return (value - baseline) / baseline


def ema(values, span):
    """Exponential moving average over a list; returns the last EMA value.

    span is in tempo counts. Returns None for an empty list.
    """
    if not values:
        return None
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = alpha * v + (1.0 - alpha) * out
    return out


def ema_series(values, span):
    """Full EMA series (same length as input)."""
    if not values:
        return []
    alpha = 2.0 / (span + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append(alpha * v + (1.0 - alpha) * out[-1])
    return out


def trailing(history, max_len=None):
    """The trailing window used as a baseline: all prior points, capped
    at WINDOW_DAYS worth of tempos (tempo ~= 72 min -> ~140 tempos)."""
    if max_len is None:
        max_len = WINDOW_DAYS * 24 * 60 // 72
    return history[-max_len:] if len(history) > max_len else list(history)
