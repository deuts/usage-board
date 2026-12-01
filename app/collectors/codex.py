"""ChatGPT plan usage through the endpoint the Codex CLI itself uses for its usage display.

GET https://chatgpt.com/backend-api/wham/usage with the Codex login's access token and ChatGPT-Account-Id.
Undocumented. The token URL, client id and the path were read from the Codex CLI 0.172 binary on
1 Dec 2026 (strings `https://auth.openai.com/oauth/token`, `app_EMoamEEZ73f0CkXaXp7hrann`, `/wham/usage`).
Credentials: the auth.json a fresh `codex login --device-auth` writes under an empty CODEX_HOME.
"""
import time

from .common import CollectorError, epoch, http_json, http_status, jwt_claims, jwt_exp

TOKEN_URL = "https://auth.openai.com/oauth/token"
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
UA = "codex_cli_rs/0.172.0"


def parse_upload(obj):
    t = (obj or {}).get("tokens") if isinstance(obj, dict) else None
    if not isinstance(t, dict) or not t.get("refresh_token") or not t.get("access_token"):
        raise ValueError("not a Codex auth.json (no tokens.refresh_token/access_token); "
                         "an API-key login has no ChatGPT plan usage")
    return {"tokens": {k: t.get(k) for k in ("id_token", "access_token", "refresh_token", "account_id")},
            "last_refresh": obj.get("last_refresh")}


DEVICE_BASE = "https://auth.openai.com/api/accounts/deviceauth"
DEVICE_PAGE = "https://auth.openai.com/codex/device"
DEVICE_REDIRECT = "https://auth.openai.com/deviceauth/callback"


def device_start():
    """Codex's `login --device-auth` flow: a code the user enters at DEVICE_PAGE. -> public info + private state."""
    r = http_json(DEVICE_BASE + "/usercode", "POST", {"User-Agent": UA}, body={"client_id": CLIENT_ID},
                  what="ChatGPT login")
    code = r.get("user_code") or r.get("usercode")
    if not r.get("device_auth_id") or not code:
        raise CollectorError("ChatGPT login did not return a code")
    return {"url": DEVICE_PAGE, "code": code, "interval": int(r.get("interval") or 5),
            "expires_at": epoch(r.get("expires_at")) or int(time.time()) + 900,
            "state": {"device_auth_id": r["device_auth_id"], "user_code": code}}


def device_poll(state):
    """None while not yet approved; the stored creds once approved. Raises on a final failure."""
    status, r = http_status(DEVICE_BASE + "/token", body=state, headers={"User-Agent": UA}, what="ChatGPT login")
    if status in (403, 404):
        return None  # not approved yet
    if status != 200 or not r.get("authorization_code"):
        raise CollectorError(f"ChatGPT login: HTTP {status} {str(r)[:120]}")
    status, t = http_status(TOKEN_URL, headers={"User-Agent": UA}, form={
        "grant_type": "authorization_code", "code": r["authorization_code"], "redirect_uri": DEVICE_REDIRECT,
        "client_id": CLIENT_ID, "code_verifier": r.get("code_verifier", "")}, what="ChatGPT login")
    if status != 200 or not t.get("refresh_token"):
        raise CollectorError(f"ChatGPT login token exchange: HTTP {status} {str(t)[:120]}")
    claims = jwt_claims(t.get("id_token", "")).get("https://api.openai.com/auth") or {}
    return {"tokens": {"id_token": t.get("id_token"), "access_token": t["access_token"],
                       "refresh_token": t["refresh_token"], "account_id": claims.get("chatgpt_account_id")},
            "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "email": jwt_claims(t.get("id_token", "")).get("email")}


def _refresh(c, persist):
    r = http_json(TOKEN_URL, "POST", {"User-Agent": UA}, body={
        "client_id": CLIENT_ID, "grant_type": "refresh_token", "refresh_token": c["tokens"]["refresh_token"],
        "scope": "openid profile email"}, what="ChatGPT token refresh")
    if not r.get("access_token"):
        raise CollectorError("ChatGPT token refresh returned no access token", login=True)
    t = dict(c["tokens"], access_token=r["access_token"])
    for k in ("refresh_token", "id_token"):
        if r.get(k):
            t[k] = r[k]
    c = dict(c, tokens=t, last_refresh=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    persist(c)
    return c


def _get(c):
    h = {"Authorization": "Bearer " + c["tokens"]["access_token"], "User-Agent": UA, "originator": "codex_cli_rs"}
    if c["tokens"].get("account_id"):
        h["ChatGPT-Account-Id"] = c["tokens"]["account_id"]
    return http_json(USAGE_URL, headers=h, what="ChatGPT wham/usage")


def _name(secs, fallback):
    return {18000: "5-hour", 604800: "Weekly"}.get(secs) or (
        f"{secs // 3600}-hour" if secs and secs < 86400 else f"{secs // 86400}-day" if secs else fallback)


def fetch(c, persist):
    exp = jwt_exp(c["tokens"]["access_token"])
    if exp is None or exp - time.time() < 600:
        c = _refresh(c, persist)
    try:
        resp = _get(c)
    except CollectorError as e:
        if not e.login:
            raise
        c = _refresh(c, persist)  # one retry with a fresh token, then give up
        resp = _get(c)
    rl = resp.get("rate_limit") or {}
    now = time.time()
    bars = []
    for key, fallback in (("primary_window", "5-hour"), ("secondary_window", "Weekly")):
        w = rl.get(key)
        if not isinstance(w, dict):
            continue
        secs = int(w.get("limit_window_seconds") or 0) or None
        reset = epoch(w.get("reset_at"))
        if reset is None and w.get("reset_after_seconds") is not None:
            reset = int(now + float(w["reset_after_seconds"]))
        bars.append({"name": _name(secs, fallback), "pct": float(w.get("used_percent") or 0),
                     "resets_at": reset, "window_s": secs})
    if not bars:
        raise CollectorError("wham/usage returned no rate-limit windows (shape changed?)")
    note = "Limit reached" if rl.get("limit_reached") else None
    return {"bars": bars, "plan": resp.get("plan_type"), "note": note}


def login_expires(c):
    return None  # not published; a dead login shows up as a refresh failure
