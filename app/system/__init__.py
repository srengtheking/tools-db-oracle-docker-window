"""
What differs between Windows and macOS, in one place. Everything else asks 'system.current' and has no 'if macOS' of its own.

    base.py       the interface, with answers that fit any POSIX system (the tests also run on Linux)
    windows.py    Windows: Explorer, drive letters, Credential Manager and Task Scheduler
    macos.py      macOS: Finder, Keychain, launchd, Application Support

No Qt here. Tests replace 'system.current' to check the other system's rules.
"""

import os
import sys

from app.system.base import System


def choose() -> System:
    if os.name == "nt":
        from app.system.windows import Windows
        return Windows()
    if sys.platform == "darwin":
        from app.system.macos import MacOS
        return MacOS()
    return System()


current = choose()
guide_os = current.guide_os


def words(text: str) -> str:
    """The same sentence with the names that this system uses: 'Windows Credential Manager' becomes 'macOS Keychain'."""
    return current.words(text)
