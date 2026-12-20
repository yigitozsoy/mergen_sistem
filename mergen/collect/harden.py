"""Güvenlik karnesi: Windows'un koruma ayarları açık mı?

gather() Windows'tan okur (salt okunur, yönetici istemez, ~0,5 sn), evaluate(veri) saf işlevdir ve madde listesi
döndürür. Madde: {id, group, weight, sev ("ok" | "info" | "warn" | "crit"), title, state, why, fix, action}.
action: {"kind": "fix"} (mergen düzeltir, FIXES'te tanımlı, geri alınabilir) ya da {"kind": "uri", "uri": …} (Windows'un
kendi sayfası açılır; çekirdek yalıtımı, bulut koruması gibi Windows'un kendi denetimini yapması gereken ayarlar).

Düzeltmeler WinUtil motoruyla (winutil/engine.py) uygulanır: önce tam adım listesi gösterilir, uygulamadan ÖNCE gerçek eski
değerler tweaks-undo.json'a "__hd_<id>" anahtarıyla yazılır, yönetici adımları tek UAC'lı betikle. PowerShell ile yapılan
(Defender) düzeltmelerin geri alma betiği o anki gerçek değerden kurulur ve aynı kayda yazılır.

Bilerek dokunulmayanlar: bellek bütünlüğü (HVCI) ve LSA koruması uyumsuz sürücü / eklenti varsa açılışı bozabilir — Windows'un
Çekirdek yalıtımı sayfası bunu kendisi denetler, oraya yönlendirilir. Fidye yazılımı koruması (Denetimli klasör erişimi)
Masaüstü / Belgeler'e yazan programları (git, oyun kayıtları) engelleyebilir — yalnızca bilgi ve Windows sayfası."""
import datetime
import json
import os
import re
import sys

from ..config import DATA_DIR, log_error
from ..i18n import is_tr
from .troubleshoot import HKCU, HKLM, reg, run

CACHE = os.path.join(DATA_DIR, "cache", "harden.json")
WEIGHT = {"crit": 3, "warn": 2, "info": 1}
GROUPS = ("core", "defender", "windows", "network")
UNDO_PREFIX = "__hd_"


def _L(tr, en):
    return tr if is_tr() else en


def group_title(g):
    return {"core": _L("Çekirdek ve önyükleme", "Kernel and boot"), "defender": _L("Microsoft Defender", "Microsoft Defender"),
            "windows": _L("Windows", "Windows"), "network": _L("Ağ ve hesaplar", "Network and accounts")}[g]


# Saldırı yüzeyi azaltma (ASR) kuralları — Microsoft'un belgelediği kimlikler. STANDARD: Microsoft'un "standart koruma"
# diye önerdiği, iş akışını bozmayan üç kural.
ASR = {
    "56a863a9-875e-4185-98a7-b882c64b5ce5": ("Savunmasız imzalı sürücülerin kötüye kullanımını engelle",
                                             "Block abuse of exploited vulnerable signed drivers"),
    "9e6c4e1f-7d60-472f-ba1a-a39ef669e4b2": ("LSASS'tan parola çalınmasını engelle", "Block credential stealing from LSASS"),
    "e6db77e5-3df2-4cf1-b95a-636979351e5b": ("WMI aboneliğiyle kalıcılığı engelle", "Block persistence through WMI event subscription"),
    "be9ba2d9-53ea-4cdc-84e5-9b1eeee46550": ("E-postadan gelen çalıştırılabilir içeriği engelle", "Block executable content from email"),
    "d4f940ab-401b-4efc-aadc-ad5f3c50688a": ("Office'in alt süreç başlatmasını engelle", "Block Office apps from creating child processes"),
    "3b576869-a4ec-4529-8536-b80a7769e899": ("Office'in çalıştırılabilir içerik üretmesini engelle", "Block Office from creating executable content"),
    "75668c1f-73b5-4cf0-bb93-3ecf5cb7cc84": ("Office'in başka süreçlere kod enjekte etmesini engelle", "Block Office code injection"),
    "d3e037e1-3eb8-44c8-a917-57927947596d": ("JavaScript / VBScript'in indirilen programı başlatmasını engelle",
                                             "Block JS/VBS from launching downloaded executables"),
    "5beb7efe-fd9a-4556-801d-275e5ffc04cc": ("Gizlenmiş betikleri engelle", "Block obfuscated scripts"),
    "92e97fa1-2edf-4476-bdd6-9dd0b4dddc7b": ("Office makrolarından Win32 API çağrılarını engelle", "Block Win32 API calls from Office macros"),
    "01443614-cd74-433a-b99e-2ecdc07bfc25": ("Yaygın / yaşı / güveni belirsiz programları engelle",
                                             "Block executables unless they meet prevalence, age or trust criteria"),
    "c1db55ab-c21a-4637-bb3f-a12568109d35": ("Fidye yazılımına karşı gelişmiş koruma", "Use advanced protection against ransomware"),
    "d1e49aac-8f56-4280-b9ba-993a6d77406c": ("PSExec / WMI ile süreç başlatmayı engelle", "Block process creations from PSExec and WMI"),
    "b2b3f03d-6a65-4f7b-a9c7-1c7ef74a9ba4": ("USB'den imzasız süreçleri engelle", "Block untrusted processes from USB"),
    "26190899-1602-49e8-8b27-eb1d0a1ce869": ("Office iletişim uygulamasının alt süreç başlatmasını engelle",
                                             "Block Office communication app child processes"),
    "7674ba52-37eb-4a4f-a9a1-f0f9a1619a2c": ("Adobe Reader'ın alt süreç başlatmasını engelle", "Block Adobe Reader child processes"),
    "a8f5898e-1dc8-49a9-9878-85004b8a61e6": ("Sunucu web kabuklarını engelle", "Block webshell creation for servers"),
    "33ddedf1-c6e0-47cb-833e-de6133960387": ("Güvenli kipte yeniden başlatmayı engelle", "Block rebooting machine in Safe Mode"),
    "c0033c00-d16d-4114-a5a0-dc9b3a7d2ceb": ("Kopyalanmış / taklit sistem araçlarını engelle", "Block use of copied or impersonated system tools"),
}
STANDARD_ASR = ["56a863a9-875e-4185-98a7-b882c64b5ce5", "9e6c4e1f-7d60-472f-ba1a-a39ef669e4b2",
                "e6db77e5-3df2-4cf1-b95a-636979351e5b"]
PUA_NAME = {0: "Disabled", 1: "Enabled", 2: "AuditMode"}
URI = {"core": "windowsdefender://coreisolation/", "cloud": "windowsdefender://threatsettings/",
       "appbrowser": "windowsdefender://appbrowser/", "ransom": "windowsdefender://ransomwareprotection/",
       "lock": "ms-settings:lockscreen", "power": "ms-settings:powersleep"}


# ------------------------------------------------------------------------------------------------ okuma
def _mp_preference():
    from . import wmi
    return wmi.first("SELECT PUAProtection, EnableNetworkProtection, EnableControlledFolderAccess, AttackSurfaceReductionRules_Ids, "
                     "AttackSurfaceReductionRules_Actions, MAPSReporting FROM MSFT_MpPreference",
                     "root\\Microsoft\\Windows\\Defender", quiet=True)


def _sleep_ac():
    """Prizdeyken uykuya geçme süresi (sn; 0 = hiç) ya da None. powercfg çıktısında son iki onaltılık sayı AC / DC."""
    out = run(["powercfg.exe", "/q", "SCHEME_CURRENT", "SUB_SLEEP", "STANDBYIDLE"], timeout=8)
    vals = re.findall(r"0x([0-9a-fA-F]{8})", out)
    return int(vals[-2], 16) if len(vals) >= 2 else None


def gather():
    from . import wmi
    from .security import _wmi_first
    from .winapi import tpm
    d = {"build": sys.getwindowsversion().build}
    dg = wmi.first("SELECT VirtualizationBasedSecurityStatus, SecurityServicesRunning FROM Win32_DeviceGuard",
                   "root\\Microsoft\\Windows\\DeviceGuard", quiet=True)
    d["vbs"] = dg.get("VirtualizationBasedSecurityStatus")
    d["vbs_running"] = list(dg.get("SecurityServicesRunning") or [])
    d["hvci_reg"] = reg(HKLM, r"SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity", "Enabled")
    d["blocklist"] = reg(HKLM, r"SYSTEM\CurrentControlSet\Control\CI\Config", "VulnerableDriverBlocklistEnable")
    lsa = r"SYSTEM\CurrentControlSet\Control\Lsa"
    d["ppl"] = reg(HKLM, lsa, "RunAsPPL")
    d["lmcompat"] = reg(HKLM, lsa, "LmCompatibilityLevel")
    d["wdigest"] = reg(HKLM, r"SYSTEM\CurrentControlSet\Control\SecurityProviders\WDigest", "UseLogonCredential")
    d["secure_boot"] = reg(HKLM, r"SYSTEM\CurrentControlSet\Control\SecureBoot\State", "UEFISecureBootEnabled")
    try:
        d["tpm"] = tpm()
    except Exception:
        d["tpm"] = None
    mm = r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management"
    d["spectre"] = (reg(HKLM, mm, "FeatureSettingsOverride"), reg(HKLM, mm, "FeatureSettingsOverrideMask"))
    st = _wmi_first("SELECT AMRunningMode, IsTamperProtected, RealTimeProtectionEnabled FROM MSFT_MpComputerStatus",
                    "root\\Microsoft\\Windows\\Defender")
    d["mp_mode"] = st.get("AMRunningMode")
    d["tamper"] = st.get("IsTamperProtected")
    p = _mp_preference() if st else {}
    d["pua"] = p.get("PUAProtection")
    d["netprot"] = p.get("EnableNetworkProtection")
    d["cfa"] = p.get("EnableControlledFolderAccess")
    d["maps"] = p.get("MAPSReporting")
    ids, acts = list(p.get("AttackSurfaceReductionRules_Ids") or []), list(p.get("AttackSurfaceReductionRules_Actions") or [])
    d["asr"] = {i.lower(): (acts[n] if n < len(acts) else None) for n, i in enumerate(ids)}
    d["smartscreen"] = reg(HKLM, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer", "SmartScreenEnabled")
    d["smartscreen_policy"] = reg(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\System", "EnableSmartScreen")
    sysp = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
    d["uac"] = reg(HKLM, sysp, "EnableLUA")
    d["uac_consent"] = reg(HKLM, sysp, "ConsentPromptBehaviorAdmin")
    d["uac_secure"] = reg(HKLM, sysp, "PromptOnSecureDesktop")
    d["inactivity"] = reg(HKLM, sysp, "InactivityTimeoutSecs")
    d["hide_ext"] = reg(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "HideFileExt", 1)
    pe = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
    d["autorun"] = reg(HKCU, pe, "NoDriveTypeAutoRun") or reg(HKLM, pe, "NoDriveTypeAutoRun")
    d["autoplay_off"] = reg(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\AutoplayHandlers", "DisableAutoplay")
    d["psv2"] = reg(HKLM, r"SOFTWARE\Microsoft\PowerShell\1\PowerShellEngine", "PowerShellVersion")
    d["ps_log"] = reg(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\PowerShell\ScriptBlockLogging", "EnableScriptBlockLogging")
    desk = r"Control Panel\Desktop"
    d["saver"] = (reg(HKCU, desk, "ScreenSaveActive"), reg(HKCU, desk, "ScreenSaverIsSecure"), reg(HKCU, desk, "ScreenSaveTimeOut"))
    d["sleep_ac"] = _sleep_ac()
    d["llmnr"] = reg(HKLM, r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", "EnableMulticast")
    d["guest_smb"] = (reg(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\LanmanWorkstation", "AllowInsecureGuestAuth"),
                      reg(HKLM, r"SYSTEM\CurrentControlSet\Services\LanmanWorkstation\Parameters", "AllowInsecureGuestAuth"))
    try:
        import win32net
        d["lockout"] = win32net.NetUserModalsGet(None, 3).get("lockout_threshold")
        d["min_pw"] = win32net.NetUserModalsGet(None, 0).get("min_passwd_len")
    except Exception as e:
        log_error(f"harden lockout: {e!r}")
        d["lockout"] = d["min_pw"] = None
    return d


# ------------------------------------------------------------------------------------------------ değerlendirme (saf)
def item(iid, group, weight, ok, title, state, why="", fix="", action=None, bad=None):
    """weight: crit / warn / info — ayar kapalıysa bulgunun önemi ve puandaki ağırlığı."""
    return {"id": iid, "group": group, "weight": weight, "sev": "ok" if ok else (bad or weight), "title": title, "state": state,
            "why": why, "fix": fix, "action": None if ok else action}


def _on(v):
    return _L("Açık", "On") if v else _L("Kapalı", "Off")


def _fix():
    return {"kind": "fix"}


def _uri(k):
    return {"kind": "uri", "uri": URI[k]}


def check_core(d):
    out = []
    if d.get("secure_boot") is None:
        out.append(item("secure_boot", "core", "warn", False, _L("Güvenli Önyükleme", "Secure Boot"),
                        _L("Eski (Legacy) önyükleme", "Legacy boot"),
                        _L("Açılışta çalışan zararlılara (bootkit) karşı korur; Windows 11 bunu ister.",
                           "Protects against bootkits; Windows 11 expects it."),
                        _L("BIOS'ta UEFI + Secure Boot açılır (disk GPT olmalı).", "Enable UEFI + Secure Boot in the BIOS (needs a GPT disk).")))
    else:
        out.append(item("secure_boot", "core", "warn", d["secure_boot"] == 1, _L("Güvenli Önyükleme", "Secure Boot"),
                        _on(d["secure_boot"] == 1),
                        _L("Açılışta çalışan zararlılara (bootkit) karşı korur.", "Protects against bootkits."),
                        _L("BIOS'un Security / Boot bölümünden Secure Boot açılır.", "Enable Secure Boot in the BIOS.")))
    out.append(item("tpm", "core", "info", bool(d.get("tpm")), "TPM", d.get("tpm") or _L("Yok / kapalı", "None / off"),
                    _L("BitLocker, Windows Hello ve önyükleme ölçümü bunu kullanır.", "Used by BitLocker, Windows Hello and measured boot."),
                    _L("BIOS'ta fTPM / PTT açılır.", "Enable fTPM / PTT in the BIOS.")))
    running = 2 in (d.get("vbs_running") or [])
    pending = not running and d.get("hvci_reg") == 1
    out.append(item("hvci", "core", "warn", running, _L("Bellek bütünlüğü (HVCI)", "Memory integrity (HVCI)"),
                    _L("Açık", "On") if running else _L("Yeniden başlatma bekliyor", "Pending restart") if pending else _L("Kapalı", "Off"),
                    _L("Zararlı ya da savunmasız sürücülerin çekirdeğe kod sokmasını engeller.",
                       "Stops malicious or vulnerable drivers from injecting kernel code."),
                    _L("Windows Güvenliği › Cihaz güvenliği › Çekirdek yalıtımı. Uyumsuz sürücü varsa Windows listeler; "
                       "çok eski oyun korumaları / sanal makine araçları uyumsuz olabilir.",
                       "Windows Security › Device security › Core isolation. Windows lists incompatible drivers."),
                    _uri("core"), bad="info" if pending else None))
    ppl = d.get("ppl") in (1, 2)
    out.append(item("lsa", "core", "warn", ppl, _L("LSA koruması", "LSA protection"), _on(ppl),
                    _L("Oturum parolalarının bellekten çalınmasını (mimikatz gibi) zorlaştırır.",
                       "Makes stealing sign-in secrets from memory (mimikatz) harder."),
                    _L("Çekirdek yalıtımı sayfasında \"Yerel Güvenlik Yetkilisi koruması\". Yeniden başlatma ister.",
                       "\"Local Security Authority protection\" on the Core isolation page. Needs a restart."), _uri("core")))
    bl = d.get("blocklist")
    on = bl == 1 or (bl is None and d.get("build", 0) >= 22621)
    out.append(item("blocklist", "core", "warn", on, _L("Savunmasız sürücü engel listesi", "Vulnerable driver blocklist"), _on(on),
                    _L("Saldırganların bilinen açıklı sürücülerle (eski WinRing0 gibi) çekirdeğe girmesini engeller.",
                       "Blocks known vulnerable drivers attackers use to reach the kernel."),
                    _L("mergen açar (yönetici, yeniden başlatma).", "mergen turns it on (admin, restart)."), _fix()))
    ov, mask = d.get("spectre") or (None, None)
    off = ov is not None and (ov & 3) == 3 and mask is not None and (mask & 3) == 3
    out.append(item("spectre", "core", "warn", not off, _L("İşlemci açığı korumaları (Spectre / Meltdown)", "CPU vulnerability mitigations"),
                    _L("Kapatılmış", "Disabled") if off else _L("Açık", "On"),
                    _L("Bazı \"hızlandırma\" araçları bunları kapatır; tarayıcıdaki bir sayfa bellekteki parolaları okuyabilir.",
                       "Some \"tweak\" tools disable them; a web page could read secrets from memory."),
                    _L("mergen kapatan değerleri kaldırır (yönetici, yeniden başlatma).", "mergen removes the overriding values."), _fix()))
    wd = d.get("wdigest") == 1
    out.append(item("wdigest", "core", "crit", not wd, _L("Parolaların bellekte açık tutulması (WDigest)", "Plain-text passwords in memory (WDigest)"),
                    _L("Açık", "On") if wd else _L("Kapalı", "Off"),
                    _L("Açıksa oturum parolası bellekte düz metin durur; saldırganlar bunu açar.",
                       "When on, your password sits in memory in plain text; attackers turn it on."),
                    _L("mergen kapatır (yönetici).", "mergen turns it off (admin)."), _fix()))
    return out


def check_defender(d):
    mode = (d.get("mp_mode") or "").lower()
    if not mode.startswith("normal") and not mode.startswith("edr"):
        return []                                     # başka antivirüs ya da Defender pasif: ayarları geçersiz
    out = []
    out.append(item("tamper", "defender", "warn", bool(d.get("tamper")), _L("Kurcalama koruması", "Tamper protection"),
                    _on(d.get("tamper")),
                    _L("Zararlı yazılımların Defender'ı kapatmasını engeller.", "Stops malware from turning Defender off."),
                    _L("Virüs ve tehdit koruması ayarlarından açılır.", "Turn on in Virus & threat protection settings."), _uri("cloud")))
    maps = d.get("maps") or 0
    out.append(item("cloud", "defender", "warn", maps > 0, _L("Bulut tabanlı koruma", "Cloud-delivered protection"), _on(maps > 0),
                    _L("Yeni çıkan zararlıları saniyeler içinde tanır; kapalıysa yalnızca imza güncellemesine kalır.",
                       "Recognises brand-new malware within seconds."),
                    _L("Virüs ve tehdit koruması ayarlarından açılır (kurcalama koruması mergen'in açmasına izin vermez).",
                       "Turn on in Virus & threat protection settings."), _uri("cloud")))
    pua = d.get("pua")
    out.append(item("pua", "defender", "warn", pua == 1, _L("İstenmeyen uygulama engelleme (PUA)", "Potentially unwanted app blocking"),
                    {1: _L("Açık", "On"), 2: _L("Yalnızca izleme", "Audit only")}.get(pua, _L("Kapalı", "Off")),
                    _L("Kurulumlara gizlice eklenen reklam yazılımlarını, araç çubuklarını, madencileri engeller.",
                       "Blocks adware, toolbars and miners bundled with installers."),
                    _L("mergen açar (yönetici).", "mergen turns it on (admin)."), _fix()))
    np_ = d.get("netprot")
    out.append(item("netprot", "defender", "info", np_ == 1, _L("Ağ koruması", "Network protection"),
                    {1: _L("Açık", "On"), 2: _L("Yalnızca izleme", "Audit only")}.get(np_, _L("Kapalı", "Off")),
                    _L("Tüm programların (yalnızca tarayıcının değil) dolandırıcılık / zararlı sitelere bağlanmasını engeller.",
                       "Blocks every app, not just the browser, from reaching phishing and malware sites."),
                    _L("mergen açar (yönetici).", "mergen turns it on (admin)."), _fix()))
    asr = d.get("asr") or {}
    active = [i for i, a in asr.items() if a in (1, 6)]
    std = all(asr.get(i) in (1, 6) for i in STANDARD_ASR)
    names = ", ".join(_L(*ASR[i]) if i in ASR else i for i in active[:4])
    out.append(item("asr", "defender", "info", std, _L("Saldırı yüzeyi azaltma kuralları", "Attack surface reduction rules"),
                    _L(f"{len(active)} kural etkin", f"{len(active)} rule(s) active") + (f" ({names})" if names else ""),
                    _L("Microsoft'un \"standart koruma\" kuralları: savunmasız sürücü kötüye kullanımı, LSASS'tan parola çalma ve WMI ile "
                       "kalıcılık engellenir. Günlük kullanımı etkilemez.",
                       "Microsoft's standard protection rules: vulnerable driver abuse, LSASS credential theft, WMI persistence."),
                    _L("mergen bu üç kuralı ekler (yönetici); diğer kurallara dokunmaz.", "mergen adds these three rules (admin)."), _fix()))
    cfa = d.get("cfa")
    out.append(item("cfa", "defender", "info", cfa == 1, _L("Fidye yazılımı koruması", "Ransomware protection"),
                    {1: _L("Açık", "On"), 2: _L("Yalnızca izleme", "Audit only")}.get(cfa, _L("Kapalı", "Off")),
                    _L("Belgeler / Resimler / Masaüstü'ne yalnızca güvenilen programlar yazabilir. Geliştirme araçları ve oyun "
                       "kayıtları engellenebilir, izin listesi gerekir.",
                       "Only trusted apps may write to Documents / Pictures / Desktop; dev tools and games may need allowing."),
                    _L("İsterseniz Windows Güvenliği'nden açın; önce yedeğiniz olsun.", "Turn on in Windows Security if you want."),
                    _uri("ransom")))
    return out


def check_windows(d):
    out = []
    off = str(d.get("smartscreen") or "").lower() == "off" or d.get("smartscreen_policy") == 0
    out.append(item("smartscreen", "windows", "warn", not off, "SmartScreen", _on(not off),
                    _L("İndirilen tanınmayan programları ve dolandırıcılık sitelerini çalıştırmadan önce uyarır.",
                       "Warns before running unrecognised downloads and phishing sites."),
                    _L("Uygulama ve tarayıcı denetimi sayfasından açılır.", "Turn on in App & browser control."), _uri("appbrowser")))
    if d.get("uac") == 0:
        pass                                          # UAC tamamen kapalıysa check-up / Koruma sekmesi söylüyor
    else:
        quiet = d.get("uac_consent") == 0
        out.append(item("uac_level", "windows", "warn", not quiet and d.get("uac_secure") != 0,
                        _L("Yönetici izni sorulması (UAC düzeyi)", "Admin prompt level (UAC)"),
                        _L("Hiç sormuyor", "Never asks") if quiet else _L("Güvenli masaüstü kapalı", "Secure desktop off")
                        if d.get("uac_secure") == 0 else _L("Varsayılan", "Default"),
                        _L("Programlar sizin haberiniz olmadan yönetici olabilir ya da izin penceresi taklit edilebilir.",
                           "Programs could gain admin silently, or the prompt could be spoofed."),
                        _L("mergen Windows varsayılanına döndürür (yönetici).", "mergen restores the Windows default (admin)."), _fix(),
                        bad="warn" if quiet else "info"))
    hidden = d.get("hide_ext") != 0
    out.append(item("file_ext", "windows", "warn", not hidden, _L("Dosya uzantıları görünür", "File extensions visible"),
                    _L("Gizli", "Hidden") if hidden else _L("Görünür", "Visible"),
                    _L("Gizliyken \"fatura.pdf.exe\" bir PDF gibi görünür; e-postayla gelen zararlıların en eski hilesi.",
                       "When hidden, \"invoice.pdf.exe\" looks like a PDF."),
                    _L("mergen gösterir (yönetici istemez).", "mergen shows them (no admin)."), _fix()))
    ar = d.get("autorun")
    ok = (ar is not None and (ar & 0xFF) == 0xFF) or d.get("autoplay_off") == 1
    out.append(item("autorun", "windows", "info", ok, _L("USB / CD otomatik çalıştırma", "AutoRun / AutoPlay"),
                    _L("Kapalı", "Off") if ok else _L("Açık", "On"),
                    _L("Takılan bellekten bir şeyin kendiliğinden açılmasını önler.", "Stops inserted drives from launching anything."),
                    _L("mergen kapatır (yönetici istemez).", "mergen turns it off (no admin)."), _fix()))
    v2 = d.get("psv2") is not None
    out.append(item("psv2", "windows", "warn", not v2, _L("Eski PowerShell 2.0", "Legacy PowerShell 2.0"),
                    _L("Kurulu", "Installed") if v2 else _L("Yok", "Absent"),
                    _L("Saldırganlar günlük kaydını ve antivirüs taramasını (AMSI) atlatmak için eski sürüme geçer.",
                       "Attackers downgrade to it to bypass logging and AMSI."),
                    _L("mergen Windows özelliğini kaldırır (yönetici).", "mergen removes the Windows feature (admin)."), _fix()))
    out.append(item("ps_log", "windows", "info", d.get("ps_log") == 1, _L("PowerShell betik günlüğü", "PowerShell script block logging"),
                    _on(d.get("ps_log") == 1),
                    _L("Çalışan her PowerShell betiği olay günlüğüne yazılır; bir saldırıdan sonra ne çalıştığı görülür.",
                       "Every PowerShell script is written to the event log, so you can see what ran after an incident."),
                    _L("mergen açar (yönetici).", "mergen turns it on (admin)."), _fix()))
    act, secure, tout = d.get("saver") or (None, None, None)
    try:
        saver = str(act) == "1" and str(secure) == "1" and 0 < int(tout or 0) <= 1800
    except ValueError:
        saver = False
    inact = d.get("inactivity") or 0
    sleep = d.get("sleep_ac")
    ok = saver or 0 < inact <= 1800 or (sleep is not None and 0 < sleep <= 1800)
    out.append(item("lock", "windows", "info", ok, _L("Kendiliğinden kilitlenme", "Automatic lock"),
                    _L("Var", "Yes") if ok else _L("Prizdeyken hiç kilitlenmiyor", "Never locks on AC"),
                    _L("Başından kalktığınızda bilgisayar açık kalmasın.", "So the PC does not stay open when you walk away."),
                    _L("Uyku süresi verin ya da Win+L alışkanlığı edinin; ekran kilidi ayarlarından \"ekran koruyucu\" da olur.",
                       "Set a sleep timeout or use Win+L."), _uri("power")))
    return out


def check_network(d):
    out = []
    llmnr = d.get("llmnr") == 0
    out.append(item("llmnr", "network", "info", llmnr, _L("LLMNR ad çözümlemesi", "LLMNR name resolution"),
                    _L("Kapalı", "Off") if llmnr else _L("Açık", "On"),
                    _L("Kafe / otel ağında başka bir cihaz kendini paylaşım sunucusu gibi tanıtıp parola özetinizi alabilir.",
                       "On public Wi-Fi another device can pose as a server and capture your password hash."),
                    _L("mergen kapatır (yönetici). Ev ağında cihaz adlarıyla erişim DNS / mDNS üzerinden sürer.",
                       "mergen turns it off (admin)."), _fix()))
    pol, par = d.get("guest_smb") or (None, None)
    guest = pol == 1 or (pol is None and par == 1)
    out.append(item("guest_smb", "network", "warn", not guest, _L("Parolasız ağ paylaşımına bağlanma", "Insecure guest SMB logons"),
                    _L("İzinli", "Allowed") if guest else _L("Engelli", "Blocked"),
                    _L("Sahte bir paylaşım sunucusu kimlik sormadan dosya verebilir / alabilir.",
                       "A rogue file server can serve files without authentication."),
                    _L("mergen engeller (yönetici). Çok eski NAS'lar parola isteyecek şekilde ayarlanmalı.",
                       "mergen blocks it (admin)."), _fix()))
    lm = d.get("lmcompat")
    old = lm is not None and lm < 3
    out.append(item("ntlm", "network", "warn", not old, _L("Eski NTLM / LM kimlik doğrulaması", "Legacy NTLM / LM authentication"),
                    _L(f"Düzey {lm}", f"Level {lm}") if lm is not None else _L("Varsayılan (yalnızca NTLMv2)", "Default (NTLMv2 only)"),
                    _L("Eski LM / NTLMv1 özetleri dakikalar içinde kırılır.", "Old LM / NTLMv1 hashes are cracked in minutes."),
                    _L("mergen düzey 3'e (yalnızca NTLMv2 gönder) getirir (yönetici).", "mergen sets level 3 (admin)."), _fix()))
    lo = d.get("lockout")
    if lo is not None:
        out.append(item("lockout", "network", "info", lo > 0, _L("Yanlış parola kilidi", "Account lockout"),
                        _L(f"{lo} denemede kilitlenir", f"Locks after {lo} tries") if lo else _L("Sınırsız deneme", "Unlimited tries"),
                        _L("Yerel hesap parolası sınırsız denenebilir (Uzak Masaüstü açıksa ağdan da).",
                           "The local password can be guessed forever (over the network if Remote Desktop is on)."),
                        _L("mergen 10 yanlış denemede 10 dakika kilitler (yönetici).", "mergen sets a 10-try lockout (admin)."), _fix()))
    return out


def evaluate(d):
    return check_core(d) + check_defender(d) + check_windows(d) + check_network(d)


def score(items):
    """Ağırlıklı yüzde: açık olan ayarların ağırlığı / tüm ayarların ağırlığı (0–100)."""
    tot = sum(WEIGHT[i["weight"]] for i in items)
    good = sum(WEIGHT[i["weight"]] for i in items if i["sev"] == "ok")
    return round(100 * good / tot) if tot else 100


def grade(s):
    return "A" if s >= 90 else "B" if s >= 75 else "C" if s >= 60 else "D" if s >= 40 else "E"


def run_all(progress=None):
    if progress:
        progress(_L("Güvenlik ayarları okunuyor…", "Reading security settings…"))
    d = gather()
    items = evaluate(d)
    res = {"time": datetime.datetime.now().replace(microsecond=0).isoformat(), "score": score(items), "items": items}
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
    except OSError as e:
        log_error(f"harden cache: {e!r}")
    return dict(res, data=d)          # data: düzeltmelerin geri alma betiği için (önbelleğe yazılmaz)


def cached():
    try:
        with open(CACHE, encoding="utf-8") as f:
            r = json.load(f)
        return r if isinstance(r, dict) and "items" in r else None
    except (OSError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------ düzeltmeler
def _r(path, name, typ, value, original):
    return {"Path": path, "Name": name, "Type": typ, "Value": value, "OriginalValue": original}


LSA = r"HKLM:\SYSTEM\CurrentControlSet\Control\Lsa"
SYSP = r"HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
MM = r"HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management"
RM = "<RemoveEntry>"
PSV2 = "MicrosoftWindowsPowerShellV2Root"

# id → {registry: [...], invoke: [...], undo: işlev(veri) → betik ya da sabit liste, reboot: bool}
FIXES = {
    "blocklist": {"registry": [_r(r"HKLM:\SYSTEM\CurrentControlSet\Control\CI\Config", "VulnerableDriverBlocklistEnable", "DWord", 1, RM)],
                  "reboot": True},
    "spectre": {"registry": [_r(MM, "FeatureSettingsOverride", "DWord", RM, 3), _r(MM, "FeatureSettingsOverrideMask", "DWord", RM, 3)],
                "reboot": True},
    "wdigest": {"registry": [_r(r"HKLM:\SYSTEM\CurrentControlSet\Control\SecurityProviders\WDigest", "UseLogonCredential", "DWord", 0, 1)],
                "reboot": True},
    "pua": {"invoke": ["Set-MpPreference -PUAProtection Enabled"],
            "undo": lambda d: [f"Set-MpPreference -PUAProtection {PUA_NAME.get(d.get('pua'), 'Disabled')}"]},
    "netprot": {"invoke": ["Set-MpPreference -EnableNetworkProtection Enabled"],
                "undo": lambda d: [f"Set-MpPreference -EnableNetworkProtection {PUA_NAME.get(d.get('netprot'), 'Disabled')}"]},
    "asr": {"invoke": lambda d: ["Add-MpPreference -AttackSurfaceReductionRules_Ids " + ",".join(_missing_asr(d)) +
                                 " -AttackSurfaceReductionRules_Actions " + ",".join("Enabled" for _ in _missing_asr(d))],
            "undo": lambda d: ["Remove-MpPreference -AttackSurfaceReductionRules_Ids " + ",".join(_missing_asr(d))]},
    "uac_level": {"registry": [_r(SYSP, "ConsentPromptBehaviorAdmin", "DWord", 5, 5), _r(SYSP, "PromptOnSecureDesktop", "DWord", 1, 1)]},
    "file_ext": {"registry": [_r(r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "HideFileExt", "DWord", 0, 1)],
                 "invoke": ["Invoke-WinUtilExplorerUpdate"], "undo": ["Invoke-WinUtilExplorerUpdate"]},
    "autorun": {"registry": [_r(r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer", "NoDriveTypeAutoRun", "DWord", 255, RM)]},
    "psv2": {"invoke": [f"Disable-WindowsOptionalFeature -Online -FeatureName {PSV2} -NoRestart -ErrorAction Stop | Out-Null"],
             "undo": [f"Enable-WindowsOptionalFeature -Online -FeatureName {PSV2} -All -NoRestart -ErrorAction Stop | Out-Null"]},
    "ps_log": {"registry": [_r(r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\PowerShell\ScriptBlockLogging", "EnableScriptBlockLogging",
                               "DWord", 1, RM)]},
    "llmnr": {"registry": [_r(r"HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\DNSClient", "EnableMulticast", "DWord", 0, RM)]},
    "guest_smb": {"registry": [_r(r"HKLM:\SOFTWARE\Policies\Microsoft\Windows\LanmanWorkstation", "AllowInsecureGuestAuth", "DWord", 0, RM),
                               _r(r"HKLM:\SYSTEM\CurrentControlSet\Services\LanmanWorkstation\Parameters", "AllowInsecureGuestAuth",
                                  "DWord", 0, RM)]},
    "ntlm": {"registry": [_r(LSA, "LmCompatibilityLevel", "DWord", 3, RM)]},
    "lockout": {"invoke": ["net accounts /lockoutthreshold:10 /lockoutduration:10 /lockoutwindow:10 | Out-Null"],
                "undo": lambda d: [f"net accounts /lockoutthreshold:{int(d.get('lockout') or 0)} | Out-Null"]},
}


def _missing_asr(d):
    asr = d.get("asr") or {}
    return [i for i in STANDARD_ASR if asr.get(i) not in (1, 6)]


def _scripts(v, d):
    return list(v(d) if callable(v) else v or [])


def _tweak(fid, d, undo_script=None):
    from ..winutil import engine
    f = FIXES[fid]
    return engine.Tweak(UNDO_PREFIX + fid, {"Content": fid, "registry": f.get("registry") or [],
                                            "InvokeScript": _scripts(f.get("invoke"), d),
                                            "UndoScript": undo_script if undo_script is not None else _scripts(f.get("undo"), d)})


def plan_fix(fid, d=None):
    """Düzeltmenin adımları (engine.Step listesi) — önizleme için. d: gather() verisi (Defender eski değerleri)."""
    from ..winutil import engine
    if fid not in FIXES:
        raise KeyError(fid)
    return engine.plan(_tweak(fid, d or {}))


def apply_fix(fid, d=None):
    """Uygular; önce gerçek eski değerler + geri alma betiği kaydedilir. → engine.execute sonucu."""
    from ..winutil import engine
    d = d or {}
    tw = _tweak(fid, d)
    steps = engine.plan(tw)
    engine._remember({tw.id: steps})
    recs = engine.undo_records()
    rec = recs.get(tw.id) or {}
    if "undo_ps" not in rec:
        rec["undo_ps"] = tw.undo_script
        recs[tw.id] = rec
        engine._save_records(recs)
    res = engine.execute(steps)
    res["reboot"] = bool(FIXES[fid].get("reboot"))
    return res


def can_undo(fid):
    from ..winutil import engine
    return UNDO_PREFIX + fid in engine.undo_records()


def plan_undo(fid):
    from ..winutil import engine
    rec = engine.undo_records().get(UNDO_PREFIX + fid) or {}
    return engine.plan(_tweak(fid, {}, undo_script=rec.get("undo_ps") or []), undo=True)


def undo_fix(fid):
    from ..winutil import engine
    res = engine.execute(plan_undo(fid))
    if res["ok"] or not res["elevated"]:
        engine._forget([UNDO_PREFIX + fid])
    res["reboot"] = bool(FIXES[fid].get("reboot"))
    return res


def describe(steps):
    return "\n".join(s.text if s.kind == "script" else s.describe() for s in steps)
