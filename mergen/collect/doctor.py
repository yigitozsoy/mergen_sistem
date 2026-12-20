"""Bilgisayar check-up'ı: tüm sekmelerin verisinden bulgular + öneriler (salt okunur; hiçbir şeyi değiştirmez).

    checkup(full=True, progress=None) → {"score": 0..100, "findings": [...], "sample": hogs() sonucu, "suspicious": [...]}

Bulgu: {id, sev ("crit" | "warn" | "info" | "ok"), area, title, detail, page, tab, cli}
  page / tab: arayüzde "Git" düğmesinin açacağı sekme; cli: aynı işi yapan / ayrıntısını veren mergen komutu.
full=False: yavaş adımlar (temizlik taraması, winget güncellemeleri, olay günlüğü) atlanır."""
import os
import time
import winreg

from ..config import log_error
from ..i18n import is_tr, t

SEV_ORDER = {"crit": 0, "warn": 1, "info": 2, "ok": 3}
POWER_SAVER = "a1841308-3538-4ab5-b2c8-5f61ab6e2f38"
GB = 1024 ** 3


def _L(tr, en):
    return tr if is_tr() else en


def _gb(n):
    v = n / GB
    s = f"{v:.1f}" if v < 100 else f"{v:.0f}"
    return (s.replace(".", ",") if is_tr() else s) + " GB"


def F(fid, sev, area, title, detail="", page=None, tab=None, cli=None):
    return {"id": fid, "sev": sev, "area": area, "title": title, "detail": detail, "page": page, "tab": tab,
            "cli": cli}


AREAS = {"security": ("Güvenlik", "Security"), "performance": ("Performans", "Performance"),
         "storage": ("Depolama", "Storage"), "stability": ("Kararlılık", "Stability"),
         "maintenance": ("Bakım", "Maintenance"), "hardware": ("Donanım", "Hardware")}


def area_name(a):
    tr, en = AREAS.get(a, (a, a))
    return _L(tr, en)


# ------------------------------------------------------------------------------------------------ denetimler
def check_security(sec):
    out = []
    d = sec.get("defender")
    others = [p for p in sec.get("products", []) if p["enabled"] and "defender" not in p["name"].lower()]
    if d is None and not others:
        out.append(F("av_unknown", "warn", "security", _L("Antivirüs durumu okunamadı", "Antivirus status unknown"),
                     _L("Windows Güvenliği'ni açıp korumanın açık olduğunu denetleyin.",
                        "Open Windows Security and check that protection is on."), cli="security"))
    elif d is not None and not d["realtime"] and not others:
        out.append(F("av_off", "crit", "security", _L("Gerçek zamanlı koruma kapalı", "Real-time protection is off"),
                     _L("Defender gerçek zamanlı koruması kapalı ve başka antivirüs yok. Windows Güvenliği › Virüs ve "
                        "tehdit koruması'ndan açın.",
                        "Defender real-time protection is off and no other antivirus is active. Turn it on in "
                        "Windows Security › Virus & threat protection."), cli="security"))
    elif d is not None and d["realtime"]:
        age = d.get("sig_age")
        if isinstance(age, int) and 0 <= age < 4000 and age > 7:
            out.append(F("av_sig_old", "warn", "security",
                         _L(f"Virüs tanımları {age} günlük", f"Virus definitions are {age} days old"),
                         _L("Windows Update'i çalıştırın ya da Windows Güvenliği'nde 'Güncelleştirmeleri denetle'.",
                            "Run Windows Update or 'Check for updates' in Windows Security."), cli="security"))
        else:
            out.append(F("av_ok", "ok", "security", _L("Defender açık ve güncel", "Defender is on and up to date"),
                         _L(f"Tanımlar {d.get('sig_version') or '—'}", f"Definitions {d.get('sig_version') or '—'}")))
        qa = d.get("quick_age")
        if isinstance(qa, int) and qa > 14 and qa < 4000:
            out.append(F("av_scan_old", "info", "security",
                         _L(f"Son hızlı tarama {qa} gün önce", f"Last quick scan was {qa} days ago"),
                         _L("Güvenlik sekmesinden hızlı tarama başlatabilirsiniz.",
                            "You can start a quick scan from the Security tab."), "security", "security",
                         "defender-scan quick --yes"))
    elif others:
        out.append(F("av_other", "ok", "security", _L("Antivirüs açık", "Antivirus is on"),
                     ", ".join(p["name"] for p in others)))
    act = [t_ for t_ in sec.get("threats", []) if t_.get("status") not in (2, 3, 4, 102, 103, 104, 105, 106, 107)]
    if sec.get("threats"):
        out.append(F("threats", "crit" if act else "info", "security",
                     _L(f"Defender {len(sec['threats'])} tehdit kaydı tutuyor",
                        f"Defender has {len(sec['threats'])} threat record(s)"),
                     "; ".join(f"{t_['name']} ({t_['time'][:10]})" for t_ in sec["threats"][:4]), "security", "security",
                     "security"))
    fw = sec.get("firewall") or {}
    off = [k for k, v in fw.items() if not v]
    if off:
        out.append(F("fw_off", "warn", "security",
                     _L("Güvenlik duvarı kapalı: " + ", ".join(off), "Firewall is off: " + ", ".join(off)),
                     _L("Windows Güvenliği › Güvenlik duvarı ve ağ koruması'ndan açın.",
                        "Turn it on in Windows Security › Firewall & network protection.")))
    elif fw:
        out.append(F("fw_ok", "ok", "security", _L("Güvenlik duvarı açık", "Firewall is on")))
    if sec.get("uac") is False:
        out.append(F("uac_off", "warn", "security", _L("Kullanıcı Hesabı Denetimi (UAC) kapalı",
                                                       "User Account Control (UAC) is off"),
                     _L("Her program sormadan yönetici olarak çalışabilir. Denetim Masası › Kullanıcı Hesapları'ndan "
                        "açın.", "Every program can run as administrator without asking. Turn it on in Control Panel "
                        "› User Accounts.")))
    return out


def check_suspicious(rows):
    out = []
    high = [r for r in rows if r["level"] == "high"]
    med = [r for r in rows if r["level"] == "medium"]
    miners = [r for r in rows if {"miner_name", "miner_cmd", "pool_port"} & set(r["codes"])]
    if miners:
        out.append(F("miner", "crit", "security",
                     _L("Kripto madencisi belirtisi: ", "Crypto-miner signs: ") + ", ".join(
                         sorted({r["name"] for r in miners})),
                     "; ".join(miners[0]["reasons"]) + _L(" — Güvenlik sekmesinde ayrıntı ve Defender taraması.",
                                                          " — details and a Defender scan in the Security tab."),
                     "security", "security", "suspicious"))
    rest_high = [r for r in high if r not in miners]
    if rest_high:
        out.append(F("susp_high", "crit", "security",
                     _L(f"{len(rest_high)} şüpheli süreç", f"{len(rest_high)} suspicious process(es)"),
                     ", ".join(f"{r['name']} ({'; '.join(r['reasons'][:2])})" for r in rest_high[:3]),
                     "security", "security", "suspicious"))
    if med:
        out.append(F("susp_med", "warn", "security",
                     _L(f"{len(med)} süreç dikkat istiyor", f"{len(med)} process(es) need attention"),
                     ", ".join(f"{r['name']} ({r['reasons'][0]})" for r in med[:3]), "security", "security",
                     "suspicious"))
    low = [r for r in rows if r["level"] == "low"]
    if low and not (high or med):
        out.append(F("susp_low", "info", "security",
                     _L(f"{len(low)} süreçte küçük belirti", f"Minor signs on {len(low)} process(es)"),
                     ", ".join(f"{r['name']} ({r['reasons'][0]})" for r in low[:3]), "security", "security"))
    if not rows:
        out.append(F("susp_ok", "ok", "security", _L("Şüpheli süreç bulunmadı", "No suspicious processes found")))
    return out


IGNORE_HOGS = {"system idle process", "memory compression", "registry", "secure system"}


def check_hogs(sample):
    from .security import group_by_name
    out = []
    groups = [g for g in group_by_name(sample["procs"]) if g["name"].casefold() not in IGNORE_HOGS]
    bg = [g for g in groups if not g["window"] and (g["cpu"] >= 30 or g["gpu"] >= 30)]
    for g in sorted(bg, key=lambda g: -(g["cpu"] + g["gpu"]))[:3]:
        what = []
        if g["cpu"] >= 30:
            what.append(_L(f"işlemci %{g['cpu']:.0f}", f"CPU {g['cpu']:.0f}%"))
        if g["gpu"] >= 30:
            what.append(_L(f"ekran kartı %{g['gpu']:.0f}", f"GPU {g['gpu']:.0f}%"))
        out.append(F("hog_" + g["name"].casefold(), "warn", "performance",
                     _L(f"Arka planda {g['name']} kaynak tüketiyor", f"{g['name']} is eating resources in the background"),
                     ", ".join(what) + _L(" — penceresi yok. Tanıdığınız bir program değilse Güvenlik sekmesine bakın.",
                                          " — it has no window. If you don't recognise it, check the Security tab."),
                     "doctor", "hogs", "hogs"))
    tot = sum(g["cpu"] for g in groups)
    if tot >= 85:
        top = max(groups, key=lambda g: g["cpu"])
        out.append(F("cpu_busy", "info", "performance", _L(f"İşlemci %{tot:.0f} dolu", f"CPU is {tot:.0f}% busy"),
                     _L(f"En çok: {top['name']} (%{top['cpu']:.0f})", f"Top: {top['name']} ({top['cpu']:.0f}%)"),
                     "doctor", "hogs", "hogs"))
    return out


def check_memory(vm):
    out = []
    if vm.percent >= 90:
        out.append(F("mem_full", "warn", "performance", _L(f"Bellek %{vm.percent:.0f} dolu", f"Memory is {vm.percent:.0f}% full"),
                     _L("Kullanılmayan programları kapatın; sık oluyorsa bellek yükseltmesine bakın (Yükseltme).",
                        "Close unused programs; if it keeps happening, see the memory upgrade (Upgrade)."),
                     "doctor", "upgrade", "upgrade"))
    if vm.total < 7.5 * GB:
        out.append(F("mem_small", "info", "hardware", _L(f"Bellek {_gb(vm.total)}", f"Memory is {_gb(vm.total)}"),
                     _L("Windows 11 ve tarayıcı için 16 GB rahat çalışır; Yükseltme sekmesi ne alınacağını söyler.",
                        "16 GB is comfortable for Windows 11 and a browser; the Upgrade tab says what to buy."),
                     "doctor", "upgrade", "upgrade"))
    return out


def check_disks():
    import psutil
    out = []
    for p in psutil.disk_partitions():
        if not p.fstype or "cdrom" in (p.opts or ""):
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        if u.total < 8 * GB:
            continue
        pct_free = u.free * 100 / u.total
        mp = p.mountpoint.rstrip("\\")
        if pct_free < 5 or u.free < 5 * GB:
            sev = "crit"
        elif pct_free < 12 or u.free < 20 * GB:
            sev = "warn"
        else:
            continue
        out.append(F("disk_free_" + mp, sev, "storage",
                     _L(f"{mp} dolmak üzere: {_gb(u.free)} boş (%{pct_free:.0f})",
                        f"{mp} is almost full: {_gb(u.free)} free ({pct_free:.0f}%)"),
                     _L("Temizlik sekmesi geçici dosyaları ve artıkları bulur; Programlar › Klasör boyutları en büyük "
                        "klasörleri gösterir; kalıcı çözüm için Yükseltme sekmesine bakın.",
                        "The Cleanup tab finds temp files and leftovers; Programs › Folder sizes shows the largest "
                        "folders; for a lasting fix see the Upgrade tab."), "cleanup", None, "cleanup"))
    return out


def check_disk_health():
    from . import system, wmi
    out = []
    for d in wmi.query("SELECT FriendlyName,HealthStatus,MediaType FROM MSFT_PhysicalDisk",
                       "root\\Microsoft\\Windows\\Storage", quiet=True):
        hs = d.get("HealthStatus")
        name = wmi.clean(d.get("FriendlyName")) or "?"
        if hs == 2:
            out.append(F("disk_bad_" + name, "crit", "storage", _L(f"{name} sağlıksız", f"{name} is unhealthy"),
                         _L("Hemen yedek alın ve diski değiştirin.", "Back up now and replace the drive."), "health"))
        elif hs == 1:
            out.append(F("disk_warn_" + name, "warn", "storage", _L(f"{name} uyarı veriyor", f"{name} reports a warning"),
                         _L("Yedek alın; Sensörler / Sağlık sekmesinde SMART değerlerine bakın.",
                            "Back up; check SMART values in Sensors / Health."), "health"))
        if system.MEDIA.get(d.get("MediaType")) == "HDD":
            out.append(F("hdd_" + name, "info", "performance", _L(f"{name} mekanik disk (HDD)",
                                                                    f"{name} is a mechanical disk (HDD)"),
                         _L("Windows bu diskteyse SSD'ye geçmek en büyük hız artışını sağlar.",
                            "If Windows is on it, moving to an SSD is the biggest speed-up."), "doctor", "upgrade"))
    return out


def check_events():
    from . import health
    out = []
    rows = health.events(days=30)
    s = health.summary(rows, 30)
    if s.get("bsod"):
        out.append(F("bsod", "crit", "stability", _L(f"Son 30 günde {s['bsod']} mavi ekran", f"{s['bsod']} blue screen(s) in 30 days"),
                     _L("Sağlık sekmesi hata kodunu ve döküm dosyasını gösterir; sık sürücü / bellek kaynaklıdır.",
                        "The Health tab shows the stop code and dump file; usually drivers / memory."), "health", None,
                     "health"))
    if s.get("whea_fatal"):
        out.append(F("whea_fatal", "crit", "stability", _L("Ölümcül donanım hatası (WHEA)", "Fatal hardware error (WHEA)"),
                     _L("İşlemci / bellek / PCIe kaynaklı; aşırı ısınma ya da hız aşırtma olabilir.",
                        "CPU / memory / PCIe related; may be overheating or overclocking."), "health"))
    if s.get("shutdown", 0) >= 2:
        out.append(F("shutdown", "warn", "stability",
                     _L(f"{s['shutdown']} beklenmedik kapanma", f"{s['shutdown']} unexpected shutdown(s)"),
                     _L("Güç kesintisi, pil, ısınma ya da donma sonrası güç düğmesi olabilir.",
                        "Power loss, battery, overheating or holding the power button after a freeze."), "health"))
    if s.get("whea", 0) >= 20:
        out.append(F("whea", "info", "stability",
                     _L(f"{s['whea']} düzeltilmiş donanım hatası (WHEA)", f"{s['whea']} corrected hardware errors (WHEA)"),
                     _L("Düzeltilmiş hatalar genelde zararsızdır (çoğu PCIe güç tasarrufu); artıyorsa BIOS / yonga seti "
                        "sürücüsünü güncelleyin.", "Corrected errors are usually harmless (mostly PCIe power saving); "
                        "if they grow, update the BIOS / chipset driver."), "health"))
    if s.get("gpu"):
        out.append(F("gpu_tdr", "warn", "stability",
                     _L(f"Ekran kartı sürücüsü {s['gpu']} kez sıfırlandı", f"Display driver reset {s['gpu']} time(s)"),
                     _L("Ekran kartı sürücüsünü güncelleyin (Aygıtlar sekmesi üretici sayfasını açar).",
                        "Update the graphics driver (the Devices tab opens the maker's page)."), "devices"))
    if s.get("disk"):
        out.append(F("disk_events", "warn", "storage",
                     _L(f"{s['disk']} disk hatası olayı", f"{s['disk']} disk error event(s)"),
                     _L("Kablo / bağlantı ya da disk sorunu; yedek alın, SMART'a bakın.",
                        "Cable / connection or drive problem; back up, check SMART."), "health"))
    if s.get("memory"):
        out.append(F("low_memory", "warn", "performance",
                     _L("Windows bellek tükenmesi bildirdi", "Windows reported running out of memory"),
                     _L("Bir program bellek sızdırıyor olabilir ya da bellek yetersiz.",
                        "A program may be leaking memory, or memory is too small."), "health"))
    crashes = [r for r in rows if r["kind"] == "app_crash"]
    if len(crashes) >= 20:
        names = {}
        for r in crashes:
            k = r.get("app") or r.get("title") or "?"
            names[k] = names.get(k, 0) + 1
        top = sorted(names.items(), key=lambda kv: -kv[1])[:3]
        out.append(F("app_crash", "info", "stability",
                     _L(f"Son 30 günde {len(crashes)} uygulama çökmesi", f"{len(crashes)} app crashes in 30 days"),
                     ", ".join(f"{n} ×{c}" for n, c in top), "health"))
    if not any(f["sev"] in ("crit", "warn") for f in out):
        out.append(F("stable_ok", "ok", "stability", _L("Son 30 günde mavi ekran / beklenmedik kapanma yok",
                                                       "No blue screens / unexpected shutdowns in 30 days")))
    for tr in health.trends():
        if tr["alert"] in ("battery_low", "battery_drop"):
            out.append(F("battery", "warn" if tr["alert"] == "battery_low" else "info", "hardware",
                         _L(f"Pil sağlığı %{tr['last']:.0f}", f"Battery health {tr['last']:.0f}%"),
                         _L("Pil eskiyor; prizde sürekli çalışıyorsa üretici yazılımında şarj sınırı (%80) açın.",
                            "The battery is wearing; if it's always plugged in, enable a charge limit (80%) in the "
                            "maker's software."), "health"))
        elif tr["alert"].startswith("smart") or tr["alert"].startswith("disk"):
            out.append(F("trend_" + tr["id"], "warn", "storage", f"{tr['name']}: {tr['last']}",
                         _L("Disk ömrü azalıyor — yedek alın.", "Drive life is low — back up."), "health"))
    return out


def check_startup():
    from . import startup
    rows = [r for r in startup.collect() if r.get("enabled")]
    n = len(rows)
    if n >= 10:
        return [F("startup_many", "warn" if n >= 15 else "info", "performance",
                  _L(f"Açılışta {n} program başlıyor", f"{n} programs start with Windows"),
                  _L("Gerekmeyenleri Programlar › Başlangıç'tan kapatın (silinmez, geri açılabilir).",
                     "Turn off the ones you don't need in Programs › Startup (nothing is deleted)."),
                  "programs", "startup", "startup")]
    return [F("startup_ok", "ok", "performance", _L(f"Açılışta {n} program", f"{n} startup programs"))]


def check_cleanup():
    from . import cleanup
    rows = cleanup.scan()
    total = sum(r["size"] for r in rows)
    if total >= 3 * GB:
        top = [r for r in sorted(rows, key=lambda r: -r["size"]) if r["size"] >= GB // 10][:3]
        return [F("cleanup", "warn" if total >= 15 * GB else "info", "storage",
                  _L(f"{_gb(total)} temizlenebilir", f"{_gb(total)} can be cleaned up"),
                  ", ".join(f"{t('cl_' + r['key'])} {_gb(r['size'])}" for r in top), "cleanup", None, "cleanup")]
    return []


def check_updates():
    from . import updates
    rows, err = updates.list_upgrades(timeout=90)
    if err == "missing":
        return [F("winget_missing", "info", "maintenance", _L("winget yok", "winget is missing"),
                  _L("Microsoft Store'dan 'Uygulama Yükleyicisi'ni kurun.", "Install 'App Installer' from the Store."))]
    if rows:
        return [F("updates", "info" if len(rows) < 10 else "warn", "maintenance",
                  _L(f"{len(rows)} program güncellemesi var", f"{len(rows)} program update(s) available"),
                  ", ".join(r.get("name") or r.get("id") for r in rows[:5]), "programs", "updates", "updates")]
    return [F("updates_ok", "ok", "maintenance", _L("Programlar güncel", "Programs are up to date"))]


def check_problems():
    """Çözüm sekmesinin kritik / uyarı bulguları (ne çalışmıyor, yedek, erişim)."""
    from . import protect, troubleshoot
    out = []
    for rows, tab, cli in ((troubleshoot.topics(), "fxsolve", "fix"), (protect.backup(), "fxbackup", "backup"),
                           (protect.access(), "fxaccess", "access")):
        for x in rows:
            for f in x["findings"]:
                if f["sev"] in ("crit", "warn") and f["id"] not in ("reboot", "startup"):     # bunlar check-up'ta zaten var
                    sev = "warn" if f["sev"] == "crit" and tab == "fxsolve" else f["sev"]
                    out.append(F(f"{x['key']}_{f['id']}", sev, "security" if tab == "fxaccess" else "maintenance",
                                 f"{x['title']}: {f['title']}", " ".join(s for s in (f["why"], f["fix"]) if s),
                                 "security" if tab == "fxaccess" else "fix", tab, cli))
    return out


def check_harden(res=None):
    """Güvenlik karnesi: tek özet bulgu (her kapalı ayar ayrı uyarı olsaydı puan çökerdi) + varsa kritik maddeler."""
    from . import harden
    res = res or harden.run_all()
    items = res["items"]
    bad = [i for i in items if i["sev"] in ("crit", "warn")]
    out = [F(f"hd_{i['id']}", "crit", "security", i["title"] + ": " + i["state"], i["why"], "security", "harden", "harden")
           for i in items if i["sev"] == "crit"]
    s = res["score"]
    if bad or s < 90:
        out.append(F("harden", "warn" if s < 60 else "info", "security",
                     _L(f"Güvenlik karnesi {s}/100 ({harden.grade(s)})", f"Security scorecard {s}/100 ({harden.grade(s)})"),
                     _L("Kapalı önerilen ayarlar: ", "Recommended settings that are off: ") + ", ".join(i["title"] for i in bad[:5])
                     if bad else _L("Birkaç küçük öneri var.", "A few minor suggestions."), "security", "harden", "harden"))
    else:
        out.append(F("harden", "ok", "security", _L(f"Güvenlik karnesi {s}/100", f"Security scorecard {s}/100")))
    return out


def check_netsec(topics=None):
    """Ağ güvenliğinin kritik / uyarı bulguları (güvenlik duvarı check_security'de zaten var)."""
    from . import netsec
    if topics is None:
        topics = netsec.verdict(netsec.gather())
    out = []
    for x in topics:
        for f in x["findings"]:
            if f["sev"] in ("crit", "warn") and not f["id"].startswith("fw_"):
                out.append(F(f"net_{f['id']}", f["sev"], "security", f["title"],
                             " ".join(s for s in (f["why"], f["fix"]) if s), "security", "netsec", "net security"))
    return out


def _reboot_pending():
    keys = [r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"]
    for k in keys:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, k))
            return True
        except OSError:
            pass
    return False


def check_system():
    import psutil
    from . import power, wmi
    out = []
    up = time.time() - psutil.boot_time()
    if up > 7 * 86400:
        out.append(F("uptime", "info", "maintenance",
                     _L(f"{int(up // 86400)} gündür yeniden başlatılmadı", f"Not restarted for {int(up // 86400)} days"),
                     _L("Yeniden başlatmak bekleyen güncellemeleri kurar ve sızan belleği boşaltır.",
                        "A restart installs pending updates and frees leaked memory.")))
    if _reboot_pending():
        out.append(F("reboot", "info", "maintenance", _L("Güncelleme için yeniden başlatma bekliyor",
                                                         "A restart is pending for updates")))
    try:
        ps = power.power_status()
        plan = (power.active_plan() or "").lower()
        if ps.get("ac") and plan == POWER_SAVER:
            out.append(F("power_saver", "info", "performance", _L("Prizdeyken Güç tasarrufu planı", "Power saver plan on AC"),
                         _L("Güç sekmesinden Dengeli plana geçin.", "Switch to Balanced in the Power tab."), "device"))
    except Exception:
        pass
    probs = wmi.query("SELECT Name,ConfigManagerErrorCode FROM Win32_PnPEntity WHERE ConfigManagerErrorCode <> 0 "
                      "AND ConfigManagerErrorCode <> 22 AND ConfigManagerErrorCode <> 45", quiet=True)
    if probs:
        out.append(F("devices", "warn", "hardware",
                     _L(f"{len(probs)} aygıtta sorun var", f"{len(probs)} device(s) have a problem"),
                     ", ".join(f"{wmi.clean(p.get('Name')) or '?'} ({p.get('ConfigManagerErrorCode')})" for p in probs[:4]),
                     "devices", None, "devices --problems"))
    return out


def check_env_hygiene():
    """Yazılımsal OpenGL ortam değişkeni tuzağı, ölü PATH girdileri ve yetim OneDrive klasörleri."""
    from . import sysfix
    from ..winutil import onedrive
    out = []
    sw = sysfix.find_sw_opengl()
    if sw:
        out.append(F("sw_opengl", "warn", "performance",
                     _L("Yazılımsal OpenGL zorlaması aktif (GPU kullanılmıyor olabilir)",
                        "Software OpenGL override is active (GPU may be bypassed)"),
                     ", ".join(f"{k}={v}" for k, v, _ in sw)
                     + _L(" — Qt / Mesa uygulamaları ekran kartı yerine CPU kullanır.",
                          " — Qt / Mesa apps render on CPU instead of GPU."),
                     "programs", None, "fix-safe --yes"))
    dp = sysfix.find_dead_path()
    bad_p = dp["dead"] + dp["dups"]
    if len(bad_p) >= 2:
        out.append(F("dead_path", "info", "maintenance",
                     _L(f"Kullanıcı PATH'inde {len(bad_p)} geçersiz / tekrarlı yol",
                        f"{len(bad_p)} dead / duplicate entries in User PATH"),
                     "; ".join(bad_p[:4]), "programs", None, "fix-safe --yes"))
    try:
        orph = onedrive.orphan_folders()
        if orph:
            out.append(F("onedrive_orphan", "warn", "storage",
                         _L(f"OneDrive kapalı ama {len(orph)} klasör OneDrive'a yönlü",
                            f"OneDrive is not running but {len(orph)} folder(s) still point into OneDrive"),
                         ", ".join(f["path"] for f in orph[:4])
                         + _L(" — Ayarlar › OneDrive bölümünden yerel klasörlere geri alınabilir.",
                              " — move back to local folders in Tweaks › OneDrive."),
                         "tweaks", None))
    except Exception:
        pass
    return out


def check_bios_tpm():
    """Eski BIOS ve TPM-WMI 1796/1797 (Secure Boot UEFI CA 2023) denetimi."""
    from . import sysfix
    d = sysfix.gather_bios_tpm()
    out = []
    age = d.get("bios_age_days")
    if isinstance(age, int) and age >= 3 * 365:
        years = age // 365
        out.append(F("bios_old", "info", "hardware",
                     _L(f"BIOS {years} yıllık ({d['bios_version'] or '?'}, {d['bios_date']})",
                        f"BIOS is {years} years old ({d['bios_version'] or '?'}, {d['bios_date']})"),
                     sysfix.bios_advice(d), "system"))
    if d.get("tpm_ca_events"):
        out.append(F("tpm_ca2023", "info", "security",
                     _L("Secure Boot UEFI CA 2023 sertifikası eksik (TPM-WMI)",
                        "Secure Boot UEFI CA 2023 certificate missing (TPM-WMI)"),
                     _L(f"Son 30 günde {d['tpm_ca_events']} olay kaydedildi. ",
                        f"{d['tpm_ca_events']} event(s) in the last 30 days. ") + sysfix.bios_advice(d),
                     "health"))
    return out


# ------------------------------------------------------------------------------------------------ ana
def score(findings):
    pen = {"crit": 25, "warn": 8, "info": 2}
    return max(0, 100 - sum(pen.get(f["sev"], 0) for f in findings))


def checkup(full=True, progress=None, sample_secs=3.0):
    import psutil
    from . import security

    def step(tr, en):
        if progress:
            progress(_L(tr, en))
    findings = []
    data = {"sample": None, "suspicious": [], "security": {}}

    def run(fn, *a):
        try:
            findings.extend(fn(*a))
        except Exception as e:
            log_error(f"doctor {getattr(fn, '__name__', fn)}: {e!r}")

    step("kaynak kullanımı ölçülüyor…", "measuring resource use…")
    try:
        data["sample"] = security.hogs(sample_secs)
    except Exception as e:
        log_error(f"doctor hogs: {e!r}")
    step("güvenlik denetleniyor…", "checking security…")
    try:
        data["security"] = security.defender()
        findings.extend(check_security(data["security"]))
    except Exception as e:
        log_error(f"doctor defender: {e!r}")
    step("süreçler denetleniyor…", "checking processes…")
    if data["sample"]:
        try:
            data["suspicious"] = security.scan(sample=data["sample"])
            findings.extend(check_suspicious(data["suspicious"]))
        except Exception as e:
            log_error(f"doctor scan: {e!r}")
        run(check_hogs, data["sample"])
    run(check_memory, psutil.virtual_memory())
    step("diskler denetleniyor…", "checking disks…")
    run(check_disks)
    run(check_disk_health)
    run(check_startup)
    run(check_system)
    run(check_env_hygiene)
    if full:
        step("olay günlüğü okunuyor…", "reading the event log…")
        run(check_events)
        run(check_bios_tpm)
        step("ağ güvenliği denetleniyor…", "checking network security…")
        run(check_netsec)
        step("güvenlik ayarları denetleniyor…", "checking security settings…")
        run(check_harden)
        step("sorunlar, yedek ve erişim denetleniyor…", "checking problems, backup and access…")
        run(check_problems)
        step("temizlenebilir dosyalar ölçülüyor…", "measuring cleanable files…")
        run(check_cleanup)
        step("program güncellemeleri denetleniyor (winget)…", "checking program updates (winget)…")
        run(check_updates)
    findings.sort(key=lambda f: (SEV_ORDER.get(f["sev"], 9), f["area"]))
    data["findings"] = findings
    data["score"] = score(findings)
    data["time"] = time.time()
    return data


def cache_path():
    from ..config import DATA_DIR
    return os.path.join(DATA_DIR, "cache", "checkup.json")
