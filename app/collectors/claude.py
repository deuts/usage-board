"""Claude (Pro/Max/Enterprise) usage through Anthropic's undocumented GET /api/oauth/usage.

The OAuth constants were read from the Claude Code 2.1.322 binary (December 2026); if a Claude Code release
changes them, re-read them (README, "When an endpoint changes").

The refresh token rotates on every use and dies 28 days after login whatever happens, so these
credentials must be a login that nothing else uses.
"""
import base64, calendar, datetime, hashlib, secrets, time, urllib.parse

from .common import CollectorError, epoch, http_json

TOKEN_URL = "https://platform.claude.com/v1/oauth/token"
AUTHORIZE_URL = "https://claude.com/cai/oauth/authorize"          # CLAUDE_AI_AUTHORIZE_URL
REDIRECT_URI = "https://platform.claude.com/oauth/code/callback"  # MANUAL_REDIRECT_URL (the "copy this code" page)
CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"                # Claude Code's public client id
SCOPES = ["user:profile", "user:inference", "user:sessions:claude_code", "user:mcp_servers",
          "user:file_upload", "user:plugins"]                     # as on the panel's own logins, 1 Dec 2026
USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
UA = "claude-cli/2.1.322 (external, cli)"
LOGIN_LIFE = 28 * 86400


def parse_upload(obj):
    """A .credentials.json (or its claudeAiOauth part) -> stored creds."""
    o = obj.get("claudeAiOauth", obj) if isinstance(obj, dict) else None
    if not isinstance(o, dict) or not o.get("refreshToken") or not o.get("accessToken"):
        raise ValueError("not a Claude .credentials.json (no claudeAiOauth refreshToken/accessToken)")
    return {k: o[k] for k in ("accessToken", "refreshToken", "expiresAt", "refreshTokenExpiresAt",
                              "scopes", "subscriptionType") if k in o}


def login_start():
    """-> (authorise URL, verifier, state) for the paste-code PKCE flow Claude Code uses without a browser."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(24)
    q = [("code", "true"), ("client_id", CLIENT_ID), ("response_type", "code"), ("redirect_uri", REDIRECT_URI),
         ("scope", " ".join(SCOPES)), ("code_challenge", challenge), ("code_challenge_method", "S256"),
         ("state", state)]
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote), verifier, state


def login_finish(pasted, verifier, state):
    """The pasted `code#state` -> stored creds."""
    code, _, got_state = pasted.strip().partition("#")
    if not code:
        raise CollectorError("empty code")
    if got_state and got_state != state:
        raise CollectorError("the code belongs to a different login attempt; start again")
    r = http_json(TOKEN_URL, "POST", {"User-Agent": UA}, body={
        "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI, "client_id": CLIENT_ID,
        "code_verifier": verifier, "state": state}, what="Claude login")
    if not r.get("access_token"):
        raise CollectorError("Claude login returned no access token")
    now = time.time()
    c = {"accessToken": r["access_token"], "refreshToken": r.get("refresh_token"),
         "expiresAt": int((now + int(r.get("expires_in", 28800))) * 1000),
         "refreshTokenExpiresAt": int((now + int(r.get("refresh_token_expires_in") or LOGIN_LIFE)) * 1000),
         "scopes": (r.get("scope") or "").split()}
    if not c["refreshToken"]:
        raise CollectorError("Claude login returned no refresh token")
    return c


def _refresh(c, persist):
    r = http_json(TOKEN_URL, "POST", {"User-Agent": UA}, body={
        "grant_type": "refresh_token", "refresh_token": c["refreshToken"], "client_id": CLIENT_ID},
        what="Claude token refresh")
    if not r.get("access_token"):
        raise CollectorError("Claude token refresh returned no access token", login=True)
    now = time.time()
    c = dict(c, accessToken=r["access_token"], refreshToken=r.get("refresh_token") or c["refreshToken"],
             expiresAt=int((now + int(r.get("expires_in", 28800))) * 1000))
    if r.get("refresh_token_expires_in"):
        c["refreshTokenExpiresAt"] = int((now + int(r["refresh_token_expires_in"])) * 1000)
    persist(c)  # at once: the old refresh token is already dead
    return c


def fetch(c, persist):
    if (c.get("expiresAt") or 0) / 1000 - time.time() < 600:
        c = _refresh(c, persist)
    resp = http_json(USAGE_URL, headers={"Authorization": "Bearer " + c["accessToken"],
                                         "anthropic-beta": "oauth-2025-04-20", "User-Agent": UA},
                     what="Claude oauth/usage")
    bars = []
    for key, name, secs in (("five_hour", "5-hour", 18000), ("seven_day", "Weekly", 604800)):
        w = resp.get(key)
        if isinstance(w, dict) and w.get("utilization") is not None:
            bars.append({"name": name, "pct": float(w["utilization"]), "resets_at": epoch(w.get("resets_at")),
                         "window_s": secs})
    x = resp.get("extra_usage") or {}
    if x.get("monthly_limit") and (x.get("is_enabled") or not bars):
        scale = 10 ** int(x.get("decimal_places", 2))
        spent, limit = (x.get("used_credits") or 0) / scale, x["monthly_limit"] / scale
        now = datetime.datetime.now(datetime.timezone.utc)
        nxt = datetime.datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=datetime.timezone.utc)
        start = datetime.datetime(now.year, now.month, 1, tzinfo=datetime.timezone.utc)
        pct = x.get("utilization")
        bars.append({"name": "Month", "pct": float(pct if pct is not None else 100 * spent / limit),
                     "resets_at": calendar.timegm(nxt.timetuple()), "starts_at": calendar.timegm(start.timetuple()),
                     "detail": f"{spent:,.2f} / {limit:,.0f} {x.get('currency') or ''}".strip()})
    if not bars:
        raise CollectorError("oauth/usage returned no usage windows (shape changed?)")
    return {"bars": bars, "plan": c.get("subscriptionType")}


def login_expires(c):
    """Epoch seconds when this login's refresh token dies."""
    return (c.get("refreshTokenExpiresAt") or 0) / 1000 or None
