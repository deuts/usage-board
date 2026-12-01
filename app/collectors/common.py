"""Shared helpers for the collectors: one small HTTP wrapper and time parsing. Stdlib only."""
import base64, datetime, json, urllib.error, urllib.parse, urllib.request


class CollectorError(Exception):
    """A failure to show on the card. `login` is True when the fix is a new login, not a retry."""

    def __init__(self, msg, login=False):
        super().__init__(msg)
        self.login = login


def epoch(v):
    """ISO-8601 string or epoch number (seconds or ms) -> epoch seconds, None if unknown."""
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return int(v / 1000) if v > 1e11 else int(v)
    try:
        return int(datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def http_json(url, method="GET", headers=None, body=None, form=None, timeout=20, what=None):
    """Request -> parsed JSON. Errors become CollectorError with the HTTP status and at most 150 characters
    of the reply (never the request, so no token can end up in a message)."""
    h = {"Accept": "application/json", "User-Agent": "usage-board"}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        h.setdefault("Content-Type", "application/x-www-form-urlencoded")
    what = what or url.split("/")[2]
    try:
        raw = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method),
                                     timeout=timeout).read()
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")[:150]
        raise CollectorError(f"{what}: HTTP {e.code} {text}", login=e.code in (400, 401, 403)) from None
    except (urllib.error.URLError, OSError) as e:
        raise CollectorError(f"{what}: network error ({getattr(e, 'reason', e)})") from None
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError:
        raise CollectorError(f"{what}: reply was not JSON") from None


def http_status(url, method="POST", headers=None, body=None, form=None, timeout=20, what=None):
    """Like http_json, but an HTTP error reply is returned as (status, parsed body) instead of raised.
    For login polling, where "not approved yet" arrives as a 4xx. Network errors still raise. One request only."""
    h = {"Accept": "application/json", "User-Agent": "usage-board"}
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else urllib.parse.urlencode(form or {}).encode()
    h.setdefault("Content-Type", "application/json" if body is not None else "application/x-www-form-urlencoded")
    try:
        raw = urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method), timeout=timeout).read()
        try:
            return 200, json.loads(raw) if raw.strip() else {}
        except ValueError:
            return 200, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, OSError) as e:
        raise CollectorError(f"{what or url.split('/')[2]}: network error ({getattr(e, 'reason', e)})") from None


def jwt_claims(token):
    """Payload of a JWT, without a signature check (only used to read our own login's account id/email)."""
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except Exception:
        return {}


def jwt_exp(token):
    """`exp` claim of a JWT (no signature check: only used to decide when to refresh). None if not a JWT."""
    try:
        part = token.split(".")[1]
        return int(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))["exp"])
    except Exception:
        return None
