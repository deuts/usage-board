"""SuperGrok usage through the Grok CLI login: GET cli-chat-proxy.grok.com/v1/billing (undocumented).

Credentials: the auth.json a fresh `grok login` writes under an empty HOME.
The access token lives about 6 hours and is renewed through the login's OIDC issuer (auth.x.ai).
"""
import datetime, time

from .common import CollectorError, epoch, http_json, http_status, jwt_claims

BILLING = "https://cli-chat-proxy.grok.com/v1/billing?format=credits"


def parse_upload(obj):
    if not isinstance(obj, dict) or not obj:
        raise ValueError("not a Grok auth.json")
    k, o = next(iter(obj.items()))
    if not isinstance(o, dict) or not all(o.get(x) for x in ("key", "refresh_token", "oidc_issuer", "oidc_client_id")):
        raise ValueError("not a Grok CLI auth.json (needs key, refresh_token, oidc_issuer, oidc_client_id)")
    return {"key": o["key"], "refresh_token": o["refresh_token"], "expires_at": o.get("expires_at"),
            "oidc_issuer": o["oidc_issuer"], "oidc_client_id": o["oidc_client_id"], "email": o.get("email")}


ISSUER = "https://auth.x.ai"
CLIENT_ID = "b1a00492-073a-47ea-816f-4c329264a828"  # the Grok CLI's OIDC client id, as its own auth.json records it
SCOPES = "openid profile email offline_access grok-cli:access"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def device_start():
    """`grok login --device-code`: standard OAuth device flow at auth.x.ai (endpoints from its public discovery doc)."""
    r = http_json(ISSUER + "/oauth2/device/code", "POST", form={"client_id": CLIENT_ID, "scope": SCOPES},
                  what="Grok login")
    if not r.get("device_code") or not r.get("user_code"):
        raise CollectorError("Grok login did not return a code")
    return {"url": r.get("verification_uri_complete") or r.get("verification_uri"), "code": r["user_code"],
            "interval": int(r.get("interval") or 5), "expires_at": int(time.time()) + int(r.get("expires_in") or 900),
            "state": {"device_code": r["device_code"]}}


def device_poll(state):
    status, r = http_status(ISSUER + "/oauth2/token", form={"grant_type": DEVICE_GRANT, "device_code": state["device_code"],
                                                           "client_id": CLIENT_ID}, what="Grok login")
    if status == 200 and r.get("access_token") and r.get("refresh_token"):
        return {"key": r["access_token"], "refresh_token": r["refresh_token"], "oidc_issuer": ISSUER,
                "oidc_client_id": CLIENT_ID, "email": jwt_claims(r.get("id_token", "")).get("email"),
                "expires_at": datetime.datetime.fromtimestamp(time.time() + int(r.get("expires_in", 21600)),
                                                              datetime.timezone.utc).isoformat().replace("+00:00", "Z")}
    if r.get("error") in ("authorization_pending", "slow_down"):
        return None
    raise CollectorError(f"Grok login: {r.get('error') or 'HTTP ' + str(status)} {r.get('error_description') or ''}".strip())


def _refresh(c, persist):
    r = http_json(c["oidc_issuer"].rstrip("/") + "/oauth2/token", "POST", form={
        "grant_type": "refresh_token", "refresh_token": c["refresh_token"], "client_id": c["oidc_client_id"]},
        what="Grok token refresh")
    if not r.get("access_token"):
        raise CollectorError("Grok token refresh returned no access token", login=True)
    c = dict(c, key=r["access_token"], refresh_token=r.get("refresh_token") or c["refresh_token"],
             expires_at=datetime.datetime.fromtimestamp(time.time() + int(r.get("expires_in", 21600)),
                                                        datetime.timezone.utc).isoformat().replace("+00:00", "Z"))
    persist(c)
    return c


def fetch(c, persist):
    if (epoch(c.get("expires_at")) or 0) - time.time() < 600:
        c = _refresh(c, persist)
    d = http_json(BILLING, headers={"Authorization": "Bearer " + c["key"], "X-XAI-Token-Auth": "xai-grok-cli"},
                  what="Grok billing")
    cfg = (d or {}).get("config") or {}
    per = cfg.get("currentPeriod") or {}
    if cfg.get("creditUsagePercent") is None:
        if not per:
            raise CollectorError("Grok billing returned no creditUsagePercent (shape changed?)")
        cfg["creditUsagePercent"] = 0  # omitted until the new period has some use (seen right after a weekly reset)
    kind = (per.get("type") or "").replace("USAGE_PERIOD_TYPE_", "").title() or "Period"
    parts = ", ".join(f"{p.get('product')} {round(p.get('usagePercent') or 0)}%" for p in cfg.get("productUsage") or [])
    return {"bars": [{"name": kind, "pct": float(cfg["creditUsagePercent"]), "resets_at": epoch(per.get("end")),
                      "starts_at": epoch(per.get("start"))}],
            "note": parts or None}


def login_expires(c):
    return None
