"""Z.ai GLM Coding Plan quota (undocumented endpoint), with a plain API key.

Seen 1 Dec 2026: CREDIT_LIMIT unit 3 number 5 = 5-hour pool, unit 6 number 1 = weekly pool.
The pools are per plan, not per key, so any key on the plan works. The key does not rotate.
"""
from .common import CollectorError, epoch, http_json

URLS = ["https://open.bigmodel.cn/api/monitor/usage/quota/limit",  # answered on 1 Dec 2026
        "https://api.z.ai/api/monitor/usage/quota/limit"]          # returned an empty body that day


def parse_key(text):
    k = (text or "").strip()
    if len(k) < 16 or " " in k:
        raise ValueError("that does not look like a Z.ai API key")
    return {"key": k}


def fetch(c, persist):
    errs = []
    for url in URLS:
        try:
            d = (http_json(url, headers={"Authorization": c["key"], "Accept-Language": "en-US,en"}) or {}).get("data") or {}
        except CollectorError as e:
            errs.append(str(e))
            continue
        limits = d.get("limits") or []
        if not limits:
            errs.append(f"{url.split('/')[2]}: no limits in reply")
            continue
        bars = []
        for l in limits:
            unit, n = l.get("unit"), l.get("number") or 1
            name, secs = {3: (f"{n}-hour", n * 3600), 5: (f"{n}-day", n * 86400),
                          6: ("Weekly" if n == 1 else f"{n}-week", n * 604800)}.get(unit, (str(l.get("type", "Limit")).title(), None))
            total, used = l.get("usage"), l.get("currentValue")
            bars.append({"name": name, "pct": float(l.get("percentage") or 0), "resets_at": epoch(l.get("nextResetTime")),
                         "window_s": secs,
                         "detail": f"{used:,} / {total:,}" if isinstance(total, int) and isinstance(used, int) else None})
        return {"bars": bars, "plan": d.get("level")}
    raise CollectorError("; ".join(errs) or "no endpoint answered", login=any("HTTP 401" in e for e in errs))


def login_expires(c):
    return None
