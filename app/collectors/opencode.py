"""OpenCode Go plan limits, with a plain API key.

The one documented endpoint here: https://opencode.ai/docs/go/ ("Usage"). One allowance covers the whole
subscription, whichever key used it. The key does not rotate. Pay-as-you-go (Zen) credits are not included.
"""
import calendar, datetime

from .common import CollectorError, epoch, http_json

URL = "https://opencode.ai/inference/go/v1/usage"
WINDOWS = (("rolling", "5-hour", 18000), ("weekly", "Weekly", 604800), ("monthly", "Month", None))


def parse_key(text):
    k = (text or "").strip()
    if len(k) < 16 or any(ch.isspace() for ch in k):
        raise ValueError("that does not look like an OpenCode API key")
    return {"key": k}


def month_before(ts):
    """Same day and time one calendar month earlier (UTC), clamped to that month's last day."""
    d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
    y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    return int(d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])).timestamp())


def parse_usage(reply):
    usage = (reply or {}).get("usage") or {}
    bars = []
    for key, name, secs in WINDOWS:
        w = usage.get(key)
        if not isinstance(w, dict) or w.get("percent") is None:
            continue
        b = {"name": name, "pct": float(w["percent"]), "resets_at": epoch(w.get("resetsAt")), "window_s": secs}
        if key == "monthly" and b["resets_at"]:
            b["starts_at"] = month_before(b["resets_at"])  # the month runs from the billing date, not the 1st
        bars.append(b)
    if not bars:
        raise CollectorError("OpenCode: no limits in reply (shape changed?)")
    return bars


def fetch(c, persist):
    return {"bars": parse_usage(http_json(URL, headers={"Authorization": "Bearer " + c["key"]}, what="OpenCode"))}


def login_expires(c):
    return None
