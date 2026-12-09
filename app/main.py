"""Usage board: the web app. Fetches only when a page asks (no background work, no timers).

There is no password anywhere: the app relies on the reverse proxy to admit only private addresses and
the tailnet (see README, "Security model"), and Settings never shows a saved token.
"""
import hmac, json, os, secrets, threading, time

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for

from . import __version__, pace, store
from .collectors import KINDS, claude, codex, glm, grok, nous, opencode
from .collectors.common import CollectorError

ACCOUNTS = [  # order = card order
    {"id": "claude-ent", "label": "Claude Enterprise", "kind": "claude"},
    {"id": "claude-pro", "label": "Claude Pro", "kind": "claude"},
    {"id": "chatgpt", "label": "ChatGPT", "kind": "codex"},
    {"id": "grok", "label": "SuperGrok", "kind": "grok"},
    {"id": "glm", "label": "GLM", "kind": "glm"},
    {"id": "opencode", "label": "OpenCode Go", "kind": "opencode"},
    {"id": "nous", "label": "Nous Portal", "kind": "nous"},
]
KEY_KINDS = {"glm": glm, "opencode": opencode}  # a pasted API key instead of a login
BY_ID = {a["id"]: a for a in ACCOUNTS}
CACHE_SECONDS = int(os.environ.get("CACHE_SECONDS", "240"))
FRESH_MIN_SECONDS = 60          # "Fetch now" still waits this long between calls per account
TZ = os.environ.get("TZ", "UTC")
CLAUDE_LIFE = claude.LOGIN_LIFE

app = Flask(__name__)
app.secret_key = store.session_secret()
app.config.update(SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1") == "1", SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_NAME="usage_board",
                  MAX_CONTENT_LENGTH=64 * 1024)

_pending_logins = {}            # state -> {"verifier", "acc", "t"}; in memory, 15 minutes
_guard = threading.Lock()


# ---------------------------------------------------------------- figures

def _warnings(acc, rec, now):
    """Login-expiry and plan-end warnings, worked out at request time from the stored record."""
    out = []
    creds = rec.get("creds") or {}
    if acc["kind"] == "claude" and creds:
        exp = claude.login_expires(creds) or ((rec.get("login_at") or now) + CLAUDE_LIFE)
        days = (exp - now) / 86400
        when = time.strftime("%d %b", time.localtime(exp))
        if days <= 0:
            out.append({"level": "red", "text": "Login expired: log in again in Settings", "login": True})
        elif days <= 7:
            out.append({"level": "red" if days <= 2 else "amber", "login": True,
                        "text": f"Login expires {when}, {max(1, int(days))} day{'s' if int(days) != 1 else ''} left: log in again"})
    if rec.get("plan_ends"):
        try:
            end = time.mktime(time.strptime(rec["plan_ends"], "%Y-%m-%d"))
            days = (end - now) / 86400
            if days <= 7:
                out.append({"level": "red" if days <= 0 else "amber",
                            "text": ("Plan ended " if days <= 0 else "Plan ends ") + rec["plan_ends"]})
        except ValueError:
            pass
    return out


def _finish(acc, rec, res, now):
    res = dict(res, id=acc["id"], label=acc["label"])
    res["bars"] = [pace.decorate(b, now) for b in res.get("bars") or []]
    res["warnings"] = _warnings(acc, rec, now)
    res["login_at"] = rec.get("login_at")
    res["now"] = int(now)
    return res


def get_usage(acc_id, fresh=False):
    acc = BY_ID[acc_id]
    now = time.time()
    rec = store.load(acc_id)
    if not rec.get("enabled"):
        return {"id": acc_id, "label": acc["label"], "disabled": True}
    max_age = FRESH_MIN_SECONDS if fresh else CACHE_SECONDS
    cached = store.cache_get(acc_id)
    if cached and not cached.get("error") and now - cached.get("as_of", 0) < max_age:
        return _finish(acc, rec, cached, now)
    with store.lock(acc_id):
        rec = store.load(acc_id)  # again under the lock: another request may have just refreshed
        cached = store.cache_get(acc_id)
        now = time.time()
        if cached and not cached.get("error") and now - cached.get("as_of", 0) < max_age:
            return _finish(acc, rec, cached, now)
        if not rec.get("creds"):
            return _finish(acc, rec, {"bars": [], "error": "No login saved: add one in Settings", "login_needed": True}, now)

        def persist(new_creds):
            rec["creds"] = new_creds
            rec["refreshed_at"] = int(time.time())
            store.save(acc_id, rec)

        try:
            res = KINDS[acc["kind"]].fetch(rec["creds"], persist)
            res["as_of"] = int(time.time())
            store.cache_put(acc_id, res)
        except CollectorError as e:
            res = dict(cached) if cached else {"bars": []}
            res.update(error=str(e)[:300], stale=bool(cached), login_needed=e.login)
        except Exception as e:  # a bug or an unexpected shape: still only this card fails
            res = dict(cached) if cached else {"bars": []}
            res.update(error=f"{type(e).__name__}: {str(e)[:200]}", stale=bool(cached))
        return _finish(acc, rec, res, time.time())


@app.get("/")
def index():
    cards = [dict(a, enabled=store.load(a["id"]).get("enabled", False)) for a in ACCOUNTS]
    view = "detailed" if request.args.get("view") == "detailed" else "compact"  # compact = one narrow panel
    return render_template("index.html", cards=cards, tz=TZ, view=view)


@app.get("/api/usage/<acc_id>")
def api_usage(acc_id):
    if acc_id not in BY_ID:
        abort(404)
    return jsonify(get_usage(acc_id, fresh=request.args.get("fresh") == "1"))


@app.get("/api/usage")
def api_usage_all():
    return jsonify([get_usage(a["id"]) for a in ACCOUNTS])


@app.get("/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/favicon.ico")
def favicon():
    return redirect(url_for("static", filename="favicon.svg"), 301)


# ---------------------------------------------------------------- Settings: CSRF only

def _csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


app.jinja_env.globals["csrf"] = _csrf
app.jinja_env.globals["version"] = __version__


@app.before_request
def _protect_settings():
    """Every Settings form carries a token from this browser's session cookie (SameSite=Strict), so another
    website cannot make the browser post to Settings."""
    if request.method == "POST" and request.path.startswith("/settings"):
        want = session.get("csrf")
        if not want or not hmac.compare_digest(request.form.get("csrf", ""), want):  # empty == empty must not pass
            abort(400, "form expired: reload Settings and try again")
    return None


# ---------------------------------------------------------------- Settings: accounts

def _upload_json(field_file, field_text):
    f = request.files.get(field_file)
    raw = f.read() if f and f.filename else (request.form.get(field_text) or "").encode()
    if not raw.strip():
        raise ValueError("choose a file or paste its contents")
    try:
        return json.loads(raw)
    except ValueError:
        raise ValueError("that is not valid JSON")


def _mask(s):
    return "…" + str(s)[-4:] if s else ""


@app.get("/settings")
def settings():
    rows = []
    for a in ACCOUNTS:
        rec = store.load(a["id"])
        c = rec.get("creds") or {}
        if a["kind"] == "claude":
            hint, exp = _mask(c.get("refreshToken")), claude.login_expires(c) if c else None
        elif a["kind"] == "codex":
            hint, exp = (c.get("email") or _mask((c.get("tokens") or {}).get("refresh_token"))), None
        elif a["kind"] == "grok":
            hint, exp = (c.get("email") or _mask(c.get("refresh_token"))), None
        elif a["kind"] == "nous":
            hint, exp = _mask(c.get("refresh_token")), None
        else:
            hint, exp = _mask(c.get("key")), None
        rows.append(dict(a, enabled=rec.get("enabled", False), has_creds=bool(c), hint=hint, expires=exp,
                         login_at=rec.get("login_at"), refreshed_at=rec.get("refreshed_at"),
                         plan_ends=rec.get("plan_ends")))
    return render_template("settings.html", rows=rows, tz=TZ)


def _save_creds(acc_id, creds):
    with store.lock(acc_id):
        rec = store.load(acc_id)
        now = int(time.time())
        rec.update(creds=creds, saved_at=now, login_at=now, enabled=True)
        rec.pop("refreshed_at", None)
        store.save(acc_id, rec)
        store.cache_put(acc_id, {"bars": [], "as_of": 0, "error": "new login: not fetched yet"})


@app.post("/settings/<acc_id>/save")
def settings_save(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    try:
        if acc["kind"] in KEY_KINDS:
            creds = KEY_KINDS[acc["kind"]].parse_key(request.form.get("key"))
        else:
            obj = _upload_json("file", "text")
            creds = {"claude": claude, "codex": codex, "grok": grok}[acc["kind"]].parse_upload(obj)
    except ValueError as e:
        flash(f"{acc['label']}: {e}", "error")
        return redirect(url_for("settings") + "#" + acc_id)
    _save_creds(acc_id, creds)
    flash(f"{acc['label']}: saved. Use Test to check it.", "ok")
    return redirect(url_for("settings") + "#" + acc_id)


@app.post("/settings/<acc_id>/toggle")
def settings_toggle(acc_id):
    BY_ID.get(acc_id) or abort(404)
    with store.lock(acc_id):
        rec = store.load(acc_id)
        rec["enabled"] = not rec.get("enabled", False)
        store.save(acc_id, rec)
    return redirect(url_for("settings") + "#" + acc_id)


@app.post("/settings/<acc_id>/plan-ends")
def settings_plan_ends(acc_id):
    BY_ID.get(acc_id) or abort(404)
    v = (request.form.get("plan_ends") or "").strip()
    with store.lock(acc_id):
        rec = store.load(acc_id)
        rec["plan_ends"] = v or None
        store.save(acc_id, rec)
    return redirect(url_for("settings") + "#" + acc_id)


@app.post("/settings/<acc_id>/test")
def settings_test(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    if not store.load(acc_id).get("enabled"):
        flash(f"{acc['label']}: switch it on first", "error")
        return redirect(url_for("settings") + "#" + acc_id)
    store.cache_put(acc_id, {"bars": [], "as_of": 0, "error": "test"})  # force one live fetch
    r = get_usage(acc_id)
    if r.get("error"):
        flash(f"{acc['label']}: {r['error']}", "error")
    else:
        flash(f"{acc['label']}: OK, " + ", ".join(f"{b['name']} {b['pct']:.0f}%" for b in r["bars"]), "ok")
    return redirect(url_for("settings") + "#" + acc_id)


@app.post("/settings/<acc_id>/remove")
def settings_remove(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    with store.lock(acc_id):
        store.remove(acc_id)
    flash(f"{acc['label']}: login removed", "ok")
    return redirect(url_for("settings") + "#" + acc_id)


@app.get("/settings/<acc_id>/claude-login")
def claude_login(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    if acc["kind"] != "claude":
        abort(404)
    url, verifier, state = claude.login_start()
    now = time.time()
    with _guard:
        for k in [k for k, v in _pending_logins.items() if now - v["t"] > 900]:
            del _pending_logins[k]
        _pending_logins[state] = {"verifier": verifier, "acc": acc_id, "t": now}
    return render_template("claude_login.html", acc=acc, url=url, state=state)


@app.post("/settings/<acc_id>/claude-login")
def claude_login_finish(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    with _guard:
        p = _pending_logins.pop(request.form.get("state", ""), None)
    if not p or p["acc"] != acc_id:
        flash(f"{acc['label']}: that login attempt expired; start again", "error")
        return redirect(url_for("settings") + "#" + acc_id)
    try:
        creds = claude.login_finish(request.form.get("code", ""), p["verifier"], request.form["state"])
    except CollectorError as e:
        flash(f"{acc['label']}: login failed: {e}", "error")
        return redirect(url_for("settings") + "#" + acc_id)
    _save_creds(acc_id, creds)
    flash(f"{acc['label']}: logged in. Use Test to check it is the right account.", "ok")
    return redirect(url_for("settings") + "#" + acc_id)


# ---------------------------------------------------------------- Settings: link (device-code) login for ChatGPT, Grok and Nous
# The vendors' own CLI flows (`codex login --device-auth`, `grok login --device-code`). While the login page is open its
# script asks /poll every few seconds whether the user has approved, at most until the code expires. That is the only
# repeating request in the app, and only during a login.

_pending_devices = {}  # login id -> {"acc", "state", "interval", "next", "expires_at"}
DEVICE_KINDS = {"codex": codex, "grok": grok, "nous": nous}


@app.get("/settings/<acc_id>/device-login")
def device_login(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    mod = DEVICE_KINDS.get(acc["kind"]) or abort(404)
    try:
        d = mod.device_start()
    except CollectorError as e:
        flash(f"{acc['label']}: could not start the login: {e}", "error")
        return redirect(url_for("settings") + "#" + acc_id)
    lid = secrets.token_urlsafe(16)
    now = time.time()
    with _guard:
        for k in [k for k, v in _pending_devices.items() if now > v["expires_at"]]:
            del _pending_devices[k]
        _pending_devices[lid] = {"acc": acc_id, "state": d["state"], "interval": d["interval"], "next": 0,
                                 "expires_at": d["expires_at"]}
    return render_template("device_login.html", acc=acc, url=d["url"], code=d["code"], lid=lid,
                           interval=d["interval"], expires_at=d["expires_at"], tz=TZ)


@app.post("/settings/<acc_id>/device-login/poll")
def device_login_poll(acc_id):
    acc = BY_ID.get(acc_id) or abort(404)
    lid, now = request.form.get("lid", ""), time.time()
    with _guard:
        p = _pending_devices.get(lid)
        if not p or p["acc"] != acc_id or now > p["expires_at"]:
            _pending_devices.pop(lid, None)
            return {"status": "error", "message": "This login attempt has expired. Start again."}
        if now < p["next"]:
            return {"status": "pending"}
        p["next"] = now + p["interval"]
    try:
        creds = DEVICE_KINDS[acc["kind"]].device_poll(p["state"])
    except CollectorError as e:
        with _guard:
            _pending_devices.pop(lid, None)
        return {"status": "error", "message": str(e)[:300]}
    if creds is None:
        return {"status": "pending"}
    with _guard:
        if _pending_devices.pop(lid, None) is None:
            return {"status": "pending"}  # another poll already finished it
    _save_creds(acc_id, creds)
    flash(f"{acc['label']}: logged in{' as ' + creds['email'] if creds.get('email') else ''}. Use Test to check it.", "ok")
    return {"status": "done", "next": url_for("settings") + "#" + acc_id}
