"""Dosya imzası (Authenticode) — WinVerifyTrust, gömülü imza ve katalog (Windows bileşenleri) imzası.

Ağ yok: iptal denetimi kapalı + `WTD_CACHE_ONLY_URL_RETRIEVAL` (sertifika zinciri yalnızca yerel önbellekten).
Sonuç (yol, boyut, değiştirilme zamanı) anahtarıyla önbellekte. Yönetici istemez.
-> {"status": "signed" | "unsigned" | "invalid" | "untrusted" | "missing" | "error", "signer": str, "catalog": bool}"""
import ctypes
import os
import threading
from ctypes import wintypes

wintrust = ctypes.WinDLL("wintrust", use_last_error=True)
crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(a, b, c, d):
    return GUID(a, b, c, (ctypes.c_ubyte * 8)(*d))


ACTION_VERIFY_V2 = _guid(0x00AAC56B, 0xCD44, 0x11D0, (0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))


class WINTRUST_FILE_INFO(ctypes.Structure):
    _fields_ = [("cbStruct", wintypes.DWORD), ("pcwszFilePath", wintypes.LPCWSTR), ("hFile", wintypes.HANDLE),
                ("pgKnownSubject", ctypes.POINTER(GUID))]


class WINTRUST_CATALOG_INFO(ctypes.Structure):
    _fields_ = [("cbStruct", wintypes.DWORD), ("dwCatalogVersion", wintypes.DWORD),
                ("pcwszCatalogFilePath", wintypes.LPCWSTR), ("pcwszMemberTag", wintypes.LPCWSTR),
                ("pcwszMemberFilePath", wintypes.LPCWSTR), ("hMemberFile", wintypes.HANDLE),
                ("pbCalculatedFileHash", ctypes.c_void_p), ("cbCalculatedFileHash", wintypes.DWORD),
                ("pcCatalogContext", ctypes.c_void_p), ("hCatAdmin", wintypes.HANDLE)]


class WINTRUST_DATA(ctypes.Structure):
    _fields_ = [("cbStruct", wintypes.DWORD), ("pPolicyCallbackData", ctypes.c_void_p),
                ("pSIPClientData", ctypes.c_void_p), ("dwUIChoice", wintypes.DWORD),
                ("fdwRevocationChecks", wintypes.DWORD), ("dwUnionChoice", wintypes.DWORD),
                ("pInfo", ctypes.c_void_p), ("dwStateAction", wintypes.DWORD), ("hWVTStateData", wintypes.HANDLE),
                ("pwszURLReference", wintypes.LPWSTR), ("dwProvFlags", wintypes.DWORD),
                ("dwUIContext", wintypes.DWORD), ("pSignatureSettings", ctypes.c_void_p)]


class CATALOG_INFO(ctypes.Structure):
    _fields_ = [("cbStruct", wintypes.DWORD), ("wszCatalogFile", wintypes.WCHAR * 260)]


WTD_UI_NONE = 2
WTD_REVOKE_NONE = 0
WTD_CHOICE_FILE = 1
WTD_CHOICE_CATALOG = 2
WTD_STATEACTION_VERIFY = 1
WTD_STATEACTION_CLOSE = 2
WTD_REVOCATION_CHECK_NONE = 0x10
WTD_CACHE_ONLY_URL_RETRIEVAL = 0x1000
TRUST_E_NOSIGNATURE = 0x800B0100
TRUST_E_SUBJECT_FORM_UNKNOWN = 0x800B0003
TRUST_E_PROVIDER_UNKNOWN = 0x800B0001
CERT_E_UNTRUSTEDROOT = 0x800B0109
CERT_E_CHAINING = 0x800B010A
TRUST_E_BAD_DIGEST = 0x80096010
CRYPT_E_SECURITY_SETTINGS = 0x80092026
TRUST_E_EXPLICIT_DISTRUST = 0x800B0111
CERT_NAME_SIMPLE_DISPLAY_TYPE = 4
INVALID_HANDLE = ctypes.c_void_p(-1).value

wintrust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.c_void_p]
wintrust.WinVerifyTrust.restype = ctypes.c_long
wintrust.WTHelperProvDataFromStateData.argtypes = [wintypes.HANDLE]
wintrust.WTHelperProvDataFromStateData.restype = ctypes.c_void_p
wintrust.WTHelperGetProvSignerFromChain.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
wintrust.WTHelperGetProvSignerFromChain.restype = ctypes.c_void_p
wintrust.WTHelperGetProvCertFromChain.argtypes = [ctypes.c_void_p, wintypes.DWORD]
wintrust.WTHelperGetProvCertFromChain.restype = ctypes.c_void_p
wintrust.CryptCATAdminAcquireContext2.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(GUID),
                                                  wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD]
wintrust.CryptCATAdminAcquireContext2.restype = wintypes.BOOL
wintrust.CryptCATAdminCalcHashFromFileHandle2.argtypes = [wintypes.HANDLE, wintypes.HANDLE,
                                                          ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
                                                          wintypes.DWORD]
wintrust.CryptCATAdminCalcHashFromFileHandle2.restype = wintypes.BOOL
wintrust.CryptCATAdminEnumCatalogFromHash.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                                      wintypes.DWORD, ctypes.c_void_p]
wintrust.CryptCATAdminEnumCatalogFromHash.restype = wintypes.HANDLE
wintrust.CryptCATCatalogInfoFromContext.argtypes = [wintypes.HANDLE, ctypes.POINTER(CATALOG_INFO), wintypes.DWORD]
wintrust.CryptCATCatalogInfoFromContext.restype = wintypes.BOOL
wintrust.CryptCATAdminReleaseCatalogContext.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD]
wintrust.CryptCATAdminReleaseContext.argtypes = [wintypes.HANDLE, wintypes.DWORD]
crypt32.CertGetNameStringW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                       wintypes.LPWSTR, wintypes.DWORD]
crypt32.CertGetNameStringW.restype = wintypes.DWORD
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

_cache = {}
_lock = threading.Lock()


def _signer(state):
    """Doğrulama durumundan imzalayan sertifikanın görünen adı."""
    try:
        prov = wintrust.WTHelperProvDataFromStateData(state)
        if not prov:
            return ""
        sg = wintrust.WTHelperGetProvSignerFromChain(prov, 0, False, 0)
        if not sg:
            return ""
        pc = wintrust.WTHelperGetProvCertFromChain(sg, 0)
        if not pc:
            return ""
        cert = ctypes.c_void_p.from_address(pc + 8).value      # CRYPT_PROVIDER_CERT.pCert (x64)
        if not cert:
            return ""
        buf = ctypes.create_unicode_buffer(256)
        crypt32.CertGetNameStringW(cert, CERT_NAME_SIMPLE_DISPLAY_TYPE, 0, None, buf, 256)
        return buf.value
    except (OSError, ValueError):
        return ""


def _verify(choice, info):
    wd = WINTRUST_DATA()
    wd.cbStruct = ctypes.sizeof(WINTRUST_DATA)
    wd.dwUIChoice = WTD_UI_NONE
    wd.fdwRevocationChecks = WTD_REVOKE_NONE
    wd.dwUnionChoice = choice
    wd.pInfo = ctypes.cast(ctypes.pointer(info), ctypes.c_void_p)
    wd.dwStateAction = WTD_STATEACTION_VERIFY
    wd.dwProvFlags = WTD_REVOCATION_CHECK_NONE | WTD_CACHE_ONLY_URL_RETRIEVAL
    rc = wintrust.WinVerifyTrust(None, ctypes.byref(ACTION_VERIFY_V2), ctypes.byref(wd)) & 0xFFFFFFFF
    signer = _signer(wd.hWVTStateData) if rc in (0, CERT_E_UNTRUSTEDROOT, CERT_E_CHAINING) else ""
    wd.dwStateAction = WTD_STATEACTION_CLOSE
    wintrust.WinVerifyTrust(None, ctypes.byref(ACTION_VERIFY_V2), ctypes.byref(wd))
    return rc, signer


def _status(rc):
    if rc == 0:
        return "signed"
    if rc in (TRUST_E_NOSIGNATURE, TRUST_E_SUBJECT_FORM_UNKNOWN, TRUST_E_PROVIDER_UNKNOWN):
        return "unsigned"
    if rc in (CERT_E_UNTRUSTEDROOT, CERT_E_CHAINING, TRUST_E_EXPLICIT_DISTRUST):
        return "untrusted"
    if rc in (TRUST_E_BAD_DIGEST, CRYPT_E_SECURITY_SETTINGS):
        return "invalid"
    return "unsigned" if (rc >> 16) == 0x800B else "invalid"


def _catalog(path):
    """Dosyanın özeti bir Windows kataloğunda var mı: (rc, imzalayan) ya da None."""
    h = kernel32.CreateFileW(path, 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0, None)
    if not h or h == INVALID_HANDLE:
        return None
    try:
        for alg in ("SHA256", "SHA1"):
            admin = wintypes.HANDLE()
            if not wintrust.CryptCATAdminAcquireContext2(ctypes.byref(admin), None, alg, None, 0):
                continue
            try:
                n = wintypes.DWORD(0)
                wintrust.CryptCATAdminCalcHashFromFileHandle2(admin, h, ctypes.byref(n), None, 0)
                if not n.value:
                    continue
                hb = (ctypes.c_ubyte * n.value)()
                if not wintrust.CryptCATAdminCalcHashFromFileHandle2(admin, h, ctypes.byref(n), hb, 0):
                    continue
                cat = wintrust.CryptCATAdminEnumCatalogFromHash(admin, hb, n.value, 0, None)
                if not cat:
                    continue
                try:
                    ci = CATALOG_INFO()
                    ci.cbStruct = ctypes.sizeof(CATALOG_INFO)
                    if not wintrust.CryptCATCatalogInfoFromContext(cat, ctypes.byref(ci), 0):
                        continue
                    tag = "".join(f"{b:02X}" for b in hb)
                    info = WINTRUST_CATALOG_INFO()
                    info.cbStruct = ctypes.sizeof(WINTRUST_CATALOG_INFO)
                    info.pcwszCatalogFilePath = ci.wszCatalogFile
                    info.pcwszMemberTag = tag
                    info.pcwszMemberFilePath = path
                    info.hMemberFile = h
                    info.pbCalculatedFileHash = ctypes.cast(hb, ctypes.c_void_p)
                    info.cbCalculatedFileHash = n.value
                    info.hCatAdmin = admin
                    return _verify(WTD_CHOICE_CATALOG, info)
                finally:
                    wintrust.CryptCATAdminReleaseCatalogContext(admin, cat, 0)
            finally:
                wintrust.CryptCATAdminReleaseContext(admin, 0)
    finally:
        kernel32.CloseHandle(h)
    return None


def check(path):
    """Bir dosyanın imzası (önbellekli)."""
    if not path:
        return {"status": "missing", "signer": "", "catalog": False}
    path = os.path.expandvars(str(path).strip('"'))
    try:
        st = os.stat(path)
    except OSError:
        return {"status": "missing", "signer": "", "catalog": False}
    key = (os.path.normcase(path), st.st_size, st.st_mtime_ns)
    with _lock:
        hit = _cache.get(key)
    if hit is not None:
        return hit
    try:
        fi = WINTRUST_FILE_INFO()
        fi.cbStruct = ctypes.sizeof(WINTRUST_FILE_INFO)
        fi.pcwszFilePath = path
        rc, signer = _verify(WTD_CHOICE_FILE, fi)
        res = {"status": _status(rc), "signer": signer, "catalog": False}
        if res["status"] == "unsigned":
            c = _catalog(path)
            if c is not None and c[0] == 0:
                res = {"status": "signed", "signer": c[1], "catalog": True}
    except OSError:
        res = {"status": "error", "signer": "", "catalog": False}
    with _lock:
        _cache[key] = res
    return res


def is_microsoft(res):
    return res.get("status") == "signed" and (res.get("signer") or "").startswith("Microsoft")
