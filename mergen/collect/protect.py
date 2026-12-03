"""Çözüm sekmesi: yedek ve kurtarma + hesaplar ve uzaktan erişim denetimleri (salt okunur, yönetici istemez).

troubleshoot.py ile aynı düzen: gather_X okur, check_X saf işlevdir."""
import os
import re

from ..config import log_error
from . import wmi
from .troubleshoot import (HKCU, HKLM, _L, consent, day, events, finding, reg, run_topics, services, subkeys)

FOLDERS = {"Desktop": ("Masaüstü", "Desktop"), "Personal": ("Belgeler", "Documents"), "My Pictures": ("Resimler", "Pictures")}


# ------------------------------------------------------------------------------------------------ dosya yedeği
def gather_files():
    sh = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    od = os.environ.get("OneDrive") or reg(HKCU, r"Software\Microsoft\OneDrive", "UserFolder") or ""
    import psutil
    paths = {k: os.path.expandvars(reg(HKCU, sh, k) or "") for k in FOLDERS}
    cfg = os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\Windows\FileHistory\Configuration\Config1.xml")
    running = any((p.info["name"] or "").lower() == "onedrive.exe" for p in psutil.process_iter(["name"]))
    disks = wmi.query("SELECT DeviceId, BusType FROM MSFT_PhysicalDisk", "root\\Microsoft\\Windows\\Storage", quiet=True)
    return {"onedrive": od, "running": running, "paths": paths, "history": os.path.exists(cfg),
            "internal": sum(d.get("BusType") not in (7,) for d in disks), "external": sum(d.get("BusType") == 7 for d in disks)}


def check_files(d):
    out = []
    od = os.path.normcase(d["onedrive"]).rstrip("\\")
    inside = [k for k, p in d["paths"].items() if od and os.path.normcase(p).startswith(od + "\\")]
    names = lambda ks: ", ".join(_L(*FOLDERS[k]) for k in ks)                       # noqa: E731
    outside = [k for k in d["paths"] if k not in inside]
    if inside and not d["running"]:
        out.append(finding("od_off", "crit", _L("OneDrive çalışmıyor", "OneDrive is not running"),
                           _L(f"{names(inside)} OneDrive'da ama şu an eşitlenmiyor.", f"{names(inside)} are in OneDrive but not syncing."),
                           _L("OneDrive'ı açıp oturum açık mı bakın.", "Start OneDrive and check that you are signed in.")))
    elif inside:
        out.append(finding("od", "ok", _L(f"{names(inside)} OneDrive'a eşitleniyor", f"{names(inside)} sync to OneDrive"),
                           _L("Not: eşitleme tam yedek değildir; sildiğiniz dosya bulutta da silinir (çöp kutusunda bir süre durur).",
                              "Note: sync is not a full backup; deletions sync too.")))
    if outside and not d["history"]:
        out.append(finding("nobackup", "crit" if not inside else "warn",
                           _L(f"{names(outside)} için otomatik yedek görünmüyor", f"No automatic backup found for {names(outside)}"),
                           _L("Disk bozulursa bu klasörlerdeki dosyalar gider. Başka bir yedek programı kullanıyorsanız bunu geçin.",
                              "If the disk fails these files are lost. Ignore this if you use another backup program."),
                           _L("Dosya Geçmişi'ni bir harici diske kurun ya da OneDrive yedeğini açın.", "Set up File History on an external disk or OneDrive backup."),
                           "set_backup"))
    if d["history"]:
        out.append(finding("fh", "ok", _L("Dosya Geçmişi kurulu", "File History is set up")))
    if d["internal"] + d["external"] == 1:
        out.append(finding("one", "info", _L("Bilgisayarda tek disk var", "Only one disk"),
                           _L("Aynı disk içindeki kopya yedek sayılmaz.", "A copy on the same disk is not a backup.")))
    return out


# ------------------------------------------------------------------------------------------------ kurtarma
def gather_recovery():
    out = {"restore": reg(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore", "RPSessionInterval"),
           "dump": reg(HKLM, r"SYSTEM\CurrentControlSet\Control\CrashControl", "CrashDumpEnabled"), "bitlocker": {}}
    with wmi.com_thread():
        out["bitlocker"] = _bitlocker()
    return out


def _bitlocker():
    """{harf: durum}: 1 açık, 2 kapalı, 3 şifreleniyor, 4 çözülüyor, 5 askıda, 6 kilitli. Windows'un kendi kabuk özelliği."""
    import psutil
    import win32com.client
    out = {}
    try:
        sh = win32com.client.Dispatch("Shell.Application")
        for p in psutil.disk_partitions():
            if "fixed" in p.opts:
                ns = sh.NameSpace(p.device)
                v = ns.Self.ExtendedProperty("System.Volume.BitLockerProtection") if ns else None
                if v is not None:
                    out[p.device[:2]] = int(v)
                del ns
        del sh
    except Exception as e:
        log_error(f"bitlocker: {e!r}")
    return out


def check_recovery(d):
    out = []
    if d["restore"] == 0:
        out.append(finding("restore", "warn", _L("Sistem geri yükleme kapalı", "System restore is off"),
                           _L("Kötü bir sürücü ya da güncellemeden sonra geri dönemezsiniz.", "You cannot roll back a bad driver or update."),
                           _L("Sistem Koruması'nda C: için açın.", "Turn it on for C: in System Protection."), "sysprotect"))
    elif d["restore"]:
        out.append(finding("restore_ok", "ok", _L("Sistem geri yükleme açık", "System restore is on")))
    on = [k for k, v in d["bitlocker"].items() if v in (1, 3, 5)]
    off = [k for k, v in d["bitlocker"].items() if v == 2]
    if on:
        out.append(finding("bl_on", "info", _L(f"Disk şifreli: {', '.join(on)}", f"Encrypted: {', '.join(on)}"),
                           _L("Kurtarma anahtarı olmadan anakart değişince ya da Windows bozulunca dosyalara ulaşılamaz.",
                              "Without the recovery key your files are lost after a board swap or Windows failure."),
                           _L("Anahtarın Microsoft hesabınızda olduğuna bakın.", "Check that the key is in your Microsoft account."), "bl_key"))
    if off:
        out.append(finding("bl_off", "info", _L(f"Disk şifreli değil: {', '.join(off)}", f"Not encrypted: {', '.join(off)}"),
                           _L("Bilgisayar çalınırsa dosyalar parola olmadan okunabilir.", "If stolen, files can be read without the password."),
                           action="bl_set"))
    if d["dump"] == 0:
        out.append(finding("dump", "info", _L("Mavi ekran kaydı kapalı", "Crash dumps are off"),
                           _L("Mavi ekran olursa nedeni bulunamaz.", "Blue screens cannot be diagnosed."), "", "sysadvanced"))
    return out


# ------------------------------------------------------------------------------------------------ hesaplar
def gather_accounts():
    d = {"users": wmi.query("SELECT Name, Disabled, Lockout, SID FROM Win32_UserAccount WHERE LocalAccount=TRUE"), "admins": [],
         "autologon": reg(HKLM, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "AutoAdminLogon") == "1",
         "me": os.environ.get("USERNAME", "")}
    try:
        import win32net
        import win32security
        grp = win32security.LookupAccountSid(None, win32security.ConvertStringSidToSid("S-1-5-32-544"))[0]
        d["admins"] = [m["domainandname"].split("\\")[-1] for m in win32net.NetLocalGroupGetMembers(None, grp, 2)[0]]
    except Exception as e:
        log_error(f"admins: {e!r}")
    return d


def check_accounts(d):
    out = []
    active = [u for u in d["users"] if not u["Disabled"]]
    by = {u["Name"].lower(): u for u in active}
    adm = [a for a in d["admins"] if a.lower() in by]
    sid = lambda u, end: (u.get("SID") or "").endswith(end)                         # noqa: E731
    if any(sid(u, "-500") for u in active):
        out.append(finding("builtin", "warn", _L("Gizli yönetici hesabı açık", "The built-in administrator is enabled"),
                           _L("Bu hesap parola deneme kilidine takılmaz, o yüzden kapalı olmalı.", "It is not locked out by failed passwords."),
                           _L("Yönetici Komut İstemi'nde: net user Administrator /active:no", "As admin: net user Administrator /active:no")))
    if any(sid(u, "-501") for u in active):
        out.append(finding("guest", "warn", _L("Konuk hesabı açık", "The guest account is enabled"), action="set_users"))
    if d["autologon"]:
        out.append(finding("auto", "warn", _L("Windows parola sormadan açılıyor", "Windows signs in without a password"),
                           _L("Bilgisayarı açan herkes hesabınıza girer.", "Anyone who turns it on is signed in."), "", "set_signin"))
    others = [a for a in adm if a.lower() != d["me"].lower()]
    if others:
        out.append(finding("admins", "info", _L(f"Başka yönetici hesapları: {', '.join(others)}", f"Other administrators: {', '.join(others)}"),
                           _L("Tanımadığınız biri varsa kaldırın.", "Remove any you do not know."), "", "set_users"))
    locked = [u["Name"] for u in active if u.get("Lockout")]
    if locked:
        out.append(finding("locked", "warn", _L(f"Kilitli hesap: {', '.join(locked)}", f"Locked account: {', '.join(locked)}"),
                           _L("Çok kez yanlış parola girilmiş.", "Too many wrong passwords.")))
    return out or [finding("ok", "ok", _L(f"{len(active)} etkin hesap, sorun yok", f"{len(active)} active account(s), no problems"))]


# ------------------------------------------------------------------------------------------------ uzaktan erişim
REMOTE = {"anydesk": "AnyDesk", "teamviewer": "TeamViewer", "rustdesk": "RustDesk", "ultraviewer": "UltraViewer", "supremo": "Supremo",
          "alpemix": "Alpemix", "ammyy": "Ammyy Admin", "aeroadmin": "AeroAdmin", "screenconnect": "ScreenConnect", "splashtop": "Splashtop",
          "winvnc": "VNC", "vncserver": "VNC", "tvnserver": "TightVNC", "remoting_host": "Chrome Remote Desktop", "logmein": "LogMeIn",
          "dwagent": "DWService", "netsupport": "NetSupport", "parsecd": "Parsec", "sunloginclient": "Sunlogin"}


def gather_remote():
    import psutil
    from . import services as sv
    procs = set()
    for p in psutil.process_iter(["name"]):
        n = (p.info["name"] or "").lower()
        procs |= {v for k, v in REMOTE.items() if n.startswith(k)}
    svcs = set()
    for s in sv.collect():
        base = os.path.basename(s.get("exe") or "").lower()
        if s["start"] in ("auto", "auto_delayed"):
            svcs |= {v for k, v in REMOTE.items() if base.startswith(k)}
    logons = events("Microsoft-Windows-TerminalServices-LocalSessionManager/Operational",
                    "*[System[(EventID=21 or EventID=25) and TimeCreated[timediff(@SystemTime) <= 2592000000]]]", 100) or []
    return {"rdp": reg(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections") == 0,
            "nla": reg(HKLM, r"SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp", "UserAuthentication"),
            "assist": reg(HKLM, r"SYSTEM\CurrentControlSet\Control\Remote Assistance", "fAllowToGetHelp") == 1,
            "svc": services(["sshd", "WinRM", "RemoteRegistry", "mrxsmb10"]), "procs": sorted(procs), "auto": sorted(svcs),
            "shares": wmi.query("SELECT Name, Path, Type FROM Win32_Share WHERE Type=0"),
            "portproxy": subvalues(r"SYSTEM\CurrentControlSet\Services\PortProxy\v4tov4\tcp"),
            "smb1": reg(HKLM, r"SYSTEM\CurrentControlSet\Services\mrxsmb10", "Start"),
            "logons": [(t, x.get("Address") or "") for t, _i, x in logons if (x.get("Address") or "LOCAL").upper() not in ("LOCAL", "YEREL")]}


def subvalues(path):
    import winreg
    try:
        with winreg.OpenKey(HKLM, path) as k:
            return [winreg.EnumValue(k, i)[:2] for i in range(winreg.QueryInfoKey(k)[1])]
    except OSError:
        return []


def check_remote(d):
    out = []
    if d["rdp"]:
        out.append(finding("rdp", "warn", _L("Uzak Masaüstü açık", "Remote Desktop is on"),
                           _L("Parolayı bilen biri ağdan bağlanabilir.", "Anyone with the password can connect over the network.")
                           + ("" if d["nla"] != 0 else _L(" Ağ düzeyinde doğrulama da kapalı.", " Network level authentication is off too.")),
                           _L("Kullanmıyorsanız kapatın.", "Turn it off if unused."), "set_rdp"))
    if d["logons"]:
        t, _a = d["logons"][0]
        out.append(finding("logons", "warn", _L(f"Son 30 günde {len(d['logons'])} uzak oturum açılmış", f"{len(d['logons'])} remote sign-ins in 30 days"),
                           _L("Son: ", "Latest: ") + day(t), _L("Siz değilseniz parolanızı değiştirin.", "If it was not you, change your password.")))
    if d["procs"] or d["auto"]:
        names = sorted(set(d["procs"]) | set(d["auto"]))
        out.append(finding("tools", "warn" if d["auto"] else "info", _L(f"Uzaktan bağlantı programı: {', '.join(names)}", f"Remote control software: {', '.join(names)}"),
                           _L("Windows ile kendiliğinden başlıyor: ", "Starts with Windows: ") + ", ".join(d["auto"]) if d["auto"] else
                           _L("Şu an çalışıyor.", "Running now."),
                           _L("Siz kurmadıysanız kaldırın; dolandırıcılar bu programları kullanır.", "Remove it if you did not install it; scammers use these."), "programs"))
    for n, tr, en in (("sshd", "SSH sunucusu", "SSH server"), ("RemoteRegistry", "Uzak Kayıt Defteri", "Remote Registry")):
        if d["svc"].get(n, {}).get("state") == "running":
            out.append(finding(n, "info", _L(f"{tr} çalışıyor", f"{en} is running"), _L("Ağdan bağlanılabilir.", "Reachable from the network."), "", "services"))
    if d["smb1"] is not None and d["smb1"] != 4:
        out.append(finding("smb1", "warn", _L("Eski dosya paylaşım protokolü (SMB1) açık", "SMB1 is enabled"),
                           _L("WannaCry virüsü bu açıktan yayılmıştı.", "WannaCry spread through it."),
                           _L("Windows özelliklerinden SMB 1.0'ı kaldırın (çok eski NAS / yazıcı gerektirmiyorsa).", "Remove SMB 1.0 in Windows features."), "features"))
    if d["shares"]:
        out.append(finding("shares", "info", _L(f"Ağda paylaşılan {len(d['shares'])} klasör", f"{len(d['shares'])} shared folder(s)"),
                           ", ".join(f"{s['Name']} ({s['Path']})" for s in d["shares"][:5]), "", "fsmgmt"))
    if d["portproxy"]:
        out.append(finding("proxy", "warn", _L("Gizli bağlantı yönlendirmesi var (portproxy)", "Port forwarding is set (portproxy)"),
                           ", ".join(f"{a} → {b}" for a, b in d["portproxy"][:4]),
                           _L("WSL / geliştirme için siz kurmadıysanız şüphelidir.", "Suspicious unless you set it up.")))
    return out or [finding("ok", "ok", _L("Uzaktan erişim kapalı", "Remote access is off"))]


# ------------------------------------------------------------------------------------------------ kim kamerayı / mikrofonu kullandı
def gather_privacy():
    return {c: consent(c) for c in ("webcam", "microphone", "location")}


def check_privacy(d):
    out = []
    for cap, tr, en in (("webcam", "Kamerayı", "camera"), ("microphone", "Mikrofonu", "microphone"), ("location", "Konumu", "location")):
        apps = d[cap]["apps"]
        if apps:
            out.append(finding(cap, "info", _L(f"{tr} en son kullananlar", f"Last to use the {en}"),
                               "\n".join(f"{a['name']} · " + (_L("şu an kullanıyor", "in use now") if a["now"] else day(a["start"])) for a in apps[:6])))
    return out or [finding("ok", "ok", _L("Kullanan program kaydı yok", "No usage recorded"))]


# ------------------------------------------------------------------------------------------------ tarayıcı / ayar zorlaması
def gather_forced():
    out = []
    for b, p in (("Chrome", r"SOFTWARE\Policies\Google\Chrome"), ("Edge", r"SOFTWARE\Policies\Microsoft\Edge"), ("Brave", r"SOFTWARE\Policies\BraveSoftware\Brave")):
        for hive in (HKLM, HKCU):
            import winreg
            try:
                with winreg.OpenKey(hive, p + r"\ExtensionInstallForcelist") as k:
                    for i in range(winreg.QueryInfoKey(k)[1]):
                        out.append((b, str(winreg.EnumValue(k, i)[1])))
            except OSError:
                pass
    ifeo = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
    hijack = [(n, reg(HKLM, f"{ifeo}\\{n}", "Debugger")) for n in subkeys(HKLM, ifeo)]
    return {"ext": out, "hijack": [(n, v) for n, v in hijack if v],
            "noav": reg(HKLM, r"SOFTWARE\Policies\Microsoft\Windows Defender", "DisableAntiSpyware") == 1,
            "taskmgr": reg(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Policies\System", "DisableTaskMgr") == 1,
            "regedit": (reg(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Policies\System", "DisableRegistryTools") or 0) > 0}


def check_forced(d):
    out = []
    if d["ext"]:
        out.append(finding("ext", "warn", _L(f"Tarayıcıya zorla kurulan {len(d['ext'])} eklenti", f"{len(d['ext'])} forced browser extension(s)"),
                           ", ".join(f"{b}: {re.split('[;]', v)[0]}" for b, v in d["ext"][:4]),
                           _L("İş yeri bilgisayarı değilse reklam yazılımı olabilir.", "Unless this is a work PC it may be adware.")))
    if d["hijack"]:
        out.append(finding("ifeo", "info", _L("Bazı programların yerine başkası açılıyor", "Some programs are redirected"),
                           ", ".join(f"{n} → {str(v)[:60]}" for n, v in d["hijack"][:4]),
                           _L("Process Explorer gibi araçlar bunu yapar; tanımıyorsanız şüphelidir.", "Tools like Process Explorer do this; otherwise suspicious.")))
    for k, tr, en in (("noav", "Antivirüs bir kuralla kapatılmış", "Antivirus disabled by policy"),
                      ("taskmgr", "Görev Yöneticisi engellenmiş", "Task Manager is blocked"), ("regedit", "Kayıt Defteri engellenmiş", "Registry editor is blocked")):
        if d[k]:
            out.append(finding(k, "crit", _L(tr, en), _L("Zararlı yazılımlar bunu yapar.", "Malware does this."),
                               _L("Güvenlik taraması yapın.", "Run a security scan."), "scan"))
    return out or [finding("ok", "ok", _L("Zorlanmış ayar yok", "No forced settings"))]


BACKUP = [("files", ("Dosyalarınızın yedeği", "Your files"), gather_files, check_files),
          ("recovery", ("Kurtarma ve şifreleme", "Recovery and encryption"), gather_recovery, check_recovery)]
ACCESS = [("remote", ("Uzaktan erişim", "Remote access"), gather_remote, check_remote),
          ("accounts", ("Hesaplar", "Accounts"), gather_accounts, check_accounts),
          ("forced", ("Zorlanmış ayarlar", "Forced settings"), gather_forced, check_forced),
          ("privacy", ("Kamera, mikrofon, konum", "Camera, microphone, location"), gather_privacy, check_privacy)]


def backup(progress=None):
    return run_topics(BACKUP, progress=progress)


def access(progress=None):
    return run_topics(ACCESS, progress=progress)
