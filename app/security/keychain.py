"""
Passwords in the login Keychain of macOS, through the Security framework. The 'security' command is not used,
because a password in its arguments could be read by other programs.
"""

import ctypes
import ctypes.util
from typing import Dict, Optional

from app.security.credentials import PREFIX, CredentialError

_UTF8, _NOT_FOUND, _DUPLICATE = 0x08000100, -25300, -25299


class KeychainStore:
    persistent = True

    def __init__(self, prefix: str = PREFIX):
        self.service = prefix.rstrip("/")
        cf = self._cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
        sec = self._sec = ctypes.CDLL(ctypes.util.find_library("Security"))
        ref, index = ctypes.c_void_p, ctypes.c_long
        for lib, name, result, args in (
                (cf, "CFStringCreateWithBytes", ref, [ref, ctypes.c_char_p, index, ctypes.c_uint32, ctypes.c_bool]),
                (cf, "CFDataCreate", ref, [ref, ctypes.c_char_p, index]), (cf, "CFDataGetLength", index, [ref]), (cf, "CFDataGetBytePtr", ref, [ref]),
                (cf, "CFDictionaryCreateMutable", ref, [ref, index, ref, ref]), (cf, "CFDictionarySetValue", None, [ref, ref, ref]), (cf, "CFRelease", None, [ref]),
                (sec, "SecItemAdd", ctypes.c_int32, [ref, ref]), (sec, "SecItemUpdate", ctypes.c_int32, [ref, ref]),
                (sec, "SecItemDelete", ctypes.c_int32, [ref]), (sec, "SecItemCopyMatching", ctypes.c_int32, [ref, ctypes.POINTER(ref)])):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, args

    def _const(self, name: str, lib=None):
        return ctypes.c_void_p.in_dll(lib or self._sec, name)

    def _string(self, text: str):
        raw = text.encode("utf-8")
        return self._cf.CFStringCreateWithBytes(None, raw, len(raw), _UTF8, False)

    def _dict(self, values: Dict[str, object]):
        """values: name of a constant -> str, bytes, or the name of another constant in a tuple. The caller releases the result."""
        cf = self._cf
        d = cf.CFDictionaryCreateMutable(None, 0, ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks")),
                                         ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks")))
        for key, value in values.items():
            if isinstance(value, tuple):
                cf.CFDictionarySetValue(d, self._const(key), self._const(value[0], cf if value[0].startswith("kCF") else None))
                continue
            v = cf.CFDataCreate(None, value, len(value)) if isinstance(value, bytes) else self._string(value)
            cf.CFDictionarySetValue(d, self._const(key), v)
            cf.CFRelease(v)
        return d

    def _which(self, name: str) -> Dict[str, object]:
        return {"kSecClass": ("kSecClassGenericPassword",), "kSecAttrService": self.service, "kSecAttrAccount": name}

    def _call(self, fn, *dicts) -> int:
        refs = [self._dict(d) for d in dicts]
        try:
            return fn(*refs)
        finally:
            for r in refs:
                self._cf.CFRelease(r)

    def get(self, name: str) -> Optional[str]:
        out = ctypes.c_void_p()
        code = self._call(lambda q: self._sec.SecItemCopyMatching(q, ctypes.byref(out)),
                          {**self._which(name), "kSecReturnData": ("kCFBooleanTrue",), "kSecMatchLimit": ("kSecMatchLimitOne",)})
        if code or not out.value:       # not saved, or the user did not allow it: both mean that there is no password to use
            return None
        try:
            return ctypes.string_at(self._cf.CFDataGetBytePtr(out), self._cf.CFDataGetLength(out)).decode("utf-8")
        finally:
            self._cf.CFRelease(out)

    def set(self, name: str, secret: str):
        data = {"kSecValueData": secret.encode("utf-8")}
        code = self._call(lambda q: self._sec.SecItemAdd(q, None), {**self._which(name), "kSecAttrLabel": f"{self.service}: {name}", **data})
        if code == _DUPLICATE:
            code = self._call(self._sec.SecItemUpdate, self._which(name), data)
        if code:
            raise CredentialError(f"The macOS Keychain refused the password (error {code}).")

    def delete(self, name: str):
        code = self._call(self._sec.SecItemDelete, self._which(name))
        if code not in (0, _NOT_FOUND):
            raise CredentialError(f"Could not delete the stored password (error {code}).")
