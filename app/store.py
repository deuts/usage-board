"""Per-account records, encrypted at rest, plus the per-account refresh lock and the figures cache.

data/accounts/<id>.enc  Fernet-encrypted JSON: {"enabled", "creds", "login_at", "saved_at", "plan_ends"}
data/cache/<id>.json    last fetched figures (usage percentages only, no credentials)
data/locks/<id>.lock    file lock held around refresh-then-fetch
The Fernet key is <SECRETS_DIR>/master.key, mounted read-only from outside the app folder.
"""
import contextlib, fcntl, hashlib, hmac, json, os, threading

from cryptography.fernet import Fernet, InvalidToken

DATA = os.environ.get("DATA_DIR", "/data")
SECRETS = os.environ.get("SECRETS_DIR", "/run/usage-board")
_locks = {}
_locks_guard = threading.Lock()


def _key():
    return open(os.path.join(SECRETS, "master.key"), "rb").read().strip()


def session_secret():
    """Cookie-signing key derived from the master key, so there is one secret to keep."""
    return hmac.new(_key(), b"usage-board session cookie", hashlib.sha256).digest()


def _path(kind, acc_id, ext):
    d = os.path.join(DATA, kind)
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, acc_id + ext)


def _write(path, data):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def load(acc_id):
    try:
        raw = open(_path("accounts", acc_id, ".enc"), "rb").read()
    except FileNotFoundError:
        return {"enabled": False, "creds": None}
    try:
        return json.loads(Fernet(_key()).decrypt(raw))
    except InvalidToken:
        raise RuntimeError(f"cannot decrypt {acc_id}: master.key differs from the one it was saved with")


def save(acc_id, rec):
    _write(_path("accounts", acc_id, ".enc"), Fernet(_key()).encrypt(json.dumps(rec).encode()))


def remove(acc_id):
    for kind, ext in (("accounts", ".enc"), ("cache", ".json")):
        with contextlib.suppress(FileNotFoundError):
            os.remove(_path(kind, acc_id, ext))


@contextlib.contextmanager
def lock(acc_id):
    """One refresher per account: a thread lock (this process) and a file lock (any other process)."""
    with _locks_guard:
        t = _locks.setdefault(acc_id, threading.Lock())
    with t, open(_path("locks", acc_id, ".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def cache_get(acc_id):
    try:
        return json.load(open(_path("cache", acc_id, ".json")))
    except (OSError, ValueError):
        return None


def cache_put(acc_id, result):
    _write(_path("cache", acc_id, ".json"), json.dumps(result).encode())
