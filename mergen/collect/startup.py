"""Başlangıçta çalışanlar: Run anahtarları, Başlangıç klasörleri, oturum açılışında / önyüklemede çalışan
zamanlanmış görevler, otomatik başlayan (Windows dışı) servisler.

Aç/kapat, Görev Yöneticisi'nin kullandığı StartupApproved anahtarıyla yapılır (girdi silinmez):
12 baytlık değer, ilk bayt çift (02/06) = etkin, tek (03/07) = devre dışı; devre dışıysa 4-12. baytlar FILETIME."""
import datetime
import os
import shlex
import struct
import time
import winreg

from ..config import log_error

APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_SOURCES = [
    # (kaynak kimliği, kovan, görünüm, anahtar, StartupApproved alt anahtarı)
    ("run_user", winreg.HKEY_CURRENT_USER, 0, RUN, "Run"),
    ("run_machine", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, RUN, "Run"),
    ("run_machine32", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, RUN, "Run32"),
]
HIVE_NAME = {winreg.HKEY_CURRENT_USER: "HKEY_CURRENT_USER", winreg.HKEY_LOCAL_MACHINE: "HKEY_LOCAL_MACHINE"}


def startup_folders():
    return [("folder_user", winreg.HKEY_CURRENT_USER,
             os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")),
            ("folder_common", winreg.HKEY_LOCAL_MACHINE,
             os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                          r"Microsoft\Windows\Start Menu\Programs\StartUp"))]


def command_exe(cmd):
    """Komut satırından çalıştırılabilir dosya yolu."""
    s = os.path.expandvars(str(cmd or "").strip())
    if not s:
        return None
    if s.startswith('"'):
        end = s.find('"', 1)
        return s[1:end] if end > 0 else s.strip('"')
    low = s.lower()
    for ext in (".exe", ".bat", ".cmd", ".com", ".lnk", ".vbs", ".ps1", ".sys", ".dll"):
        i = low.find(ext)
        if i > 0:
            return s[:i + len(ext)]
    try:
        return shlex.split(s, posix=False)[0]
    except ValueError:
        return s.split(" ")[0]


def _approved(hive, sub, name):
    """True = etkin, False = devre dışı, None = kayıt yok (etkin sayılır)."""
    try:
        with winreg.OpenKey(hive, APPROVED + "\\" + sub) as k:
            val, _t = winreg.QueryValueEx(k, name)
    except OSError:
        return None
    if isinstance(val, (bytes, bytearray)) and val:
        return val[0] % 2 == 0
    return None


def _approved_time(hive, sub, name):
    try:
        with winreg.OpenKey(hive, APPROVED + "\\" + sub) as k:
            val, _t = winreg.QueryValueEx(k, name)
        if isinstance(val, (bytes, bytearray)) and len(val) >= 12 and val[0] % 2:
            ft = struct.unpack("<Q", bytes(val[4:12]))[0]
            if ft:
                return (datetime.datetime(1601, 1, 1) + datetime.timedelta(microseconds=ft // 10)).isoformat(" ", "seconds")
    except (OSError, OverflowError, struct.error):
        pass
    return None


def approved_value(enable):
    """StartupApproved için yazılacak 12 bayt (Görev Yöneticisi biçimi)."""
    if enable:
        return bytes([2]) + bytes(11)
    ft = int((time.time() + 11644473600) * 1e7)
    return bytes([3, 0, 0, 0]) + struct.pack("<Q", ft)


def _run_entries():
    rows = []
    for src, hive, view, key, sub in RUN_SOURCES:
        try:
            k = winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with k:
            i = 0
            while True:
                try:
                    name, val, _t = winreg.EnumValue(k, i)
                except OSError:
                    break
                i += 1
                if not name:
                    continue
                ok = _approved(hive, sub, name)
                regpath = HIVE_NAME[hive] + "\\" + ("SOFTWARE\\WOW6432Node" + key[8:] if sub == "Run32" else key)
                rows.append({"id": f"{src}:{name}", "name": name, "source": src, "command": str(val),
                             "exe": command_exe(val), "enabled": ok is not False,
                             "disabled_at": _approved_time(hive, sub, name),
                             "toggle": {"hive": "HKCU" if hive == winreg.HKEY_CURRENT_USER else "HKLM",
                                        "sub": sub, "name": name},
                             "location": regpath, "admin": hive == winreg.HKEY_LOCAL_MACHINE})
    return rows


def _folder_entries():
    rows = []
    for src, hive, folder in startup_folders():
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for f in names:
            p = os.path.join(folder, f)
            if f.lower() == "desktop.ini" or not os.path.isfile(p):
                continue
            target = p
            if f.lower().endswith(".lnk"):
                target = _lnk_target(p) or p
            ok = _approved(hive, "StartupFolder", f)
            rows.append({"id": f"{src}:{f}", "name": os.path.splitext(f)[0], "source": src, "command": target,
                         "exe": target, "enabled": ok is not False,
                         "disabled_at": _approved_time(hive, "StartupFolder", f),
                         "toggle": {"hive": "HKCU" if hive == winreg.HKEY_CURRENT_USER else "HKLM",
                                    "sub": "StartupFolder", "name": f},
                         "location": p, "admin": hive == winreg.HKEY_LOCAL_MACHINE})
    return rows


def _lnk_target(path):
    try:
        import pythoncom
        from win32com.shell import shell
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(path)
        target = link.GetPath(shell.SLGP_RAWPATH)[0]
        args = link.GetArguments()
        return os.path.expandvars(target) + (" " + args if args else "") if target else None
    except Exception:
        return None


def _task_entries(include_ms=False):
    """Oturum açılışında (tetikleyici 9) ya da önyüklemede (8) çalışan zamanlanmış görevler."""
    rows = []
    try:
        import win32com.client
        svc = win32com.client.Dispatch("Schedule.Service")
        svc.Connect()
    except Exception as e:
        log_error(f"startup tasks: {e!r}")
        return rows

    def walk(folder):
        try:
            tasks = folder.GetTasks(1)        # gizli görevler dahil
        except Exception:
            tasks = []
        for task in tasks:
            try:
                d = task.Definition
                kinds = [tr.Type for tr in d.Triggers]
                if 8 not in kinds and 9 not in kinds:
                    continue
                path = task.Path
                if path.lower().startswith("\\microsoft\\") and not include_ms:
                    continue                  # Windows'un kendi görevleri (Görev Yöneticisi de göstermez)
                cmd = None
                for a in d.Actions:
                    if a.Type == 0:           # TASK_ACTION_EXEC
                        cmd = (a.Path or "") + (" " + a.Arguments if a.Arguments else "")
                        break
                rows.append({"id": "task:" + path, "name": task.Name, "source": "task_boot" if 8 in kinds and 9 not in kinds
                             else "task_logon", "command": cmd, "exe": command_exe(cmd),
                             "enabled": bool(task.Enabled), "disabled_at": None, "toggle": {"task": path},
                             "location": path, "admin": True,
                             "author": d.RegistrationInfo.Author or None})
            except Exception:
                continue
        try:
            for sub in folder.GetFolders(0):
                walk(sub)
        except Exception:
            pass
    walk(svc.GetFolder("\\"))
    return rows


def _service_entries(services):
    sysroot = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    rows = []
    for s in services or []:
        if s.get("start") not in ("auto", "auto_delayed"):
            continue
        exe = s.get("exe")
        if not exe or os.path.normcase(exe).startswith(sysroot + os.sep):
            continue
        rows.append({"id": "svc:" + s["name"], "name": s.get("display") or s["name"], "source": "service",
                     "command": s.get("path"), "exe": exe, "enabled": True, "disabled_at": None, "toggle": None,
                     "location": s["name"], "admin": True})
    return rows


def collect(services=None, deep=False):
    """services: services.collect() çıktısı (verilmezse servisler başlangıç listesine eklenmez).
    deep: gelişmiş konumlar da (Autoruns gibi; salt okunur)."""
    rows = []
    for fn in (_run_entries, _folder_entries, _task_entries):
        try:
            rows += fn()
        except Exception as e:
            log_error(f"startup {fn.__name__}: {e!r}")
    rows += _service_entries(services)
    if deep:
        for fn in (lambda: advanced(services), ms_tasks):
            try:
                rows += fn()
            except Exception as e:
                log_error(f"startup advanced: {e!r}")
    for r in rows:
        r["publisher"] = None
    return rows


# ---------------------------------------------------------------------------------------------- gelişmiş konumlar
# Autoruns'un baktığı başlıca yerler (salt okunur: mergen bunları aç/kapatmaz, yalnızca gösterir / konumunu açar).
NT = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
SYS32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")


def _values(hive, key, view=0):
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as k:
            i = 0
            while True:
                try:
                    yield winreg.EnumValue(k, i)
                except OSError:
                    return
                i += 1
    except OSError:
        return


def _subkeys(hive, key, view=0):
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as k:
            i = 0
            while True:
                try:
                    yield winreg.EnumKey(k, i)
                except OSError:
                    return
                i += 1
    except OSError:
        return


def _value(hive, key, name, view=0):
    try:
        with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def resolve_dll(name):
    """"msv1_0" / "x.dll" / tam yol → var olan dosya yolu (System32'de arar)."""
    n = os.path.expandvars(str(name or "").strip().strip('"'))
    if not n:
        return None
    if os.path.isabs(n):
        return n
    if not os.path.splitext(n)[1]:
        n += ".dll"
    p = os.path.join(SYS32, n)
    return p if os.path.exists(p) else n


def _adv(rows, src, name, command, exe, location, hive=winreg.HKEY_LOCAL_MACHINE):
    rows.append({"id": f"{src}:{location}:{name}", "name": name, "source": src, "command": str(command or ""),
                 "exe": exe, "enabled": True, "disabled_at": None, "toggle": None, "location": location,
                 "admin": hive == winreg.HKEY_LOCAL_MACHINE, "advanced": True})


def advanced(services=None):
    rows = []
    hk = {winreg.HKEY_CURRENT_USER: "HKEY_CURRENT_USER", winreg.HKEY_LOCAL_MACHINE: "HKEY_LOCAL_MACHINE"}
    # RunOnce + ilke (Policies) Run anahtarları
    for src, hive, view, key in (
            ("run_once", winreg.HKEY_CURRENT_USER, 0, r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
            ("run_once", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY,
             r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
            ("run_once", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY,
             r"Software\Microsoft\Windows\CurrentVersion\RunOnce"),
            ("policy_run", winreg.HKEY_CURRENT_USER, 0,
             r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run"),
            ("policy_run", winreg.HKEY_LOCAL_MACHINE, 0,
             r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer\Run")):
        for name, val, _t in _values(hive, key, view):
            if name:
                _adv(rows, src, name, val, command_exe(val), hk[hive] + "\\" + key, hive)
    # Winlogon kabuğu / Userinit
    wl = NT + r"\Winlogon"
    for name in ("Shell", "Userinit"):
        val = _value(winreg.HKEY_LOCAL_MACHINE, wl, name)
        for part in [x.strip() for x in str(val or "").split(",") if x.strip()]:
            exe = command_exe(part)
            if exe and not os.path.isabs(exe):
                cand = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), exe)
                exe = cand if os.path.exists(cand) else os.path.join(SYS32, exe)
            _adv(rows, "winlogon", name, part, exe, "HKEY_LOCAL_MACHINE\\" + wl)
    # AppInit_DLLs (yalnızca LoadAppInit_DLLs açıkken etkili)
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        key = NT + r"\Windows"
        dlls = _value(winreg.HKEY_LOCAL_MACHINE, key, "AppInit_DLLs", view)
        for d in [x for x in str(dlls or "").replace(",", " ").split() if x]:
            _adv(rows, "appinit", os.path.basename(d), d, resolve_dll(d), "HKEY_LOCAL_MACHINE\\" + key)
    # Image File Execution Options: Debugger (bir programın yerine başkası çalışır)
    ifeo = NT + r"\Image File Execution Options"
    for sub in _subkeys(winreg.HKEY_LOCAL_MACHINE, ifeo):
        dbg = _value(winreg.HKEY_LOCAL_MACHINE, ifeo + "\\" + sub, "Debugger")
        if dbg:
            _adv(rows, "ifeo", sub, dbg, command_exe(dbg), "HKEY_LOCAL_MACHINE\\" + ifeo + "\\" + sub)
    # Active Setup (her kullanıcının ilk oturumunda bir kez)
    asu = r"SOFTWARE\Microsoft\Active Setup\Installed Components"
    for sub in _subkeys(winreg.HKEY_LOCAL_MACHINE, asu):
        stub = _value(winreg.HKEY_LOCAL_MACHINE, asu + "\\" + sub, "StubPath")
        if stub and _value(winreg.HKEY_LOCAL_MACHINE, asu + "\\" + sub, "IsInstalled") != 0:
            name = _value(winreg.HKEY_LOCAL_MACHINE, asu + "\\" + sub, "") or sub
            _adv(rows, "active_setup", str(name), stub, command_exe(stub), "HKEY_LOCAL_MACHINE\\" + asu + "\\" + sub)
    # Internet Explorer / Explorer tarayıcı yardımcı nesneleri
    bho = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Browser Helper Objects"
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        for clsid in _subkeys(winreg.HKEY_LOCAL_MACHINE, bho, view):
            dll = _value(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\InprocServer32", "", view)
            name = _value(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}", "", view) or clsid
            _adv(rows, "bho", str(name), dll or clsid, resolve_dll(dll) if dll else None,
                 "HKEY_LOCAL_MACHINE\\" + bho + "\\" + clsid)
    # Yazdırma izleyicileri (biriktirici hizmetine yüklenen DLL'ler)
    pm = r"SYSTEM\CurrentControlSet\Control\Print\Monitors"
    for sub in _subkeys(winreg.HKEY_LOCAL_MACHINE, pm):
        drv = _value(winreg.HKEY_LOCAL_MACHINE, pm + "\\" + sub, "Driver")
        if drv:
            _adv(rows, "print_monitor", sub, drv, resolve_dll(drv), "HKEY_LOCAL_MACHINE\\" + pm + "\\" + sub)
    # LSA paketleri (oturum açma / parola süzgeçleri)
    lsa = r"SYSTEM\CurrentControlSet\Control\Lsa"
    for name in ("Authentication Packages", "Notification Packages", "Security Packages"):
        val = _value(winreg.HKEY_LOCAL_MACHINE, lsa, name)
        for pkg in (val if isinstance(val, list) else [val] if val else []):
            pkg = str(pkg).strip().strip('"')
            if pkg:
                _adv(rows, "lsa", f"{pkg} ({name})", pkg, resolve_dll(pkg), "HKEY_LOCAL_MACHINE\\" + lsa)
    # Önyükleme / sistem / otomatik başlayan sürücüler
    from .services import service_exe
    svck = r"SYSTEM\CurrentControlSet\Services"
    for sub in _subkeys(winreg.HKEY_LOCAL_MACHINE, svck):
        key = svck + "\\" + sub
        typ, start = _value(winreg.HKEY_LOCAL_MACHINE, key, "Type"), _value(winreg.HKEY_LOCAL_MACHINE, key, "Start")
        if not isinstance(typ, int) or not (typ & 0x3) or start not in (0, 1, 2):
            continue
        img = _value(winreg.HKEY_LOCAL_MACHINE, key, "ImagePath") or rf"System32\drivers\{sub}.sys"
        name = _value(winreg.HKEY_LOCAL_MACHINE, key, "DisplayName") or sub
        if str(name).startswith("@"):
            name = sub
        _adv(rows, "driver", f"{name}", img, service_exe(img), "HKEY_LOCAL_MACHINE\\" + key)
    # Windows klasöründeki otomatik servisler (temel listede yalnızca Windows dışı olanlar var)
    sysroot = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    for s in services or []:
        exe = s.get("exe")
        if s.get("start") in ("auto", "auto_delayed") and exe and os.path.normcase(exe).startswith(sysroot + os.sep):
            _adv(rows, "service_win", s.get("display") or s["name"], s.get("path"), exe, s["name"])
    return rows


def ms_tasks():
    """\\Microsoft\\ altındaki oturum açılışı / önyükleme görevleri (temel listede gizli)."""
    out = []
    for r in _task_entries(include_ms=True):
        if r["location"].lower().startswith("\\microsoft\\"):
            r["source"], r["advanced"] = "task_ms", True
            r["ms_builtin"] = not r.get("exe")       # COM işleyicili Windows görevi (çalıştırılabilir yok)
            out.append(r)
    return out
