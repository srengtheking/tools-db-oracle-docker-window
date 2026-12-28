"""Fails when a tracked file looks like a password, a private key, a certificate with key, a dump or a user's settings."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = re.compile(r"\.(pfx|p12|pvk|snk|key|dmp|dmp\.gz|exe|msi)$|(^|/)(settings|credentials|config)\.json$|\.env$", re.I)
TEXT = [
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |ENCRYPTED |OPENSSH )?PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    # In program code only; the tests use invented passwords
    ("password in code", re.compile(r"""(?i)\b(?:password|passwd|pwd|secret)["']?\s*[:=]\s*["'](?=[^"']*\d)(?=[^"']*[A-Za-z])[^"'\s{}<>*%$]{6,}["']""")),
    ("password in a connect string", re.compile(r"(?i)\b(?:system|sys)/(?!<|\*|\{|password)[A-Za-z0-9_#$]{4,}@")),
]


def main() -> int:
    names = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    bad = []
    for name in filter(None, names):
        path = ROOT / name
        if FILES.search(name):
            bad.append(f"{name}: this kind of file must not be in Git")
        if not path.is_file() or path.stat().st_size > 2_000_000 or name == "scripts/check_secrets.py":
            continue
        text = path.read_bytes().decode("utf-8", "ignore")
        for what, pattern in TEXT:
            if what.startswith("password") and (name.startswith("tests/") or name.endswith(".md")):
                continue
            for m in pattern.finditer(text):
                bad.append(f"{name}:{text.count(chr(10), 0, m.start()) + 1}: {what}")    # the value itself is never printed
    print("\n".join(bad) or f"No secrets found in {len(names) - 1} files.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
