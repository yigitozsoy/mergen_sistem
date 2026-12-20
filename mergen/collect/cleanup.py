"""Güvenli temizlik: geçici dosyalar / önbellekler, eski sürücü paketleri ve kaldırılmış programların olası artık
klasörleri. Tarama salt okunur; silme yalnızca arayüzde önizleme + onaydan sonra.

Kurallar:
- Önbellek / geçici dosyalar kalıcı silinir (Geri Dönüşüm Kutusu'na atmak yer açmaz) ama yalnızca 24 saatten eski
  dosyalar ve kilitli olanlar atlanır. Tarayıcı önbelleği tarayıcı açıkken temizlenmez.
- Artık klasörler **Geri Dönüşüm Kutusu'na** taşınır (geri alınabilir); tahmin olduğu için hiçbiri varsayılan seçili değil.
- Eski sürücü paketi `pnputil /delete-driver oemNN.inf` (zorlamasız: kullanımdaysa Windows reddeder).
- Yönetici isteyenler tek bir yükseltilmiş PowerShell betiğiyle; betik onay penceresinde aynen gösterilir."""
import base64
import ctypes
import glob
import os
import re
import time
import winreg
from ctypes import wintypes

from ..config import log_error

ENV = os.environ.get
WIN = ENV("SystemRoot", r"C:\Windows")
LAD = ENV("LOCALAPPDATA", "")
AGE = 24 * 3600
BROWSERS = {
    "chrome": (r"Google\Chrome\User Data", "chrome.exe"),
    "edge": (r"Microsoft\Edge\User Data", "msedge.exe"),
    "brave": (r"BraveSoftware\Brave-Browser\User Data", "brave.exe"),
    "opera": (r"Opera Software\Opera Stable", "opera.exe"),
}


def _browser_dirs(base):
    out = []
    root = os.path.join(LAD, base)
    for prof in glob.glob(os.path.join(root, "*")) + [root]:
        for sub in (r"Cache\Cache_Data", "Code Cache", "GPUCache", r"Service Worker\CacheStorage"):
            p = os.path.join(prof, sub)
            if os.path.isdir(p):
                out.append(p)
    return out


def categories():
    """[{key, paths, admin, age, patterns, proc, service, note}] — `paths` klasör; `patterns` ise dosya kalıbı."""
    c = [
        {"key": "user_temp", "paths": [ENV("TEMP", os.path.join(LAD, "Temp"))], "age": AGE},
        {"key": "crash_dumps", "paths": [os.path.join(LAD, "CrashDumps")]},
        {"key": "wer_user", "paths": [os.path.join(LAD, r"Microsoft\Windows\WER\ReportArchive"),
                                      os.path.join(LAD, r"Microsoft\Windows\WER\ReportQueue")]},
        {"key": "shader_cache", "paths": [os.path.join(LAD, "D3DSCache"), os.path.join(LAD, r"NVIDIA\DXCache"),
                                          os.path.join(LAD, r"NVIDIA\GLCache"), os.path.join(LAD, r"AMD\DxCache"),
                                          os.path.join(LAD, r"AMD\DxcCache"), os.path.join(LAD, r"Intel\ShaderCache")]},
        {"key": "thumbcache", "patterns": [os.path.join(LAD, r"Microsoft\Windows\Explorer\thumbcache_*.db"),
                                           os.path.join(LAD, r"Microsoft\Windows\Explorer\iconcache_*.db")]},
        {"key": "dev_pip", "paths": [os.path.join(LAD, r"pip\cache")]},
        {"key": "dev_uv", "paths": [os.path.join(LAD, r"uv\cache")]},
        {"key": "dev_npm", "paths": [os.path.join(LAD, "npm-cache")]},
        {"key": "dev_nuget", "paths": [os.path.join(LAD, r"NuGet\v3-cache"), os.path.join(LAD, r"NuGet\plugins-cache")]},
        {"key": "dev_cargo", "paths": [os.path.join(ENV("USERPROFILE", ""), r".cargo\registry\cache")]},
    ]
    for key, (base, proc) in BROWSERS.items():
        d = _browser_dirs(base)
        if d:
            c.append({"key": "browser_" + key, "paths": d, "proc": proc})
    c += [
        {"key": "win_temp", "paths": [os.path.join(WIN, "Temp")], "admin": True, "age": AGE},
        {"key": "wu_download", "paths": [os.path.join(WIN, r"SoftwareDistribution\Download")], "admin": True,
         "service": ["wuauserv", "bits"]},
        {"key": "delivery_opt", "paths": [os.path.join(WIN, r"ServiceProfiles\NetworkService\AppData\Local\Microsoft"
                                                            r"\Windows\DeliveryOptimization\Cache")],
         "admin": True, "service": ["dosvc"]},
        {"key": "wer_system", "paths": [os.path.join(ENV("ProgramData", r"C:\ProgramData"),
                                                     r"Microsoft\Windows\WER\ReportArchive"),
                                        os.path.join(ENV("ProgramData", r"C:\ProgramData"),
                                                     r"Microsoft\Windows\WER\ReportQueue")], "admin": True},
    ]
    for x in c:
        x.setdefault("paths", [])
        x.setdefault("patterns", [])
        x.setdefault("admin", False)
        x.setdefault("age", 0)
    return c


def _walk(path, min_age, now, cancel=None):
    """(toplam bayt, dosya sayısı, eski dosyalar listesi [yol]) — erişilemeyenler atlanır."""
    size = n = 0
    files = []
    stack = [path]
    while stack:
        if cancel and cancel():
            break
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if min_age and now - st.st_mtime < min_age:
                    continue
                size += st.st_size
                n += 1
                files.append(e.path)
    return size, n, files


def running(proc):
    import psutil
    proc = proc.lower()
    for p in psutil.process_iter(["name"]):
        if (p.info.get("name") or "").lower() == proc:
            return True
    return False


def scan(cancel=None):
    """Kategori başına boyut: [{id, key, size, files, admin, paths, busy, readable, file_list}]."""
    now = time.time()
    rows = []
    for c in categories():
        size = n = 0
        file_list = []
        readable = True
        for p in c["paths"]:
            if not os.path.isdir(p):
                continue
            try:
                os.listdir(p)
            except PermissionError:
                readable = False
                continue
            s, k, fl = _walk(p, c["age"], now, cancel)
            size, n = size + s, n + k
            file_list += fl
        for pat in c["patterns"]:
            for f in glob.glob(pat):
                try:
                    size += os.path.getsize(f)
                    n += 1
                    file_list.append(f)
                except OSError:
                    pass
        busy = bool(c.get("proc")) and running(c["proc"])
        if size or not readable or c["admin"]:
            rows.append({"id": c["key"], "key": c["key"], "size": size, "files": n, "admin": c["admin"],
                         "paths": [p for p in c["paths"] if os.path.isdir(p)] + c["patterns"], "busy": busy,
                         "readable": readable, "file_list": file_list, "age": c["age"],
                         "service": c.get("service") or []})
    rr = recycle_bin()
    if rr and rr[0]:
        rows.append({"id": "recycle", "key": "recycle", "size": rr[0], "files": rr[1], "admin": False, "paths": [],
                     "busy": False, "readable": True, "file_list": [], "age": 0, "service": []})
    return rows


def delete_files(files, min_age=0):
    """Kullanıcı kapsamındaki dosyaları siler (kilitliler atlanır), sonra boş kalan klasörleri. -> (bayt, adet)."""
    freed = n = 0
    now = time.time()
    dirs = set()
    for f in files:
        try:
            st = os.stat(f)
            if min_age and now - st.st_mtime < min_age:
                continue
            os.remove(f)
            freed += st.st_size
            n += 1
            dirs.add(os.path.dirname(f))
        except OSError:
            continue
    for d in sorted(dirs, key=len, reverse=True):
        try:
            os.removedirs(d)            # yalnızca boşsa; kök kategori klasörüne kadar çıkar, dolu olanda durur
        except OSError:
            pass
    return freed, n


# ---- Geri Dönüşüm Kutusu
class SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def recycle_bin():
    try:
        info = SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(SHQUERYRBINFO)
        if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
            return None
        return info.i64Size, info.i64NumItems
    except OSError:
        return None


def empty_recycle_bin():
    SHERB_NOCONFIRMATION, SHERB_NOPROGRESSUI, SHERB_NOSOUND = 1, 2, 4
    return ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI |
                                                    SHERB_NOSOUND) in (0, -2147418113)


def to_recycle_bin(paths):
    """Dosya / klasörleri Geri Dönüşüm Kutusu'na taşır (SHFileOperation FOF_ALLOWUNDO). -> başarılı mı."""
    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]
    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI = 3, 4, 0x10, 0x40, 0x400
    src = "".join(os.path.abspath(p) + "\0" for p in paths) + "\0"
    op = SHFILEOPSTRUCTW(None, FO_DELETE, src, None, FOF_SILENT | FOF_NOCONFIRMATION | FOF_ALLOWUNDO | FOF_NOERRORUI,
                         False, None, None)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return rc == 0 and not op.fAnyOperationsAborted


# ---- yönetici betiği
def admin_script(rows):
    """Seçilen yönetici kategorileri için PowerShell betiği (kullanıcıya aynen gösterilir)."""
    from ..actions import ps_quote
    lines = ["$ErrorActionPreference = 'SilentlyContinue'", "$cut = (Get-Date).AddDays(-1)"]
    for r in rows:
        svcs = r.get("service") or []
        for s in svcs:
            lines.append(f"Stop-Service -Name {ps_quote(s)} -Force")
        for p in r["paths"]:
            age = " | Where-Object { $_.LastWriteTime -lt $cut }" if r.get("age") else ""
            lines.append(f"Get-ChildItem -LiteralPath {ps_quote(p)} -Recurse -Force -File{age} | "
                         f"Remove-Item -Force")
            lines.append(f"Get-ChildItem -LiteralPath {ps_quote(p)} -Recurse -Force -Directory | "
                         f"Sort-Object {{ $_.FullName.Length }} -Descending | "
                         f"Where-Object {{ -not (Get-ChildItem -LiteralPath $_.FullName -Force) }} | Remove-Item -Force")
        for s in svcs:
            lines.append(f"Start-Service -Name {ps_quote(s)}")
    return "\n".join(lines)


def driver_script(infs):
    return "\n".join(f"pnputil.exe /delete-driver {i}" for i in infs if re.fullmatch(r"oem\d+\.inf", i, re.I))


def run_admin(script):
    """Betiği tek UAC ile çalıştırır (EncodedCommand: tırnak sorunu yok). -> (başarılı mı, kod)."""
    from ..actions import run_elevated
    ps = os.path.join(WIN, r"System32\WindowsPowerShell\v1.0\powershell.exe")
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return run_elevated(ps, f"-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand {enc}")


# ---------------------------------------------------------------------------------------------- eski sürücüler
def _read_inf(path):
    try:
        raw = open(path, "rb").read(200_000)
    except OSError:
        return ""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    return raw.decode("utf-8-sig", "replace") if raw[:3] == b"\xef\xbb\xbf" else raw.decode("mbcs", "replace")


def inf_info(text):
    """[Version] bölümünden sağlayıcı, sınıf, sürücü sürümü ve tarihi."""
    strings = {}
    m = re.search(r"^\s*\[Strings\](.*?)(?=^\s*\[|\Z)", text, re.S | re.M | re.I)
    if m:
        for ln in m.group(1).splitlines():
            k, _, v = ln.partition("=")
            if v:
                strings[k.strip().lower()] = v.split(";")[0].strip().strip('"')

    def val(name):
        mm = re.search(rf"^\s*{name}\s*=\s*([^;\r\n]+)", text, re.M | re.I)
        if not mm:
            return ""
        v = mm.group(1).strip().strip('"')
        return re.sub(r"%([^%]+)%", lambda x: strings.get(x.group(1).lower(), x.group(0)), v)
    dv = val("DriverVer")
    date, _, ver = dv.partition(",")
    return {"provider": val("Provider"), "class": val("Class"), "date": date.strip(), "version": ver.strip()}


def _vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def old_drivers(in_use):
    """Aynı özgün adlı (ör. nvlti.inf) birden çok paket varsa, kullanılmayan ve daha yenisi olanlar.
    in_use: aygıtların kullandığı oemNN.inf adları (küçük harf)."""
    groups = {}
    base = r"SYSTEM\DriverDatabase\DriverInfFiles"
    for path in glob.glob(os.path.join(WIN, "INF", "oem*.inf")):
        oem = os.path.basename(path).lower()
        orig = None
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base + "\\" + oem) as k:
                v = winreg.QueryValueEx(k, "")[0]
                pkg = v[0] if isinstance(v, list) and v else str(v)
                orig = pkg.split(".inf_")[0] + ".inf"
                folder = os.path.join(WIN, r"System32\DriverStore\FileRepository", pkg)
        except OSError:
            continue
        info = inf_info(_read_inf(path))
        try:
            size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _d, fs in os.walk(folder) for f in fs)
        except OSError:
            size = 0
        groups.setdefault((orig.lower(), info["provider"].lower()), []).append(
            {"id": oem, "inf": oem, "original": orig, "folder": folder, "size": size, **info})
    out = []
    for (_orig, _prov), pk in groups.items():
        if len(pk) < 2:
            continue
        pk.sort(key=lambda d: _vt(d["version"]), reverse=True)
        newest = pk[0]
        for d in pk[1:]:
            if d["inf"] in in_use or _vt(d["version"]) >= _vt(newest["version"]):
                continue
            d["newer"] = newest["version"]
            out.append(d)
    out.sort(key=lambda d: -d["size"])
    return out


def drivers_in_use():
    from . import wmi
    return {str(r.get("InfName") or "").lower() for r in
            wmi.query("SELECT InfName FROM Win32_PnPSignedDriver", quiet=True) if r.get("InfName")}


# ---------------------------------------------------------------------------------------------- artık klasörler
SKIP = {"microsoft", "windows", "windowsapps", "common files", "packages", "temp", "microsoft.net", "internet explorer",
        "windows defender", "windows mail", "windows media player", "windows nt", "windows photo viewer",
        "windowspowershell", "windows security", "windows sidebar", "modifiableswindowsapps", "reference assemblies",
        "msbuild", "uninstall information", "dotnet", "application data", "desktop", "documents", "start menu",
        "templates", "package cache", "regid.1991-06.com.microsoft", "ssh", "usoshared", "usoprivate", "comms",
        "connecteddevicesplatform", "d3dscache", "crashdumps", "programs", "publishers", "virtualstore", "history",
        "placeholdertilelogofolder", "peerdistrepub", "softwaredistribution", "ssl", "pip", "npm", "npm-cache",
        "python", "mozilla", "google", "nvidia", "nvidia corporation", "intel", "amd", "realtek", "mergen", "bediz",
        "tamga", "kamug", "yazit", "erk", "claude", "claude code", "anthropic", "github desktop", "jetbrains",
        "fontcache", "identities", "iconcache", "ms-playwright", "deliveryoptimization", "device stage",
        "default", "all users", "desktop.ini", "oem", "packages\\", "sun", "java", "gnupg", "cache", "logs",
        "toast", "uwp", "wsl", "docker", "containers"}


GENERIC = {"app", "apps", "inc", "corp", "corporation", "llc", "ltd", "gmbh", "software", "technologies", "the",
           "and", "for", "updater", "update", "launcher", "studio", "data", "files", "com", "net", "org", "dev",
           "client", "desktop", "tools", "tool", "service", "services", "helper", "shared", "common", "user", "local",
           "cache", "ide", "repack", "setup", "installer", "program", "programs", "co", "systems", "web", "view",
           "webview", "games", "game", "free", "pro", "lite", "version", "beta", "plus", "edition", "group", "labs",
           "studios", "player", "manager", "center", "centre", "driver", "drivers", "suite", "cloud", "online"}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def tokens(s):
    """"ANSYS Inc" → {"ansys"}; "ModrinthApp" → {"modrinth"}; "com.adobe.dunamis" → {"adobe", "dunamis"}."""
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(s or ""))
    return {w for w in re.findall(r"[a-z]{3,}", s.lower()) if w not in GENERIC}


def leftovers(programs, extra_paths=()):
    """Program Files / AppData / ProgramData'daki, kurulu hiçbir programa uymayan üst düzey klasörler (tahmin).
    programs: programs.collect() çıktısı; extra_paths: çalışan süreç / servis / başlangıç exe yolları."""
    names = set()
    words = set()
    locs = set()
    for p in programs:
        for f in (p.get("name"), p.get("publisher"), p.get("id"), p.get("package")):
            n = _norm(f)
            if len(n) >= 3:
                names.add(n)
            words |= tokens(f)
        if p.get("location"):
            words |= tokens(os.path.basename(str(p["location"]).rstrip("\\/")))
        for f in (p.get("location"), p.get("icon"), p.get("uninstall")):
            if f:
                locs.add(os.path.normcase(os.path.expandvars(str(f).strip('"'))))
    user = tokens(ENV("USERNAME", ""))
    path_noise = {"users", "appdata", "roaming", "windows", "system", "microsoft", "programdata", "bin", "lib"} | user
    for e in extra_paths:
        if e:
            locs.add(os.path.normcase(str(e)))
            for part in os.path.dirname(str(e)).split(os.sep)[1:6]:    # kısayol / kayıt yollarındaki klasör adları
                words |= tokens(part) - path_noise
    roots = [("pf", ENV("ProgramFiles")), ("pf86", ENV("ProgramFiles(x86)")), ("pd", ENV("ProgramData")),
             ("roam", ENV("APPDATA")), ("local", LAD), ("locprog", os.path.join(LAD, "Programs"))]
    now = time.time()
    out = []
    for rk, root in roots:
        if not root or not os.path.isdir(root):
            continue
        try:
            entries = list(os.scandir(root))
        except OSError:
            continue
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False) or e.name.startswith((".", "{")):
                    continue
            except OSError:
                continue
            low = e.name.lower()
            if low in SKIP or low.startswith(("microsoft", "windows", "package")):
                continue
            n = _norm(e.name)
            if len(n) < 3:
                continue
            pc = os.path.normcase(e.path)
            if any(loc.startswith(pc + os.sep) or loc == pc for loc in locs):
                continue
            if any(n in nm or nm in n for nm in names if len(nm) >= 4 and len(n) >= 4):
                continue
            tk = tokens(e.name)
            if not tk or tk & words:          # bir kurulu programla ortak sözcük: artık sayma
                continue
            if has_uninstaller(e.path):
                continue
            s, k, _f = _walk(e.path, 0, now)
            try:
                mt = max((os.path.getmtime(e.path),))
            except OSError:
                mt = 0
            out.append({"id": e.path, "path": e.path, "name": e.name, "root": rk, "size": s, "files": k,
                        "modified": time.strftime("%Y-%m-%d", time.localtime(mt)) if mt else "",
                        "admin": rk in ("pf", "pf86", "pd")})
    out.sort(key=lambda r: -r["size"])
    return out


def _uninstall_paths():
    """Tüm Uninstall kayıtlarının (gizli / SystemComponent olanlar dahil) yolları."""
    out = set()
    key = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive, view in ((winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE,
                       winreg.KEY_WOW64_32KEY), (winreg.HKEY_CURRENT_USER, 0)):
        try:
            k = winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(k, sub) as sk:
                        for name in ("InstallLocation", "DisplayIcon", "UninstallString", "InstallSource"):
                            try:
                                v = str(winreg.QueryValueEx(sk, name)[0]).strip()
                            except OSError:
                                continue
                            from .startup import command_exe
                            exe = command_exe(v) if name in ("DisplayIcon", "UninstallString") else v.strip('"')
                            if exe:
                                out.add(exe.split(",")[0])
                except OSError:
                    continue
    return out


def _shortcut_targets():
    """Başlat menüsü kısayollarının hedefleri (kurulu ama kaydı olmayan programlar için)."""
    from .startup import _lnk_target, command_exe
    out = set()
    for root in (os.path.join(ENV("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
                 os.path.join(ENV("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs")):
        for f in glob.glob(os.path.join(root, "**", "*.lnk"), recursive=True):
            tg = _lnk_target(f)
            if tg:
                exe = command_exe(tg)
                if exe:
                    out.add(exe)
    return out


def extra_known_paths():
    """Çalışan süreçlerin exe yolları + tüm Uninstall kayıtları + Başlat menüsü kısayolları (artık sayılmasınlar).
    COM gerektirir (kısayol çözümü): çağıran iş parçacığında CoInitialize yapılmış olmalı."""
    import psutil
    out = set()
    for p in psutil.process_iter(["exe"]):
        if p.info.get("exe"):
            out.add(p.info["exe"])
    for fn in (_uninstall_paths, _shortcut_targets):
        try:
            out |= fn()
        except Exception as e:
            log_error(f"cleanup known paths: {e!r}")
    return out


def has_uninstaller(path):
    """Klasörde (ya da bir alt düzeyde) kaldırıcı var mı — varsa program büyük olasılıkla kurulu."""
    pats = ("unins*.exe", "uninstall*.exe", "uninst*.exe", "Update.exe")
    for d in [path] + glob.glob(os.path.join(path, "*", "")):
        for pat in pats:
            if glob.glob(os.path.join(d, pat)):
                return True
    return False


def recycle_script(paths):
    """Yönetici gerektiren klasörleri Geri Dönüşüm Kutusu'na taşıyan betik."""
    from ..actions import ps_quote
    lines = ["Add-Type -AssemblyName Microsoft.VisualBasic"]
    for p in paths:
        lines.append(f"[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory({ps_quote(p)}, "
                     f"'OnlyErrorDialogs', 'SendToRecycleBin')")
    return "\n".join(lines)


def log(msg):
    log_error("cleanup: " + msg)
