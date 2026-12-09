"""Nous Portal plan usage: GET portal.nousresearch.com/api/oauth/account (undocumented).

The endpoint Hermes Agent's own `/usage` reads (hermes-agent: agent/account_usage_nous.py, hermes_cli/nous_account.py).
A usage-window plan sends `usage_window.gauges`: one entry per allowance (`id` day/week/month/top_tier, `used_bp`
out of 10,000, `resets_at_ms`). A credits plan sends `subscription.monthly_credits` and `credits_remaining` instead.
An API key cannot read this: Nous keys bill pay-as-you-go credits. The login is Hermes's own device-code flow
(client `hermes-cli`, constants from hermes_cli/auth_constants.py); the refresh token is single-use and rotates
on every renewal, sent in an `x-nous-refresh-token` header. The access token lives about an hour.
"""
import calendar, datetime, time

from .common import CollectorError, epoch, http_json, http_status

PORTAL = "https://portal.nousresearch.com"
CLIENT_ID = "hermes-cli"
SCOPE = "inference:invoke"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
NAMES = {"day": ("1-day", 86400), "week": ("Weekly", 604800), "month": ("Month", None),
         "top_tier": ("Large models (month)", None)}


def month_before(ts):
    """Same day and time one calendar month earlier (UTC), clamped to that month's last day."""
    d = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
    y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    return int(d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])).timestamp())


def _creds(r, old=None):
    c = dict(old or {})
    c.update(access_token=r["access_token"], refresh_token=r.get("refresh_token") or c.get("refresh_token"),
             expires_at=int(time.time()) + int(r.get("expires_in") or 900), scope=r.get("scope") or c.get("scope"))
    return c


def device_start():
    r = http_json(PORTAL + "/api/oauth/device/code", "POST", form={"client_id": CLIENT_ID, "scope": SCOPE},
                  what="Nous login")
    if not r.get("device_code") or not r.get("user_code"):
        raise CollectorError("Nous login did not return a code")
    return {"url": r.get("verification_uri_complete") or r.get("verification_uri"), "code": r["user_code"],
            "interval": int(r.get("interval") or 5), "expires_at": int(time.time()) + int(r.get("expires_in") or 600),
            "state": {"device_code": r["device_code"]}}


def device_poll(state):
    status, r = http_status(PORTAL + "/api/oauth/token", form={"grant_type": DEVICE_GRANT, "client_id": CLIENT_ID,
                                                              "device_code": state["device_code"]}, what="Nous login")
    if status == 200 and r.get("access_token") and r.get("refresh_token"):
        return _creds(r)
    if r.get("error") in ("authorization_pending", "slow_down"):
        return None
    if r.get("error") == "invalid_grant":  # also what an expired code returns
        raise CollectorError("Nous login: code expired or refused; start again")
    raise CollectorError(f"Nous login: {r.get('error') or 'HTTP ' + str(status)} {r.get('error_description') or ''}".strip())


def _refresh(c, persist):
    status, r = http_status(PORTAL + "/api/oauth/token", form={"grant_type": "refresh_token", "client_id": CLIENT_ID},
                            headers={"x-nous-refresh-token": c.get("refresh_token") or ""}, what="Nous token refresh")
    if status != 200 or not r.get("access_token"):
        if status >= 500 or status in (403, 429):  # the portal's edge, not the grant: keep the login
            raise CollectorError(f"Nous token refresh: HTTP {status}, try later")
        raise CollectorError(f"Nous token refresh: HTTP {status} {r.get('error') or ''}".strip(), login=True)
    c = _creds(r, c)
    persist(c)
    return c


def parse_account(d):
    if not isinstance(d, dict) or isinstance(d.get("error"), str):
        raise CollectorError("Nous account: " + str((d or {}).get("error") or "empty reply")[:150])
    sub = d.get("subscription") or {}
    uw = d.get("usage_window") or {}
    bars = []
    for g in uw.get("gauges") or []:
        bp = g.get("used_bp") if isinstance(g, dict) else None
        if isinstance(bp, bool) or not isinstance(bp, int):
            continue
        name, secs = NAMES.get(g.get("id"), (g.get("label") or g.get("id") or "Limit", None))
        b = {"name": name, "pct": max(0.0, min(100.0, bp / 100)), "resets_at": epoch(g.get("resets_at_ms")), "window_s": secs}
        if secs is None and b["resets_at"]:
            b["starts_at"] = month_before(b["resets_at"])  # the month runs from the billing date
        bars.append(b)
    if not bars:  # a credits plan: one bar for the month's subscription credits
        cap, left = sub.get("monthly_credits"), sub.get("credits_remaining")
        if isinstance(cap, (int, float)) and cap > 0 and isinstance(left, (int, float)):
            end = epoch(sub.get("current_period_end"))
            bars.append({"name": "Month", "pct": max(0.0, min(100.0, (cap - left) / cap * 100)), "resets_at": end,
                         "starts_at": month_before(end) if end else None, "detail": f"${left:,.2f} of ${cap:,.2f} left"})
    if not bars:
        raise CollectorError("Nous: no usage gauges or credits in reply (shape changed?)")
    notes = []
    if uw.get("paused_reason"):
        notes.append("Included usage paused (" + str(uw["paused_reason"]) + ")")
    topup = d.get("purchased_credits_remaining", (d.get("paid_service_access") or {}).get("purchased_credits_remaining"))
    if isinstance(topup, (int, float)) and not isinstance(topup, bool):
        notes.append(f"Top-up credits ${topup:,.2f}")
    return {"bars": bars, "plan": sub.get("plan"), "note": " · ".join(notes) or None}


def fetch(c, persist):
    if (c.get("expires_at") or 0) - time.time() < 600:
        c = _refresh(c, persist)
    return parse_account(http_json(PORTAL + "/api/oauth/account", headers={"Authorization": "Bearer " + c["access_token"]},
                                   what="Nous account"))


def login_expires(c):
    return None
