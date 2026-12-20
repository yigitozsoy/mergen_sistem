"""Windows ayarları motoru — Chris Titus Tech WinUtil'in (MIT) config/*.json verisini mergen'in kendi Python kodu ile
uygular. WinUtil'in kendisi hiçbir zaman çalıştırılmaz, internetten hiçbir şey indirilmez.

Ana fikir:
  plan(…)   → yapılacak adımların tam listesi (kayıt defteri yolu: ŞU ANKİ gerçek değer → yeni değer, servis başlangıç
              türü, PowerShell betiği). Arayüz / CLI önizleme olarak gösterir.
  apply(…)  → önce gerçek eski değerleri %LOCALAPPDATA%\\mergen\\tweaks-undo.json'a yazar, sonra uygular:
              HKCU kayıtları ve Explorer yenileme süreç içinde (yönetici istemez); HKLM / HKU, servisler, betikler ve
              geri yükleme noktası TEK bir yükseltilmiş PowerShell ile (bir UAC). Betik yükseltilmiş sürece SHA-256
              özetiyle doğrulanarak verilir (dosya değiştirilirse çalışmaz).
  undo(…)   → kaydedilmiş gerçek değerleri geri yazar (kayıt yoksa WinUtil'in OriginalValue / UndoScript'i).

WinUtil'den farklar (bilerek):
  - "Ultimate Performance kaldır" yalnızca o planı siler (WinUtil tüm planları varsayılana döndürür → özel planlar gider).
  - Windows Update sıfırlama, HKLM/HKCU Policies ağaçlarını ve GroupPolicy klasörlerini toptan SİLMEZ.
  - OneDrive kaldırma burada kilitli: önce klasörleri OneDrive'dan geri alan ayrı akış gerekir (CLAUDE.md).
  - İnternetten araç indiren düğmeler (O&O ShutUp10++, Autologon, PowerShell profili, WinGet yeniden kurma) yalnızca
    resmi sayfayı açar.

Testler için `redirect` ayarlanır: tüm kayıt yolları HKCU\\Software\\mergen-test\\<kök>\\… altına yönlendirilir ve
yükseltilmiş çalıştırıcı devre dışıdır (gerçek sistem ayarı testte asla değişmez)."""
import base64
import ctypes
import datetime
import hashlib
import json
import os
import re
import subprocess
import tempfile
import winreg
from ctypes import wintypes

from ..config import BASE_DIR, DATA_DIR, log_error

DATA = os.path.join(BASE_DIR, "winutil", "data")
UNDO_FILE = os.path.join(DATA_DIR, "tweaks-undo.json")
RUN_DIR = os.path.join(DATA_DIR, "winutil")
REMOVE = "<RemoveEntry>"
ABSENT = None                     # değer yok

HIVES = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER, "HKU": winreg.HKEY_USERS,
         "HKCR": winreg.HKEY_CLASSES_ROOT}
HIVE_LONG = {"HKLM": "HKEY_LOCAL_MACHINE", "HKCU": "HKEY_CURRENT_USER", "HKU": "HKEY_USERS",
             "HKCR": "HKEY_CLASSES_ROOT"}
REG_TYPES = {"DWord": winreg.REG_DWORD, "QWord": winreg.REG_QWORD, "String": winreg.REG_SZ,
             "ExpandString": winreg.REG_EXPAND_SZ, "MultiString": winreg.REG_MULTI_SZ, "Binary": winreg.REG_BINARY}
REG_TYPE_NAME = {v: k for k, v in REG_TYPES.items()}
SVC_START = {0: "Boot", 1: "System", 2: "Automatic", 3: "Manual", 4: "Disabled"}

GROUPS = {"Essential Tweaks": "essential", "z__Advanced Tweaks - CAUTION": "advanced",
          "Customize Preferences": "preferences", "Performance Plans - NOT FOR LAPTOPS": "performance"}
# mergen'de doğrudan uygulanmayanlar (neden anahtarı → locales)
BLOCKED = {"WPFTweaksRemoveOneDrive": "tw_blocked_onedrive"}
# ayrı eylemle yapılanlar (tweaks.json'da "Button" / özel "Combobox")
ACTION_TWEAKS = {"WPFOOSUbutton", "WPFchangedns", "WPFAddUltPerf", "WPFRemoveUltPerf"}

redirect = None                    # testte: "Software\\mergen-test"
elevated_runner = None             # testte değiştirilir: işlev(betik metni, sonuç yolu) → (ok, kod)


# ------------------------------------------------------------------------------------------------ veri
_cache = {}


def load(name):
    if name not in _cache:
        with open(os.path.join(DATA, name + ".json"), encoding="utf-8-sig") as f:
            _cache[name] = json.loads(f.read(), strict=False)      # WinUtil JSON'ları dize içinde ham satır sonu taşır
    return _cache[name]


def version():
    try:
        with open(os.path.join(BASE_DIR, "winutil", "VERSION"), encoding="utf-8") as f:
            lines = f.read().split("\n")
        return next((ln.split(" ", 1)[1] for ln in lines if ln.startswith("tag ")), "?")
    except OSError:
        return "?"


class Tweak:
    def __init__(self, tid, d):
        self.id = tid
        self.d = d
        self.name = d.get("Content") or tid
        self.desc = d.get("Description") or ""
        self.group = GROUPS.get(d.get("category"), "other")
        t = d.get("Type")
        self.kind = {"Toggle": "toggle", "Combobox": "combo", "Button": "button"}.get(t, "tweak")
        self.registry = [r for r in d.get("registry") or [] if "Values" not in r]
        self.combo_registry = [r for r in d.get("registry") or [] if "Values" in r]
        self.services = d.get("service") or []
        self.invoke = [s for s in d.get("InvokeScript") or [] if s.strip()]
        self.undo_script = [s for s in d.get("UndoScript") or [] if s.strip()]
        self.link = d.get("link")
        self.blocked = BLOCKED.get(tid)
        self.action = tid in ACTION_TWEAKS
        self.combo_items = [x for x in re.split(r"\|", d.get("ComboItems") or "") if x] if self.kind == "combo" else []

    @property
    def reversible(self):
        return bool(self.registry or self.services or self.undo_script or self.combo_registry)

    def __repr__(self):
        return f"<Tweak {self.id}>"


def _all_tweaks_dict():
    from . import extra
    merged = dict(load("tweaks"))
    merged.update(extra.extra_tweaks())
    return merged


def tweaks():
    return [Tweak(k, v) for k, v in _all_tweaks_dict().items()]


def tweak(tid):
    d = _all_tweaks_dict().get(tid)
    if d is None:
        raise KeyError(tid)
    return Tweak(tid, d)


def find(query):
    """Kimlik ya da adla (büyük/küçük harf duyarsız; tam eşleşme önce) → [Tweak]."""
    q = query.casefold()
    all_ = tweaks()
    exact = [t for t in all_ if q in (t.id.casefold(), t.name.casefold())]
    if exact:
        return exact
    short = [t for t in all_ if t.id.casefold().replace("wpftweaks", "").replace("wpftoggle", "") == q]
    return short or [t for t in all_ if q in t.name.casefold() or q in t.id.casefold()]


def presets():
    return load("preset")


# ------------------------------------------------------------------------------------------------ kayıt defteri
def split_path(path):
    """"HKLM:\\SOFTWARE\\X" → ("HKLM", "SOFTWARE\\X")."""
    p = path.replace("/", "\\")
    m = re.match(r"(HKLM|HKCU|HKU|HKCR|HKEY_LOCAL_MACHINE|HKEY_CURRENT_USER|HKEY_USERS|HKEY_CLASSES_ROOT):?\\?(.*)$",
                 p, re.I)
    if not m:
        raise ValueError(f"tanınmayan kayıt yolu: {path}")
    root = m.group(1).upper()
    root = {v: k for k, v in HIVE_LONG.items()}.get(root, root)
    return root, m.group(2).strip("\\")


def _real(root, sub):
    """Testte yönlendirilmiş (kök, alt yol)."""
    if redirect:
        return "HKCU", redirect + "\\" + root + ("\\" + sub if sub else "")
    return root, sub


def display_path(path):
    root, sub = split_path(path)
    return root + "\\" + sub


def read_value(path, name):
    """→ (var mı, değer, tür adı)."""
    root, sub = _real(*split_path(path))
    try:
        with winreg.OpenKey(HIVES[root], sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            v, typ = winreg.QueryValueEx(k, name)
            return True, v, REG_TYPE_NAME.get(typ, str(typ))
    except OSError:
        return False, ABSENT, None


def coerce(typ, value):
    if value is None or value == REMOVE:
        return value
    if typ in ("DWord", "QWord"):
        v = int(str(value).strip(), 0) if isinstance(value, str) else int(value)
        bits = 32 if typ == "DWord" else 64
        return v & ((1 << bits) - 1)
    if typ == "Binary":
        if isinstance(value, (bytes, bytearray)):
            return bytes(value)
        return bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", str(value)))
    if typ == "MultiString":
        return list(value) if isinstance(value, (list, tuple)) else [str(value)]
    return str(value)


def same(current, want, typ):
    """Kayıttaki değer WinUtil'in istediği değer mi (REMOVE = değer yok)."""
    if want == REMOVE:
        return current is ABSENT
    if current is ABSENT:
        return False
    try:
        if typ in ("DWord", "QWord", "Binary"):
            return coerce(typ, current) == coerce(typ, want)
    except (TypeError, ValueError):
        pass
    return str(current) == str(want)


def write_value(path, name, typ, value):
    """Süreç içinde yazma (yalnızca HKCU ya da test kökü)."""
    root, sub = _real(*split_path(path))
    if root != "HKCU":
        raise PermissionError("yalnızca HKCU süreç içinde yazılır")
    if value == REMOVE or value is ABSENT:
        try:
            with winreg.OpenKey(HIVES[root], sub, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
                winreg.DeleteValue(k, name)
        except FileNotFoundError:
            pass
        return
    with winreg.CreateKeyEx(HIVES[root], sub, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, name, 0, REG_TYPES.get(typ, winreg.REG_SZ), coerce(typ, value))


def needs_admin_reg(path):
    root, _ = split_path(path)
    return root != "HKCU" and not redirect


# ------------------------------------------------------------------------------------------------ servisler
def service_start(name):
    """→ "Automatic" / "AutomaticDelayedStart" / "Manual" / "Disabled" / None (servis yok)."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{name}") as k:
            start = winreg.QueryValueEx(k, "Start")[0]
            try:
                delayed = winreg.QueryValueEx(k, "DelayedAutostart")[0]
            except OSError:
                delayed = 0
    except OSError:
        return None
    s = SVC_START.get(start, str(start))
    return "AutomaticDelayedStart" if s == "Automatic" and delayed else s


# ------------------------------------------------------------------------------------------------ betikler
_EXPLORER = re.compile(r"Invoke-WinUtilExplorerUpdate(?:\s+-action\s+[\"']?(\w+)[\"']?)?", re.I)
_SYNC_IF = re.compile(r"if\s*\(\s*\$sync[^{]*\{[^{}]*\}", re.I | re.S)


def explorer_only(script):
    """Betik yalnızca WinUtil'in Explorer yenilemesiyse (+ kendi arayüzüne dokunan satırlar) → "refresh"/"restart",
    değilse None."""
    rest = _SYNC_IF.sub("", script)
    m = _EXPLORER.search(rest)
    if not m:
        return None
    if _EXPLORER.sub("", rest).strip():
        return None
    return (m.group(1) or "refresh").lower()


def refresh_explorer(action="refresh"):
    """WinUtil'in Invoke-WinUtilExplorerUpdate'i: WM_SETTINGCHANGE "ImmersiveColorSet" yayını ya da Explorer'ı yeniden başlat."""
    if redirect:
        return
    if action == "restart":
        subprocess.run(["taskkill.exe", "/F", "/IM", "explorer.exe"], capture_output=True, creationflags=0x08000000)
        subprocess.Popen(["explorer.exe"], close_fds=True)
        return
    res = wintypes.DWORD()
    for param in ("ImmersiveColorSet", "Environment", None):
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, param, 0x2, 100, ctypes.byref(res))
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


# PowerShell önsözü: WinUtil betiklerinin beklediği iki iç işlev + mergen'in kayıt / servis yardımcıları
PS_PRELUDE = r"""
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$sync = @{ ThemeButton = @{ Content = '' } }
$global:MergenResults = New-Object System.Collections.Generic.List[object]
function Write-WinUtilLog { param($Level, $Component, $Message) if ($Message) { Write-Host "[$Component] $Message" } }
function Invoke-WinUtilExplorerUpdate {
    param([string]$action = 'refresh')
    if ($action -eq 'restart') { taskkill.exe /F /IM explorer.exe | Out-Null; Start-Process explorer.exe; return }
    if (-not ([System.Management.Automation.PSTypeName]'MergenWin32').Type) {
        Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public class MergenWin32 { [DllImport("user32.dll", CharSet = CharSet.Auto)] public static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, string l, uint f, uint t, out IntPtr r); }'
    }
    $r = [IntPtr]::Zero
    [void][MergenWin32]::SendMessageTimeout([IntPtr]0xffff, 0x1A, [IntPtr]::Zero, 'ImmersiveColorSet', 2, 100, [ref]$r)
}
function Invoke-MergenStep {
    param([string]$Id, [string]$Kind, [string]$What, [scriptblock]$Block)
    Write-Host ">> $Id :: $What"
    try {
        $global:LASTEXITCODE = 0
        & $Block
        $global:MergenResults.Add([pscustomobject]@{ id = $Id; kind = $Kind; what = $What; ok = $true; error = $null })
    } catch {
        Write-Warning $_.Exception.Message
        $global:MergenResults.Add([pscustomobject]@{ id = $Id; kind = $Kind; what = $What; ok = $false; error = $_.Exception.Message })
    }
}
function Set-MergenReg {
    param([string]$Path, [string]$Name, [string]$Type, $Value)
    if (-not (Test-Path -LiteralPath $Path)) { New-Item -Path $Path -Force -ErrorAction Stop | Out-Null }
    New-ItemProperty -LiteralPath $Path -Name $Name -PropertyType $Type -Value $Value -Force -ErrorAction Stop | Out-Null
}
function Remove-MergenReg {
    param([string]$Path, [string]$Name)
    if ((Test-Path -LiteralPath $Path) -and ($null -ne (Get-ItemProperty -LiteralPath $Path -Name $Name -ErrorAction SilentlyContinue))) {
        Remove-ItemProperty -LiteralPath $Path -Name $Name -Force -ErrorAction Stop
    }
}
function Set-MergenService {
    param([string]$Name, [string]$StartupType)
    $null = Get-Service -Name $Name -ErrorAction Stop
    if ($StartupType -eq 'AutomaticDelayedStart') {
        sc.exe config $Name start= delayed-auto | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "sc.exe config $Name = $LASTEXITCODE" }
    } else {
        Set-Service -Name $Name -StartupType $StartupType -ErrorAction Stop
    }
}
"""


def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def ps_reg_path(path):
    root, sub = _real(*split_path(path))
    return "Registry::" + HIVE_LONG[root] + ("\\" + sub if sub else "")


def ps_value(typ, value):
    v = coerce(typ, value)
    if typ == "DWord":
        return str(v - (1 << 32) if v > 0x7FFFFFFF else v)
    if typ == "QWord":
        return str(v - (1 << 64) if v > 0x7FFFFFFFFFFFFFFF else v)
    if typ == "Binary":
        return "([byte[]]@(" + ",".join(str(b) for b in v) + "))"
    if typ == "MultiString":
        return "@(" + ",".join(ps_quote(x) for x in v) + ")"
    return ps_quote(v)


# ------------------------------------------------------------------------------------------------ adımlar
class Step:
    """kind: reg | svc | script | explorer | feature | note"""

    def __init__(self, tid, kind, admin, **kw):
        self.tid = tid
        self.kind = kind
        self.admin = admin
        self.__dict__.update(kw)

    def as_dict(self):
        d = {k: v for k, v in self.__dict__.items() if not k.startswith("_")}
        return d

    def describe(self):
        if self.kind == "reg":
            old = "(yok)" if self.old is ABSENT else _short(self.old)
            new = "(silinir)" if self.new in (REMOVE, ABSENT) else _short(self.new)
            return f"{display_path(self.path)}\\{self.name}: {old} → {new}" + (f" [{self.type}]" if self.type else "")
        if self.kind == "svc":
            s = f"{self.name}: {self.old or '(yok)'} → {self.new}"
            return s + (f"  ({self.skip})" if getattr(self, "skip", None) else "")
        if self.kind == "explorer":
            return "Explorer " + ("yeniden başlatılır" if self.action == "restart" else "yenilenir")
        if self.kind == "script":
            first = next((ln.strip() for ln in self.text.strip().splitlines() if ln.strip()), "")
            return first[:100] + (" …" if len(self.text.strip().splitlines()) > 1 else "")
        if self.kind == "feature":
            return f"{self.name}: {self.old or '?'} → {self.new}"
        return getattr(self, "text", "")

    def __repr__(self):
        return f"<Step {self.tid} {self.kind} {self.describe()}>"


def _short(v):
    if isinstance(v, (bytes, bytearray)):
        s = bytes(v).hex(" ")
    else:
        s = str(v)
    return s if len(s) <= 60 else s[:57] + "…"


def _script_steps(tid, scripts):
    out = []
    for s in scripts:
        ex = explorer_only(s)
        if ex:
            out.append(Step(tid, "explorer", False, action=ex))
        else:
            out.append(Step(tid, "script", not redirect, text=s.strip("\n")))
    return out


def plan(tw, undo=False, option=None):
    """Bir ayarın adımları. undo: kayıtlı gerçek eski değerlere dön (yoksa WinUtil'in OriginalValue / UndoScript'i).
    option: açılır kutulu ayarlarda seçilen öğe."""
    if isinstance(tw, str):
        tw = tweak(tw)
    steps = []
    rec = undo_records().get(tw.id) if undo else None
    # servisler (WinUtil sırası: servis → kayıt → betik)
    for s in tw.services:
        cur = service_start(s["Name"])
        if undo:
            saved = next((x for x in (rec or {}).get("services", []) if x["name"] == s["Name"]), None)
            new = saved["old"] if saved else s.get("OriginalType")
            skip = None if cur is not None else "servis yok"
        else:
            new = s.get("StartupType")
            skip = None
            if cur is None:
                skip = "servis yok"
            elif cur != s.get("OriginalType") and cur != new:
                skip = f"başlangıç türü {cur}, WinUtil {s.get('OriginalType')} bekliyor: dokunulmaz"
        if new and cur != new:
            steps.append(Step(tw.id, "svc", not redirect, name=s["Name"], old=cur, new=new, skip=skip))
    # kayıt defteri
    entries = list(tw.registry)
    if tw.kind == "combo" and tw.combo_registry:
        if option is None:
            raise ValueError("seçenek gerekli: " + " | ".join(tw.combo_items))
        if option not in tw.combo_items:
            raise ValueError(f"geçersiz seçenek {option!r}")
    for r in entries + (tw.combo_registry if tw.kind == "combo" else []):
        exists, cur, ctype = read_value(r["Path"], r["Name"])
        typ = r.get("Type") or ctype or "String"
        if "Values" in r:
            new = r["Values"].get(option, REMOVE)
        elif undo:
            saved = next((x for x in (rec or {}).get("registry", []) if x["path"] == r["Path"] and x["name"] == r["Name"]),
                         None)
            if saved is not None:
                new = REMOVE if saved["old"] is ABSENT else saved["old"]
                typ = saved.get("type") or typ
            else:
                new = r.get("OriginalValue", REMOVE)
        else:
            new = r.get("Value")
        if new is None:
            continue
        if same(cur if exists else ABSENT, new, typ):
            continue
        steps.append(Step(tw.id, "reg", needs_admin_reg(r["Path"]), path=r["Path"], name=r["Name"], type=typ,
                          old=cur if exists else ABSENT, new=new, old_type=ctype))
    # betikler (anahtar zaten istenen durumdaysa betik de çalışmaz: yalnızca kayıt değişince Explorer yenilenir)
    if tw.kind in ("toggle", "combo") and not steps and state(tw) == (option if tw.kind == "combo" else not undo):
        return []
    steps += _script_steps(tw.id, tw.undo_script if undo else tw.invoke)
    return steps


def state(tw, option_out=None):
    """True = uygulanmış / açık, False = değil, None = bilinemez (yalnızca betik)."""
    if isinstance(tw, str):
        tw = tweak(tw)
    if tw.kind == "combo" and tw.combo_registry:
        for opt in tw.combo_items:
            if all(same(read_value(r["Path"], r["Name"])[1], r["Values"].get(opt, REMOVE), r.get("Type"))
                   for r in tw.combo_registry):
                return opt
        return None
    if tw.kind == "toggle":
        for r in tw.registry:
            exists, cur, _ = read_value(r["Path"], r["Name"])
            if not exists:
                ds = str(r.get("DefaultState", "")).lower()
                cur = r.get("Value") if ds == "true" else (r.get("OriginalValue") if ds == "false" else ABSENT)
                if cur == REMOVE:
                    cur = ABSENT
            if not same(cur, r.get("Value"), r.get("Type")):
                return False
        return True
    if not tw.registry and not tw.services:
        return None
    for r in tw.registry:
        if not same(read_value(r["Path"], r["Name"])[1], r.get("Value"), r.get("Type")):
            return False
    for s in tw.services:
        cur = service_start(s["Name"])
        if cur is not None and cur != s.get("StartupType"):
            return False
    return True


# ------------------------------------------------------------------------------------------------ geri alma kaydı
def undo_records():
    try:
        with open(UNDO_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_records(d):
    os.makedirs(os.path.dirname(UNDO_FILE), exist_ok=True)
    tmp = UNDO_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, UNDO_FILE)


def _remember(steps_by_tweak):
    """Uygulamadan ÖNCE makinedeki gerçek değerleri yazar (aynı ayar ikinci kez uygulanırsa ilk kayıt korunur)."""
    recs = undo_records()
    now = datetime.datetime.now().replace(microsecond=0).isoformat()
    for tid, steps in steps_by_tweak.items():
        rec = recs.get(tid) or {"applied": now, "registry": [], "services": []}
        have_r = {(x["path"], x["name"]) for x in rec["registry"]}
        have_s = {x["name"] for x in rec["services"]}
        for s in steps:
            if s.kind == "reg" and (s.path, s.name) not in have_r:
                old_val = bytes(s.old).hex() if isinstance(s.old, (bytes, bytearray)) else s.old
                rec["registry"].append({"path": s.path, "name": s.name, "old": old_val, "type": s.old_type or s.type})
            elif s.kind == "svc" and not getattr(s, "skip", None) and s.name not in have_s:
                rec["services"].append({"name": s.name, "old": s.old})
        rec["last"] = now
        recs[tid] = rec
    _save_records(recs)


def _forget(tids):
    recs = undo_records()
    for tid in tids:
        recs.pop(tid, None)
    _save_records(recs)


# ------------------------------------------------------------------------------------------------ çalıştırma
def _ps_for_step(s):
    if s.kind == "reg":
        p = ps_reg_path(s.path)
        if s.new in (REMOVE, ABSENT):
            return f"Remove-MergenReg -Path {ps_quote(p)} -Name {ps_quote(s.name)}"
        return (f"Set-MergenReg -Path {ps_quote(p)} -Name {ps_quote(s.name)} -Type {s.type} "
                f"-Value {ps_value(s.type, s.new)}")
    if s.kind == "svc":
        return f"Set-MergenService -Name {ps_quote(s.name)} -StartupType {s.new}"
    if s.kind == "explorer":
        return f"Invoke-WinUtilExplorerUpdate -action {s.action}"
    if s.kind == "script":
        return s.text
    if s.kind == "raw":
        return s.text
    raise ValueError(s.kind)


def build_script(steps, result_path, restore_point=None):
    """Yükseltilmiş PowerShell betiği (her adım Invoke-MergenStep içinde; sonuçlar JSON)."""
    out = [PS_PRELUDE]
    if restore_point:
        out.append("Invoke-MergenStep -Id 'restore-point' -Kind 'restore' -What 'Checkpoint-Computer' -Block {\n"
                   "    try { Enable-ComputerRestore -Drive \"$env:SystemDrive\\\" -ErrorAction Stop } catch { }\n"
                   f"    Checkpoint-Computer -Description {ps_quote(restore_point[:200])} "
                   "-RestorePointType MODIFY_SETTINGS -ErrorAction Stop\n}")
    for s in steps:
        out.append(f"Invoke-MergenStep -Id {ps_quote(s.tid)} -Kind {ps_quote(s.kind)} "
                   f"-What {ps_quote(s.describe())} -Block {{\n{_ps_for_step(s)}\n}}")
    out.append(f"$global:MergenResults | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath {ps_quote(result_path)} "
               "-Encoding UTF8")
    return "\n".join(out)


def _default_runner(script, result_path, log_path):
    """Betiği yükseltilmiş PowerShell'de çalıştırır (tek UAC). Betik dosyaya yazılır; yükseltilmiş süreç onu
    belleğe okuyup SHA-256'sını komut satırındaki özetle karşılaştırır, yalnızca eşleşirse çalıştırır."""
    from ..actions import shell_execute
    os.makedirs(RUN_DIR, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="run-", suffix=".ps1", dir=RUN_DIR)
    data = ("\ufeff" + script).encode("utf-8")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    digest = hashlib.sha256(data).hexdigest().upper()
    loader = (f"$p = {ps_quote(path)}; $b = [IO.File]::ReadAllBytes($p); "
              "$h = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($b)).Replace('-', ''); "
              f"if ($h -ne '{digest}') {{ exit 97 }}; "
              f"Start-Transcript -LiteralPath {ps_quote(log_path)} -Force | Out-Null; "
              "try { & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString($b).TrimStart([char]0xFEFF))) } "
              "finally { Stop-Transcript | Out-Null }")
    enc = base64.b64encode(loader.encode("utf-16-le")).decode()
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), r"System32\WindowsPowerShell\v1.0\powershell.exe")
    try:
        return shell_execute(ps, f"-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand {enc}",
                             verb="runas", show=0, wait=True, timeout_ms=3 * 3600 * 1000)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def log_path():
    return os.path.join(RUN_DIR, "last-run.log")


def run_elevated(steps, restore_point=None):
    """→ (ok, [sonuç], kod). Sonuç: {id, kind, what, ok, error}."""
    os.makedirs(RUN_DIR, exist_ok=True)
    result = os.path.join(RUN_DIR, "last-result.json")
    for p in (result, log_path()):
        try:
            os.remove(p)
        except OSError:
            pass
    script = build_script(steps, result, restore_point)
    runner = elevated_runner or _default_runner
    ok, code = runner(script, result, log_path()) if runner is _default_runner else runner(script, result)
    res = []
    try:
        with open(result, encoding="utf-8-sig") as f:
            raw = f.read().strip()
        if raw:
            res = json.loads(raw)
            res = res if isinstance(res, list) else [res]
    except (OSError, ValueError):
        pass
    if code == 97:
        log_error("winutil: betik özeti tutmadı, çalıştırılmadı")
    return ok and code in (0, None), res, code


def _run_local(steps):
    """Yönetici istemeyen adımlar (HKCU kayıt, Explorer yenileme) süreç içinde → [sonuç]."""
    out = []
    for s in steps:
        try:
            if s.kind == "reg":
                write_value(s.path, s.name, s.type, s.new)
            elif s.kind == "explorer":
                refresh_explorer(s.action)
            else:
                raise ValueError(s.kind)
            out.append({"id": s.tid, "kind": s.kind, "what": s.describe(), "ok": True, "error": None})
        except Exception as e:
            out.append({"id": s.tid, "kind": s.kind, "what": s.describe(), "ok": False, "error": repr(e)})
    return out


def execute(steps, restore_point=None):
    """Adımları uygular: önce yerel (yönetici istemeyen), sonra yükseltilmiş toplu betik.
    → {"ok", "results", "elevated", "code"}."""
    steps = [s for s in steps if not getattr(s, "skip", None)]
    local = [s for s in steps if not s.admin and s.kind in ("reg", "explorer")]
    admin = [s for s in steps if s not in local]
    results = _run_local([s for s in local if s.kind == "reg"])
    code = None
    elevated = False
    if admin or restore_point:
        if redirect and elevated_runner is None:
            raise PermissionError("test kipinde yükseltilmiş adım çalıştırılamaz")
        elevated = True
        ok, res, code = run_elevated(admin, restore_point)
        results += res
        if not ok and not res:
            results.append({"id": "*", "kind": "elevate", "what": "UAC", "ok": False,
                            "error": "cancelled" if code == "cancelled" else f"exit {code}"})
    results += _run_local([s for s in local if s.kind == "explorer"])      # Explorer yenileme en sonda
    return {"ok": all(r.get("ok") for r in results), "results": results, "elevated": elevated, "code": code}


def apply(tids, options=None, restore_point=None):
    """Ayarları uygular. options: {kimlik: açılır kutu seçeneği}. restore_point: açıklama metni ya da None."""
    options = options or {}
    by = {}
    for tid in tids:
        tw = tweak(tid)
        if tw.blocked:
            raise PermissionError(f"{tid}: {tw.blocked}")
        if tw.action:
            raise ValueError(f"{tid}: ayrı eylem")
        if tw.d.get("_ensure_blank_ico"):
            from . import extra
            extra.ensure_blank_ico()
        by[tid] = plan(tw, option=options.get(tid))
    _remember(by)
    res = execute([s for steps in by.values() for s in steps], restore_point)
    res["tweaks"] = list(by)
    return res


def undo(tids):
    by = {tid: plan(tweak(tid), undo=True) for tid in tids}
    res = execute([s for steps in by.values() for s in steps])
    failed = {r["id"] for r in res["results"] if not r.get("ok")}
    if res["ok"] or not res["elevated"]:
        _forget([t for t in tids if t not in failed])
    res["tweaks"] = list(by)
    return res


def needs_admin(steps):
    return any(s.admin for s in steps if not getattr(s, "skip", None))


# ------------------------------------------------------------------------------------------------ özellikler
def feature_states(names):
    """Win32_OptionalFeature: {ad: "Enabled" / "Disabled" / "Absent" / None}. Yönetici istemez."""
    from ..collect import wmi
    want = set(names)
    out = {n: None for n in names}
    with wmi.com_thread():
        for r in wmi.query("SELECT Name,InstallState FROM Win32_OptionalFeature", quiet=True):
            if r.get("Name") in want:
                out[r["Name"]] = {1: "Enabled", 2: "Disabled", 3: "Absent"}.get(r.get("InstallState"), "Unknown")
    return out


def features():
    return [(k, v) for k, v in load("feature").items()]


def feature_steps(fid, disable=False):
    d = load("feature")[fid]
    names = d.get("feature") or []
    st = feature_states(names) if names else {}
    steps = []
    for n in names:
        cur = st.get(n)
        new = "Disabled" if disable else "Enabled"
        if cur == new:
            continue
        cmd = (f"Disable-WindowsOptionalFeature -Online -FeatureName {ps_quote(n)} -NoRestart -ErrorAction Stop"
               if disable else
               f"Enable-WindowsOptionalFeature -Online -FeatureName {ps_quote(n)} -All -NoRestart -ErrorAction Stop")
        steps.append(Step(fid, "raw", True, text=cmd, name=n, old=cur, new=new, label="feature"))
    if not disable:
        for s in d.get("InvokeScript") or []:
            if s.strip():
                steps.append(Step(fid, "script", True, text=s.strip("\n")))
    return steps

