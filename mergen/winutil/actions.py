"""WinUtil'in düğmeleri (güncelleme kipi, düzeltmeler, DNS, Store uygulamaları, winget, güç planı, eski paneller)
mergen'de. PowerShell metinleri WinUtil'in functions/ klasöründen (MIT) uyarlandı; farklar engine.py başında yazılı.
Yönetici isteyenler engine.execute ile tek UAC'lı yükseltilmiş betikte çalışır; diğerleri yükseltilmeden."""
import json
import os
import re
import subprocess
import tempfile
import winreg

from . import engine
from .engine import Step, ps_quote

NO_WINDOW = 0x08000000

# ------------------------------------------------------------------------------------------------ Windows Update
_WU_TASKS = r"""
$Tasks = '\Microsoft\Windows\InstallService\*', '\Microsoft\Windows\UpdateOrchestrator\*', '\Microsoft\Windows\UpdateAssistant\*', '\Microsoft\Windows\WaaSMedic\*', '\Microsoft\Windows\WindowsUpdate\*', '\Microsoft\WindowsUpdate\*'
foreach ($Task in $Tasks) { Get-ScheduledTask -TaskPath $Task -ErrorAction SilentlyContinue | %ACTION%-ScheduledTask -ErrorAction SilentlyContinue | Out-Null }
"""

UPDATES_DEFAULT = r"""
$registryValues = @(
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU'; Names = @('NoAutoUpdate', 'AUOptions', 'NoAutoRebootWithLoggedOnUsers', 'AUPowerManagement') },
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'; Names = @('ExcludeWUDriversInQualityUpdate', 'DeferFeatureUpdates', 'DeferFeatureUpdatesPeriodInDays', 'DeferQualityUpdates', 'DeferQualityUpdatesPeriodInDays') },
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings'; Names = @('BranchReadinessLevel', 'DeferFeatureUpdatesPeriodInDays', 'DeferQualityUpdatesPeriodInDays') },
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Device Metadata'; Names = @('PreventDeviceMetadataFromNetwork') },
    @{ Path = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DriverSearching'; Names = @('DontPromptForWindowsUpdate', 'DontSearchWindowsUpdate', 'DriverUpdateWizardWuSearchEnabled') },
    @{ Path = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Config'; Names = @('DODownloadMode') }
)
foreach ($e in $registryValues) { foreach ($n in $e.Names) { Remove-ItemProperty -Path $e.Path -Name $n -ErrorAction SilentlyContinue } }
$ep = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\Explorer'
if ((Get-ItemProperty -Path $ep -Name 'SettingsPageVisibility' -ErrorAction SilentlyContinue).SettingsPageVisibility -eq 'hide:windowsupdate') { Remove-ItemProperty -Path $ep -Name 'SettingsPageVisibility' -ErrorAction SilentlyContinue }
Set-Service -Name BITS -StartupType Manual
Set-Service -Name wuauserv -StartupType Manual
Set-Service -Name UsoSvc -StartupType Automatic
Start-Service -Name UsoSvc -ErrorAction SilentlyContinue
$wm = 'HKLM:\SYSTEM\CurrentControlSet\Services\WaaSMedicSvc'
if ((Get-ItemProperty -Path $wm -Name 'Start' -ErrorAction SilentlyContinue).Start -ne 3) { try { Set-ItemProperty -Path $wm -Name 'Start' -Type DWord -Value 3 -ErrorAction Stop } catch { } }
""" + _WU_TASKS.replace("%ACTION%", "Enable")

UPDATES_SECURITY = r"""
$wu = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate'
$au = Join-Path $wu 'AU'
Remove-ItemProperty -Path $au -Name 'NoAutoUpdate' -ErrorAction SilentlyContinue
Remove-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Config' -Name 'DODownloadMode' -ErrorAction SilentlyContinue
Remove-ItemProperty -Path $wu -Name 'DisableWindowsUpdateAccess' -ErrorAction SilentlyContinue
Set-Service -Name BITS -StartupType Manual
Set-Service -Name wuauserv -StartupType Manual
Set-Service -Name UsoSvc -StartupType Automatic
Start-Service -Name UsoSvc -ErrorAction SilentlyContinue
""" + _WU_TASKS.replace("%ACTION%", "Enable") + r"""
foreach ($p in @('HKLM:\SOFTWARE\Policies\Microsoft\Windows\Device Metadata', 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DriverSearching', $wu, $au)) { if (-not (Test-Path $p)) { New-Item -Path $p -Force | Out-Null } }
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Device Metadata' -Name 'PreventDeviceMetadataFromNetwork' -Type DWord -Value 1
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DriverSearching' -Name 'DontPromptForWindowsUpdate' -Type DWord -Value 1
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DriverSearching' -Name 'DontSearchWindowsUpdate' -Type DWord -Value 1
Set-ItemProperty -Path 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DriverSearching' -Name 'DriverUpdateWizardWuSearchEnabled' -Type DWord -Value 0
Set-ItemProperty -Path $wu -Name 'ExcludeWUDriversInQualityUpdate' -Type DWord -Value 1
Set-ItemProperty -Path $wu -Name 'DeferFeatureUpdates' -Type DWord -Value 1
Set-ItemProperty -Path $wu -Name 'DeferFeatureUpdatesPeriodInDays' -Type DWord -Value 365
Set-ItemProperty -Path $wu -Name 'DeferQualityUpdates' -Type DWord -Value 1
Set-ItemProperty -Path $wu -Name 'DeferQualityUpdatesPeriodInDays' -Type DWord -Value 4
foreach ($v in @('BranchReadinessLevel', 'DeferFeatureUpdatesPeriodInDays', 'DeferQualityUpdatesPeriodInDays')) { Remove-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings' -Name $v -ErrorAction SilentlyContinue }
Remove-ItemProperty -Path $au -Name 'NoAutoRebootWithLoggedOnUsers' -ErrorAction SilentlyContinue
Set-ItemProperty -Path $au -Name 'AUOptions' -Type DWord -Value 3
Set-ItemProperty -Path $au -Name 'AUPowerManagement' -Type DWord -Value 0
"""

UPDATES_DISABLE = r"""
$au = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU'
if (-not (Test-Path $au)) { New-Item -Path $au -Force | Out-Null }
Set-ItemProperty -Path $au -Name 'NoAutoUpdate' -Type DWord -Value 1
Set-ItemProperty -Path $au -Name 'AUOptions' -Type DWord -Value 1
$do = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\DeliveryOptimization\Config'
if (-not (Test-Path $do)) { New-Item -Path $do -Force | Out-Null }
Set-ItemProperty -Path $do -Name 'DODownloadMode' -Type DWord -Value 0
foreach ($s in @('BITS', 'wuauserv', 'UsoSvc')) { Stop-Service -Name $s -Force -ErrorAction SilentlyContinue; Set-Service -Name $s -StartupType Disabled }
Remove-Item -Path "$env:SystemRoot\SoftwareDistribution\*" -Recurse -Force -ErrorAction SilentlyContinue
""" + _WU_TASKS.replace("%ACTION%", "Disable")

# ------------------------------------------------------------------------------------------------ düzeltmeler
FIX_NETWORK = "netsh winsock reset\nnetsh int ip reset\nipconfig /flushdns"

FIX_REPAIR = r"""
foreach ($s in @(@{ L = 'chkdsk /scan /perf'; A = '/c chkdsk /scan /perf'; Ok = @(0, 1, 2) },
                 @{ L = 'sfc /scannow'; A = '/c sfc /scannow'; Ok = @(0) },
                 @{ L = 'DISM /RestoreHealth'; A = '/c dism /online /cleanup-image /restorehealth'; Ok = @(0, 3010) })) {
    Write-Host "== $($s.L)"
    $p = Start-Process cmd.exe -ArgumentList $s.A -NoNewWindow -Wait -PassThru
    if ($s.Ok -notcontains $p.ExitCode) { throw "$($s.L): $($p.ExitCode)" }
}
"""

# WinUtil'in Invoke-WPFFixesUpdate'i (saldırgan olmayan kip). Policies ağaçlarını / GroupPolicy klasörlerini toptan
# silen satırlar ve secedit varsayılan güvenlik şablonu bilerek ALINMADI (geri alınamaz, başka araçların ilkelerini siler).
FIX_UPDATE = r"""
foreach ($svc in @('BITS', 'wuauserv', 'appidsvc', 'cryptsvc')) { Stop-Service -Name $svc -Force -ErrorAction SilentlyContinue }
Remove-Item "$env:ALLUSERSPROFILE\Application Data\Microsoft\Network\Downloader\qmgr*.dat" -ErrorAction SilentlyContinue
$dl = "$env:SystemRoot\SoftwareDistribution\Download"
if (Test-Path "$dl.bak") { Remove-Item "$dl.bak" -Recurse -Force -ErrorAction SilentlyContinue }
Rename-Item $dl Download.bak -ErrorAction SilentlyContinue
Remove-Item "$env:SystemRoot\WindowsUpdate.log" -ErrorAction SilentlyContinue
Push-Location "$env:SystemRoot\System32"
foreach ($dll in @('atl.dll', 'urlmon.dll', 'mshtml.dll', 'jscript.dll', 'vbscript.dll', 'scrrun.dll', 'msxml3.dll', 'msxml6.dll', 'actxprxy.dll', 'softpub.dll', 'wintrust.dll', 'dssenh.dll', 'rsaenh.dll', 'cryptdlg.dll', 'oleaut32.dll', 'ole32.dll', 'shell32.dll', 'wuapi.dll', 'wuaueng.dll', 'wups.dll', 'wups2.dll', 'qmgr.dll', 'qmgrprxy.dll')) {
    if (Test-Path $dll) { Start-Process -NoNewWindow -Wait -FilePath regsvr32.exe -ArgumentList '/s', $dll }
}
Pop-Location
$wuk = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate'
foreach ($n in @('AccountDomainSid', 'PingID', 'SusClientId')) { Remove-ItemProperty -Path $wuk -Name $n -ErrorAction SilentlyContinue }
netsh winsock reset | Out-Null
netsh winhttp reset proxy | Out-Null
Get-BitsTransfer -AllUsers -ErrorAction SilentlyContinue | Remove-BitsTransfer -ErrorAction SilentlyContinue
Get-Service BITS | Set-Service -StartupType Manual -PassThru | Start-Service
Get-Service wuauserv | Set-Service -StartupType Manual -PassThru | Start-Service
Get-Service CryptSvc | Set-Service -StartupType Manual -PassThru | Start-Service
Start-Service AppIDSvc -ErrorAction SilentlyContinue
try { (New-Object -ComObject Microsoft.Update.AutoUpdate).DetectNow() } catch { Write-Warning $_ }
"""

FIX_NTP = r"""
Start-Service w32time
w32tm /config /update /manualpeerlist:"pool.ntp.org,0x8" /syncfromflags:MANUAL
Restart-Service w32time
w32tm /resync
"""

ULTPERF_ADD = r"""
$out = powercfg /duplicatescheme e9a42b02-d5df-448d-aa00-03f14749eb61
if ($LASTEXITCODE -ne 0) { throw "powercfg /duplicatescheme: $LASTEXITCODE" }
$guid = ($out | Select-String -Pattern '[A-Fa-f0-9-]{36}').Matches.Value | Select-Object -First 1
if (-not $guid) { throw 'GUID yok' }
powercfg /setactive $guid
"""

# WinUtil'in "Disable" düğmesi powercfg /restoredefaultschemes çalıştırır (tüm özel planlar silinir). mergen yalnızca
# Ultimate Performance kopyalarını siler; etkinse önce Dengeli plana geçer.
ULTPERF_REMOVE = r"""
$list = powercfg /list
$ids = @()
foreach ($l in $list) { if ($l -match '([A-Fa-f0-9-]{36})\s+\((.*?)\)' -and ($Matches[2] -match 'Ultimate|Nihai')) { $ids += $Matches[1] } }
if ($ids.Count -eq 0) { Write-Host 'Ultimate Performance planı yok'; return }
$active = ((powercfg /getactivescheme) -replace '.*([A-Fa-f0-9-]{36}).*', '$1')
foreach ($g in $ids) {
    if ($g -eq $active) { powercfg /setactive 381b4222-f694-41f0-9685-ff5bb260df2e }
    powercfg /delete $g
}
"""

SSH_SERVER = r"""
if ((Get-WindowsCapability -Name OpenSSH.Server -Online | Select-Object -First 1).State -ne 'Installed') { Add-WindowsCapability -Name OpenSSH.Server~~~~0.0.1.0 -Online | Out-Null }
Set-Service -Name sshd -StartupType Automatic
Start-Service -Name sshd
Set-Service -Name ssh-agent -StartupType Automatic
Start-Service -Name ssh-agent
$r = Get-NetFirewallRule -Name 'sshd' -ErrorAction SilentlyContinue
if ($null -eq $r) { New-NetFirewallRule -Name sshd -DisplayName 'OpenSSH Server (sshd)' -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null }
elseif ([int]$r.Enabled -eq 2) { Set-NetFirewallRule -Name 'sshd' -Enabled True }
"""

# kimlik -> (betik, risk: normal | caution | high)
ACTIONS = {
    "updates_default": (UPDATES_DEFAULT, "normal"),
    "updates_security": (UPDATES_SECURITY, "normal"),
    "updates_disable": (UPDATES_DISABLE, "high"),
    "fix_network": (FIX_NETWORK, "caution"),
    "fix_repair": (FIX_REPAIR, "normal"),
    "fix_update": (FIX_UPDATE, "caution"),
    "fix_ntp": (FIX_NTP, "normal"),
    "ultperf_add": (ULTPERF_ADD, "caution"),
    "ultperf_remove": (ULTPERF_REMOVE, "normal"),
    "ssh_server": (SSH_SERVER, "caution"),
}

# İnternetten araç indiren WinUtil düğmeleri: mergen yalnızca resmi sayfayı açar
LINKS = {
    "oosu": "https://www.oo-software.com/en/shutup10",
    "autologon": "https://learn.microsoft.com/sysinternals/downloads/autologon",
    "winget": "https://apps.microsoft.com/detail/9NBLGGH4NNS1",
    "psprofile": "https://github.com/ChrisTitusTech/powershell-profile",
    "winutil": "https://github.com/ChrisTitusTech/winutil",
}


def action_steps(aid):
    script, _risk = ACTIONS[aid]
    return [Step(aid, "raw", True, text=script.strip("\n"))]


def run_action(aid, restore_point=None):
    return engine.execute(action_steps(aid), restore_point)


def update_mode():
    """→ "default" / "security" / "disabled"."""
    def v(path, name):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return None
    if v(r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU", "NoAutoUpdate") == 1:
        return "disabled"
    if engine.service_start("wuauserv") == "Disabled":
        return "disabled"
    wu = r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate"
    if v(wu, "DeferFeatureUpdates") == 1 and v(wu, "ExcludeWUDriversInQualityUpdate") == 1:
        return "security"
    return "default"


def ultimate_plan_present():
    from ..collect import power
    return any(re.search(r"Ultimate|Nihai", n, re.I) for _, n in power.plans())


# ------------------------------------------------------------------------------------------------ eski paneller
def panels():
    return [(k, v) for k, v in engine.load("feature").items() if v.get("category") == "Legacy Windows Panels"]


def open_panel(pid):
    """Denetim Masası paneli / MMC eklentisi (yönetici istemez, onay gerekmez: yalnızca pencere açar)."""
    d = engine.load("feature")[pid]
    script = "".join(d.get("InvokeScript") or []).strip()
    subprocess.Popen(["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                     creationflags=NO_WINDOW, close_fds=True)


# ------------------------------------------------------------------------------------------------ DNS
def dns_providers():
    return engine.load("dns")


def adapters():
    """Bağlı ağ bağdaştırıcıları: [{index, name, guid, dns: [...], static: bool}]. Yönetici istemez."""
    from ..collect import wmi
    out = []
    with wmi.com_thread():
        conf = {c.get("Index"): c for c in wmi.query(
            "SELECT Index,InterfaceIndex,SettingID,DNSServerSearchOrder,IPEnabled FROM Win32_NetworkAdapterConfiguration "
            "WHERE IPEnabled = TRUE", quiet=True)}
        for a in wmi.query("SELECT Index,NetConnectionID,Name,NetConnectionStatus,GUID FROM Win32_NetworkAdapter "
                           "WHERE NetConnectionStatus = 2", quiet=True):
            c = conf.get(a.get("Index"))
            if not c:
                continue
            guid = a.get("GUID") or c.get("SettingID")
            out.append({"index": c.get("InterfaceIndex"), "name": a.get("NetConnectionID") or a.get("Name"),
                        "device": a.get("Name"), "guid": guid, "dns": list(c.get("DNSServerSearchOrder") or []),
                        "static": bool(_static_dns(guid))})
    return out


def _static_dns(guid):
    vals = []
    for tcp in ("Tcpip", "Tcpip6"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                rf"SYSTEM\CurrentControlSet\Services\{tcp}\Parameters\Interfaces\{guid}") as k:
                v = winreg.QueryValueEx(k, "NameServer")[0]
                vals += [x for x in re.split(r"[ ,]+", v or "") if x]
        except OSError:
            pass
    return vals


def dns_steps(provider, adapter_list):
    """provider: dns.json anahtarı ya da "DHCP"."""
    steps = []
    if provider != "DHCP":
        d = dns_providers()[provider]
        servers = [x for x in (d.get("Primary"), d.get("Secondary"), d.get("Primary6"), d.get("Secondary6")) if x]
    for a in adapter_list:
        if provider == "DHCP":
            cmd = f"Set-DnsClientServerAddress -InterfaceIndex {int(a['index'])} -ResetServerAddresses -ErrorAction Stop"
        else:
            cmd = (f"Set-DnsClientServerAddress -InterfaceIndex {int(a['index'])} -ServerAddresses "
                   f"@({','.join(ps_quote(s) for s in servers)}) -ErrorAction Stop")
        steps.append(Step("dns:" + a["name"], "raw", True, text=cmd))
    steps.append(Step("dns", "raw", True, text="Clear-DnsClientCache"))
    return steps


def set_dns(provider, adapter_list):
    """Önceki DNS'i geri alma kaydına yazar, sonra uygular."""
    recs = engine.undo_records()
    saved = recs.get("__dns__") or {}
    for a in adapter_list:
        saved.setdefault(a["guid"], {"name": a["name"], "index": a["index"], "static": _static_dns(a["guid"])})
    recs["__dns__"] = saved
    engine._save_records(recs)
    return engine.execute(dns_steps(provider, adapter_list))


def undo_dns():
    rec = engine.undo_records().get("__dns__") or {}
    steps = []
    for guid, a in rec.items():
        if a.get("static"):
            cmd = (f"Set-DnsClientServerAddress -InterfaceIndex {int(a['index'])} -ServerAddresses "
                   f"@({','.join(ps_quote(s) for s in a['static'])}) -ErrorAction Stop")
        else:
            cmd = f"Set-DnsClientServerAddress -InterfaceIndex {int(a['index'])} -ResetServerAddresses -ErrorAction Stop"
        steps.append(Step("dns:" + a["name"], "raw", True, text=cmd))
    if not steps:
        return None
    res = engine.execute(steps)
    if res["ok"]:
        recs = engine.undo_records()
        recs.pop("__dns__", None)
        engine._save_records(recs)
    return res


# ------------------------------------------------------------------------------------------------ Store uygulamaları
def appx_list():
    """appx.json + bu kullanıcıda kurulu mu (AppModel\\Repository\\Packages, yönetici istemez)."""
    installed = set()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Local Settings\Software\Microsoft\Windows"
                                                      r"\CurrentVersion\AppModel\Repository\Packages") as k:
            i = 0
            while True:
                try:
                    installed.add(winreg.EnumKey(k, i).split("_", 1)[0].lower())
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    default = set(engine.presets().get("AppxDefault") or [])
    out = []
    for k, v in engine.load("appx").items():
        pid = v.get("PackageId") or ""
        out.append({"id": k, "name": v.get("Content") or pid, "desc": v.get("Description"), "package": pid,
                    "store_id": v.get("StoreId"), "category": v.get("Category"),
                    "installed": pid.lower() in installed, "default": k in default})
    return out


def remove_appx(packages):
    """Yalnızca bu kullanıcı için (yönetici istemez): Get-AppxPackage <ad> | Remove-AppxPackage. → [(ad, ok, çıktı)]."""
    out = []
    for p in packages:
        if not re.fullmatch(r"[A-Za-z0-9.\-_]+", p):
            out.append((p, False, "geçersiz paket adı"))
            continue
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            f"Get-AppxPackage -Name {ps_quote(p)} | Remove-AppxPackage -ErrorAction Stop"],
                           capture_output=True, text=True, creationflags=NO_WINDOW, timeout=300)
        out.append((p, r.returncode == 0, (r.stdout + r.stderr).strip()))
    return out


def store_url(store_id):
    return f"ms-windows-store://pdp/?ProductId={store_id}" if store_id else None


# ------------------------------------------------------------------------------------------------ winget
def winget_path():
    p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "winget.exe")
    return p if os.path.exists(p) else None


def apps():
    out = []
    for k, v in engine.load("applications").items():
        out.append({"key": k, "name": v.get("content") or k, "desc": v.get("description"), "category": v.get("category"),
                    "winget": v.get("winget"), "link": v.get("link"), "foss": bool(v.get("foss"))})
    return out


def winget_installed(timeout=120):
    """winget export → kurulu paket kimlikleri (küçük harf). winget yoksa None."""
    exe = winget_path()
    if not exe:
        return None
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        subprocess.run([exe, "export", "-o", path, "--accept-source-agreements", "--disable-interactivity"],
                       capture_output=True, creationflags=NO_WINDOW, timeout=timeout)
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return {p["PackageIdentifier"].lower() for s in data.get("Sources", []) for p in s.get("Packages", [])}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return set()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def winget_cmd(op, pkg_id):
    """op: install | upgrade | uninstall. Kaynak / paket sözleşmeleri kullanıcı onay penceresinde kabul edildiği için
    --accept-* geçilir (arayüz bunu onay metninde söyler)."""
    if not re.fullmatch(r"[A-Za-z0-9.\-_+]+", pkg_id or ""):
        raise ValueError(f"geçersiz winget kimliği {pkg_id!r}")
    exe = winget_path() or "winget"
    cmd = [exe, op, "--id", pkg_id, "-e", "--disable-interactivity", "--accept-source-agreements"]
    if op in ("install", "upgrade"):
        cmd += ["--accept-package-agreements", "--silent"]
    return cmd


def run_winget(op, ids, on_line=None):
    """Sırayla çalıştırır; her satır on_line(metin) ile akar. → [(kimlik, çıkış kodu)]."""
    res = []
    for pid in ids:
        cmd = winget_cmd(op, pid)
        if on_line:
            on_line("> " + " ".join(cmd[1:]))
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        for raw in iter(p.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            line = re.sub(r"[\r\x08]+", "", line).strip()
            if line and on_line and not re.fullmatch(r"[-\\|/ █▒░0-9.%KMGBs]+", line):
                on_line(line)
        res.append((pid, p.wait()))
    return res
