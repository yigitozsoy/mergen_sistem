"""Dosyayı / klasörü kim kilitliyor? Windows Yeniden Başlatma Yöneticisi (Restart Manager) + çalışma klasörü denetimi.

Yalnızca sorar; hiçbir süreci kapatmaz (RmShutdown bağlanmaz)."""
import ctypes
import os
import uuid
from ctypes import wintypes

import psutil

MAX_FILES = 4000
ERROR_MORE_DATA = 234


class _UNIQUE(ctypes.Structure):
    _fields_ = [("pid", wintypes.DWORD), ("start", wintypes.FILETIME)]


class _INFO(ctypes.Structure):
    _fields_ = [("proc", _UNIQUE), ("app", wintypes.WCHAR * 256), ("svc", wintypes.WCHAR * 64), ("type", ctypes.c_int),
                ("status", wintypes.ULONG), ("session", wintypes.DWORD), ("restartable", wintypes.BOOL)]


def _rm(files):
    """Dosyaları açık tutan süreçler: [(pid, ad, servis)]."""
    rm = ctypes.WinDLL("rstrtmgr")
    h = wintypes.DWORD()
    key = ctypes.create_unicode_buffer(uuid.uuid4().hex, 64)
    if rm.RmStartSession(ctypes.byref(h), 0, key):
        return []
    try:
        arr = (wintypes.LPCWSTR * len(files))(*files)
        if rm.RmRegisterResources(h, len(files), arr, 0, None, 0, None):
            return []
        n = wintypes.UINT(0)
        for _try in range(4):
            need, reason = wintypes.UINT(0), wintypes.DWORD(0)
            buf = (_INFO * max(1, n.value))()
            rc = rm.RmGetList(h, ctypes.byref(need), ctypes.byref(n), buf, ctypes.byref(reason))
            if rc == 0:
                return [(b.proc.pid, b.app, b.svc) for b in buf[:n.value]]
            if rc != ERROR_MORE_DATA:
                return []
            n = wintypes.UINT(need.value + 4)
        return []
    finally:
        rm.RmEndSession(h)


def _files(path):
    if os.path.isfile(path):
        return [path], False
    out = []
    for root, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for n in names:
            out.append(os.path.join(root, n))
            if len(out) >= MAX_FILES:
                return out, True
    return out, False


def find(path):
    """→ {"path", "rows": [{pid, name, exe, service, how ("file" | "cwd" | "exe")}], "truncated", "files"}."""
    path = os.path.abspath(os.path.expandvars(path.strip().strip('"')))
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    files, cut = _files(path)
    found = {}
    for i in range(0, len(files), 500):
        for pid, app, svc in _rm(files[i:i + 500]):
            found.setdefault(pid, {"pid": pid, "name": app, "service": svc, "how": "file"})
    base = os.path.normcase(path)
    if os.path.isdir(path):
        pre = base.rstrip("\\") + "\\"
        for p in psutil.process_iter(["pid", "name", "exe"]):
            if p.info["pid"] in found or p.info["pid"] == os.getpid():
                continue
            if os.path.normcase(p.info["exe"] or "").startswith(pre):
                found[p.info["pid"]] = {"pid": p.info["pid"], "name": p.info["name"], "service": "", "how": "exe"}
                continue
            try:
                cwd = os.path.normcase(p.cwd()).rstrip("\\") + "\\"
            except (psutil.Error, OSError):
                continue
            if cwd.startswith(pre):
                found[p.info["pid"]] = {"pid": p.info["pid"], "name": p.info["name"], "service": "", "how": "cwd"}
    for r in found.values():
        r["id"] = f"pid{r['pid']}"
        try:
            pr = psutil.Process(r["pid"])
            r["created"] = pr.create_time()
            r["exe"] = pr.exe()
            r["name"] = r["name"] or pr.name()
        except (psutil.Error, OSError):
            r.setdefault("created", None)
            r["exe"] = ""
    return {"path": path, "rows": sorted(found.values(), key=lambda r: (r["name"] or "").lower()), "truncated": cut, "files": len(files)}
