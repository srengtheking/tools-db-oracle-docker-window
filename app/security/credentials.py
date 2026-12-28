"""
Passwords in the protected store of the system: Windows Credential Manager here, the macOS Keychain in keychain.py.
There is no fallback to a file: without such a store they are kept in memory until the application closes.
"""

import ctypes
import os
from ctypes import wintypes
from typing import Dict, Optional

from app import system

PREFIX = "TUFU-DB-Tools/"


class CredentialError(Exception):
    pass


class MemoryStore:
    """Keeps secrets for this session only. Used by tests, and where the system has no protected store."""
    persistent = False

    def __init__(self):
        self._data: Dict[str, str] = {}

    def get(self, name: str) -> Optional[str]:
        return self._data.get(name)

    def set(self, name: str, secret: str):
        self._data[name] = secret

    def delete(self, name: str):
        self._data.pop(name, None)


class _CREDENTIAL(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_char)), ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


class WindowsStore:
    persistent = True
    _GENERIC, _PERSIST_LOCAL, _NOT_FOUND = 1, 2, 1168

    def __init__(self, prefix: str = PREFIX):
        self.prefix = prefix
        api = ctypes.WinDLL("advapi32", use_last_error=True)
        api.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD]
        api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(_CREDENTIAL))]
        api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        api.CredFree.argtypes = [ctypes.c_void_p]
        api.CredFree.restype = None
        self._api = api

    def get(self, name: str) -> Optional[str]:
        ptr = ctypes.POINTER(_CREDENTIAL)()
        if not self._api.CredReadW(self.prefix + name, self._GENERIC, 0, ctypes.byref(ptr)):
            return None
        try:
            c = ptr.contents
            return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
        finally:
            self._api.CredFree(ptr)

    def set(self, name: str, secret: str):
        blob = secret.encode("utf-16-le")
        buf = ctypes.create_string_buffer(blob, len(blob) or 1)
        cred = _CREDENTIAL(Type=self._GENERIC, TargetName=self.prefix + name,
                           CredentialBlobSize=len(blob),
                           CredentialBlob=ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)),
                           Persist=self._PERSIST_LOCAL, UserName="oracle")
        if not self._api.CredWriteW(ctypes.byref(cred), 0):
            raise CredentialError(f"Windows Credential Manager refused the password "
                                  f"(error {ctypes.get_last_error()}).")

    def delete(self, name: str):
        if not self._api.CredDeleteW(self.prefix + name, self._GENERIC, 0):
            err = ctypes.get_last_error()
            if err != self._NOT_FOUND:
                raise CredentialError(f"Could not delete the stored password (error {err}).")


def default_store():
    make = None if os.environ.get("TUFU_MEMORY_CREDENTIALS") else system.current.credential_store()
    return make() if make else MemoryStore()
