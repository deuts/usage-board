"""The pace rule.

The marker is how far through the window the clock is. A bar is green while usage is at or behind the
marker and red once it runs ahead. A bar with no reset time has no marker and stays green below 90%.
"""
import re


def window_seconds(bar):
    if bar.get("starts_at") and bar.get("resets_at"):
        return bar["resets_at"] - bar["starts_at"]
    if bar.get("window_s"):
        return bar["window_s"]
    name = (bar.get("name") or "").lower()
    if name == "weekly":
        return 604800
    m = re.match(r"(\d+)-(hour|day|week)", name)
    if m:
        return int(m.group(1)) * {"hour": 3600, "day": 86400, "week": 604800}[m.group(2)]
    return None


def decorate(bar, now):
    """Adds marker (0-100 or None) and colour ("green"/"red") to a copy of the bar."""
    b = dict(bar)
    win, reset = window_seconds(bar), bar.get("resets_at")
    marker = None
    if win and reset and reset > now:
        marker = max(0.0, min(100.0, 100.0 * (1 - (reset - now) / win)))
    b["marker"] = None if marker is None else round(marker, 1)
    if marker is None:
        b["colour"] = "green" if b["pct"] < 90 else "red"
    else:
        b["colour"] = "green" if b["pct"] <= marker else "red"
    return b
