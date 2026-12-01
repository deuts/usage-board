#!/usr/bin/env python3
"""Create the usage board's master key on the host. Stdlib only, so it runs without the app installed.

  python3 tools/init_secrets.py --key        create master.key if missing (never overwrites)

Folder: SECRETS_DIR from .env (default ~/.secrets/usage-board), mode 700, file mode 600.
Losing master.key makes the saved logins unreadable: log in again for every account.
"""
import base64, os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def secrets_dir():
    d = os.path.expanduser("~/.secrets/usage-board")
    try:
        for line in open(os.path.join(HERE, ".env")):
            if line.startswith("SECRETS_DIR="):
                d = line.split("=", 1)[1].strip()
    except OSError:
        pass
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    return d


def write(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text + "\n")


def main():
    if "--key" not in sys.argv:
        sys.exit(__doc__)
    d = secrets_dir()
    if "--key" in sys.argv:
        p = os.path.join(d, "master.key")
        if os.path.exists(p):
            print(f"{p} already exists; left as it is")
        else:
            write(p, base64.urlsafe_b64encode(os.urandom(32)).decode())  # a Fernet key
            print(f"wrote {p}")


if __name__ == "__main__":
    main()
