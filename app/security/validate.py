"""Input checks shared by everything that builds SQL, Docker or Data Pump commands."""

import re
import secrets
import string

_IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]{0,127}$")
_CONTAINER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_IMAGE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]*$")
_FILE = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]+$")


def ident(name: str, what: str = "name") -> str:
    """A plain Oracle identifier, upper-cased. Raises ValueError for anything else."""
    n = (name or "").strip()
    if not _IDENT.match(n):
        raise ValueError(f"'{name}' is not a valid Oracle {what}. Use letters, digits, _ $ #, starting with a letter.")
    return n.upper()


def quoted(name: str) -> str:
    """Quote an existing object's exact name (may be mixed case) for use in SQL."""
    if not name or '"' in name or "\x00" in name or len(name) > 128:
        raise ValueError(f"Invalid object name: {name!r}")
    return f'"{name}"'


def literal(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def container_name(name: str) -> str:
    n = (name or "").strip()
    if not _CONTAINER.match(n):
        raise ValueError(f"'{name}' is not a valid container name. Use letters, digits, _ . -")
    return n


def image_ref(ref: str) -> str:
    r = (ref or "").strip()
    if not _IMAGE.match(r):
        raise ValueError(f"'{ref}' is not a valid image name.")
    return r


def file_name(name: str) -> str:
    """A bare file name: no folders, no '..'."""
    n = (name or "").strip()
    if not _FILE.match(n) or n in (".", ".."):
        raise ValueError(f"'{name}' is not a valid file name.")
    return n


def oracle_password(pwd: str) -> str:
    """Oracle passwords go inside double quotes, so quotes and control characters are refused."""
    if not pwd or len(pwd.encode("utf-8")) > 30:
        raise ValueError("The password must be 1 to 30 characters long.")
    if re.search(r'["\x00-\x1f]', pwd):
        raise ValueError('The password cannot contain " or control characters.')
    return pwd


def generate_password(length: int = 16) -> str:
    """Random password that satisfies Oracle's complexity rule and survives shell-based image scripts."""
    alphabet = string.ascii_letters + string.digits + "_"
    while True:
        p = secrets.choice(string.ascii_letters) + "".join(secrets.choice(alphabet) for _ in range(length - 1))
        if (any(c.islower() for c in p) and any(c.isupper() for c in p)
                and sum(c.isdigit() for c in p) >= 2 and "_" in p):
            return p
