#!/usr/bin/env python3
"""Scan for things that look like credentials. --staged: the files git is about to commit; else every tracked file.
Exit 1 if anything is found. Used by tools/hooks/pre-commit and the GitHub check."""
import re, subprocess, sys

PATTERNS = [
    (re.compile(r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}"), "JWT"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "Anthropic token"),
    (re.compile(r"\bsk-[A-Za-z0-9]{32,}"), "API key"),
    (re.compile(r"xai-[A-Za-z0-9]{20,}"), "xAI key"),
    (re.compile(r"\"(refreshToken|refresh_token|accessToken|access_token)\"\s*:\s*\"[^\"]{20,}\""), "token in JSON"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
]
SKIP = ("tools/check_secrets.py",)


def files(staged):
    cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM"] if staged else ["git", "ls-files"]
    return [f for f in subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split() if f not in SKIP]


def main():
    bad = 0
    for f in files("--staged" in sys.argv):
        try:
            text = open(f, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for rx, what in PATTERNS:
            if rx.search(text):
                print(f"{f}: looks like a {what}")
                bad += 1
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
