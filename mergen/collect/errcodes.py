"""Hata kodu açıklayıcı: "0x80070005", "5", "-2147024891", "0xC0000005", "KERNEL_SECURITY_CHECK_FAILURE" → ne demek, ne yapmalı.

Önce elle yazılmış sade açıklamalar, sonra Windows'un kendi metni (FormatMessage). Ağa çıkmaz."""
import ctypes
import re

from ..i18n import is_tr


def _L(tr, en):
    return tr if is_tr() else en


# kod → (tr anlam, en anlam, tr çözüm, en çözüm)
KNOWN = {
    0x80070005: ("Erişim engellendi: izin yok.", "Access denied.", "Programı yönetici olarak çalıştırın ya da antivirüsün engelleyip engellemediğine bakın.",
                 "Run as administrator, or check whether antivirus blocks it."),
    0x80070002: ("Dosya bulunamadı.", "File not found.", "Programı onarın ya da yeniden kurun; Windows Update'te ise güncelleme sıfırlamayı deneyin.",
                 "Repair or reinstall; for Windows Update try the update reset."),
    0x80070003: ("Klasör yolu bulunamadı.", "Path not found.", "Dosya yolunu denetleyin.", "Check the path."),
    0x80070020: ("Dosyayı başka bir program kullanıyor.", "The file is in use.", "Dosyayı kim kilitliyor alt sekmesinden programı bulun.",
                 "Use the Who locks it tab."),
    0x80070070: ("Diskte yer yok.", "Disk is full.", "Temizlik sekmesinden yer açın.", "Free up space."),
    0x80070057: ("Yanlış parametre.", "Invalid parameter.", "Programı güncelleyin; disk biçimlendirirken çıktıysa diski denetleyin.", "Update the program."),
    0x8007000D: ("Veri bozuk.", "Data is invalid.", "Dosyayı yeniden indirin; Windows dosyalarını sfc ile onarın.", "Download again; repair with sfc."),
    0x8007000E: ("Bellek yetmedi.", "Out of memory.", "Açık programları kapatın.", "Close some programs."),
    0x800F081F: ("Kaynak dosyalar bulunamadı (.NET 3.5 kurarken sık çıkar).", "Source files not found.", "İnternete bağlı olun; güncelleme servisinin açık olduğuna bakın.",
                 "Be online and check the update service."),
    0x800F0922: ("Güncelleme için sistem bölümünde yer yok ya da VPN engelliyor.", "Not enough space on the system partition, or a VPN interferes.",
                 "VPN'i kapatıp yeniden deneyin.", "Turn the VPN off and retry."),
    0x80073712: ("Windows bileşen deposu bozuk.", "The component store is corrupt.", "Windows ayarları › Özellikler'den DISM onarımını çalıştırın.", "Run the DISM repair."),
    0x80240034: ("Güncelleme indirilemedi.", "The update failed to download.", "İnterneti denetleyip yeniden deneyin.", "Check the connection and retry."),
    0x8024402C: ("Güncelleme sunucusuna ulaşılamadı.", "Could not reach the update server.", "İnternet ve vekil sunucu (proxy) ayarına bakın.", "Check the internet and proxy."),
    0x80240017: ("Bu güncelleme bu bilgisayara uygun değil.", "The update does not apply.", "Bir şey yapmaya gerek yok.", "Nothing to do."),
    0x80246007: ("Güncelleme henüz indirilmemiş.", "The update is not downloaded yet.", "Yeniden deneyin.", "Retry."),
    0x80070422: ("Gereken servis kapalı.", "The service is disabled.", "Servisler'de ilgili servisi açın.", "Enable the service."),
    0x80070643: ("Kurulum sırasında hata oldu.", "Fatal error during installation.", "Programın eski sürümünü kaldırıp yeniden kurun. WinRE güncellemesiyse kurtarma bölümü küçük olabilir.",
                 "Remove the old version and reinstall. For WinRE updates the recovery partition may be too small."),
    0x80004005: ("Belirsiz hata.", "Unspecified error.", "Olay günlüğünde aynı saatteki kayda bakın (Sağlık sekmesi).", "Check the event log at that time."),
    0x80072EE7: ("Sunucu adı çözülemedi (DNS).", "The server name could not be resolved.", "İnternet sekmesinden sınama yapın.", "Run the Internet test."),
    0x80072EFD: ("Sunucuya bağlanılamadı.", "Cannot connect.", "İnternet sekmesinden sınama yapın.", "Run the Internet test."),
    0x80072F8F: ("Güvenli bağlantı kurulamadı; saat yanlış olabilir.", "Secure connection failed; the clock may be wrong.", "Tarih ve saati denetleyin.", "Check date and time."),
    0xC0000005: ("Program, izni olmayan bir bellek alanına erişti ve çöktü.", "Access violation: the program crashed.", "Programı güncelleyin. Çok programda oluyorsa belleği sınayın.",
                 "Update it. If many programs crash, test the RAM."),
    0xC0000135: ("Gereken bir DLL dosyası yok.", "A required DLL is missing.", "Programı yeniden kurun; Visual C++ paketini kurun.", "Reinstall it and the Visual C++ runtime."),
    0xC0000142: ("Program başlatılamadı (bir DLL yüklenemedi).", "A DLL failed to initialise.", "Bilgisayarı yeniden başlatın, programı yeniden kurun.", "Restart, reinstall."),
    0xC000007B: ("32 ve 64 bit dosyalar karışmış.", "32/64-bit mismatch.", "Visual C++ paketlerini ve programı yeniden kurun.", "Reinstall Visual C++ and the program."),
    0xC0000409: ("Program kendini korumak için durdu (yığın bozuldu).", "Stack buffer overrun.", "Programı güncelleyin.", "Update the program."),
    0xC00000FD: ("Yığın taştı.", "Stack overflow.", "Programı güncelleyin.", "Update the program."),
    0xC0000017: ("Bellek yetmedi.", "Not enough memory.", "Açık programları kapatın, sanal belleği denetleyin.", "Close programs; check the page file."),
    0xE0434352: ("Bir .NET programı hata verdi.", "A .NET program threw an exception.", "Programı ve .NET'i güncelleyin.", "Update the program and .NET."),
    0xC0000022: ("Erişim engellendi.", "Access denied.", "Yönetici olarak çalıştırın.", "Run as administrator."),
    0xC004F074: ("Windows etkinleştirme sunucusuna ulaşılamadı.", "The activation server could not be reached.", "İnterneti ve saati denetleyin.", "Check the internet and clock."),
    0xC004C003: ("Ürün anahtarı engellenmiş.", "The product key is blocked.", "Anahtarı satın aldığınız yere başvurun.", "Contact the seller."),
    0x0000011B: ("Ağdaki yazıcıya bağlanılamadı (güvenlik güncellemesi).", "Cannot connect to the network printer.", "İki bilgisayarı da güncelleyin; yazıcıyı IP ile ekleyin.",
                 "Update both PCs; add the printer by IP."),
    0x00000709: ("Varsayılan yazıcı ayarlanamadı.", "Default printer could not be set.", "Ayarlar'da Windows varsayılanı yönetsin seçeneğini kapatın.", "Turn off automatic default printer."),
    0x00000BCB: ("Yazıcı sürücüsü indirilemedi.", "Printer driver could not be downloaded.", "Sürücüyü üreticinin sitesinden kurun.", "Install the maker's driver."),
    1603: ("Kurulum sırasında önemli hata.", "Fatal installation error.", "Yönetici olarak deneyin, eski sürümü kaldırın.", "Run as admin, remove the old version."),
    1618: ("Başka bir kurulum sürüyor.", "Another installation is running.", "Bitmesini bekleyin ya da yeniden başlatın.", "Wait or restart."),
    3010: ("Kurulum tamam, yeniden başlatma gerekiyor.", "Success, a restart is needed.", "Bilgisayarı yeniden başlatın.", "Restart."),
}

# Mavi ekran (bugcheck) kodu → sade neden
STOP = {
    0x0A: ("Genelde sürücü hatası ya da bozuk bellek.", "Usually a driver or bad RAM."), 0x1A: ("Bellek yönetimi: RAM'i sınayın.", "Memory management: test the RAM."),
    0x1E: ("Bir sürücü hata verdi.", "A driver faulted."), 0x3B: ("Sürücü ya da sistem dosyası hatası.", "Driver or system file fault."),
    0x50: ("Bozuk bellek, disk ya da sürücü.", "Bad RAM, disk or driver."), 0x7B: ("Windows diskine ulaşılamadı (BIOS disk kipi değişmiş olabilir).", "Boot disk not reachable."),
    0x7E: ("Sürücü hatası.", "Driver fault."), 0x9F: ("Bir sürücü uykuya geçerken takıldı.", "A driver hung during a power change."),
    0xC2: ("Sürücü belleği yanlış kullandı.", "Bad pool use by a driver."), 0xD1: ("Sürücü hatası (çoğunlukla ağ sürücüsü).", "Driver fault (often network)."),
    0xEF: ("Önemli bir Windows süreci durdu; disk sorunu olabilir.", "A critical process died; maybe the disk."), 0xF4: ("Önemli süreç durdu; disk bağlantısına bakın.", "Critical object ended; check the disk."),
    0x116: ("Ekran kartı sürücüsü yanıt vermedi.", "The graphics driver stopped responding."), 0x119: ("Ekran kartı sürücüsü hatası.", "Graphics driver fault."),
    0x124: ("Donanım hatası: ısı, hız aşırtma, işlemci ya da güç kaynağı.", "Hardware error: heat, overclock, CPU or PSU."),
    0x133: ("Bir sürücü işlemciyi çok uzun tuttu (eski SSD yazılımı olabilir).", "A driver held the CPU too long."),
    0x139: ("Çekirdek güvenlik denetimi: bozuk sürücü ya da bellek.", "Kernel security check: driver or RAM."), 0x154: ("Depolama deposu hatası: diski sınayın.", "Store fault: test the disk."),
    0x1CA: ("Sanal makine zamanlayıcısı durdu.", "Synthetic watchdog timeout."),
}


def parse(text):
    """Metindeki kod → 32 bit sayı ya da None."""
    s = (text or "").strip().replace("_", "")
    m = re.search(r"0x([0-9a-fA-F]{1,8})\b", s) or re.fullmatch(r"([0-9a-fA-F]{8})", s)
    if m:
        return int(m.group(1), 16)
    m = re.search(r"-?\d{1,10}", s)
    if m and -0x80000000 <= int(m.group()) <= 0xFFFFFFFF:
        return int(m.group()) & 0xFFFFFFFF
    return None


def system_text(code, module=None):
    """Windows'un kendi açıklaması ("" = yok)."""
    k32 = ctypes.WinDLL("kernel32")
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    k32.FormatMessageW.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_wchar_p,
                                   ctypes.c_uint32, ctypes.c_void_p]
    buf = ctypes.create_unicode_buffer(2048)
    flags, src = 0x1200, None
    if module:
        src = k32.GetModuleHandleW(module)
        if not src:
            return ""
        flags = 0xA00
    if not k32.FormatMessageW(flags, src, code, 0, buf, 2048, None):
        return ""
    return " ".join(buf.value.split())


def explain(text):
    """→ [{code, kind ("windows" | "stop" | "nt"), text, fix, raw}] (en olası önce; boş = bilinmiyor)."""
    from .health import BUGCHECK
    s = (text or "").strip()
    code = parse(s)
    out = []
    names = {v.upper(): k for k, v in BUGCHECK.items()}
    key = re.sub(r"[^A-Z0-9]+", "_", s.upper()).strip("_")
    named = key in names
    if named:
        code = names[key]
    if code is None:
        return out
    hexa = f"0x{code:08X}" if code > 0xFFF else f"0x{code:X}"

    def add(kind, meaning, fix="", raw=""):
        out.append({"code": hexa, "kind": kind, "text": meaning, "fix": fix, "raw": raw})
    k = KNOWN.get(code)
    if k is None and code >> 16 == 0x8007:
        k = KNOWN.get(code & 0xFFFF)
    if k is None and 0 < code < 0x10000:
        k = KNOWN.get(0x80070000 | code)
    raw = "" if named else system_text(code) or (system_text(code & 0xFFFF) if code >> 16 == 0x8007 else "")
    nt = system_text(code, "ntdll.dll") if code >> 30 == 3 else ""
    if k:
        add("windows", _L(k[0], k[1]), _L(k[2], k[3]), raw or nt)
    elif nt:
        add("nt", nt)
    elif raw:
        add("windows", raw)
    if code in STOP or code in BUGCHECK:
        st = STOP.get(code)
        item = {"code": hexa, "kind": "stop", "raw": BUGCHECK.get(code, ""), "fix": _L("Ayrıntısı Sağlık sekmesinde.", "See Health."),
                "text": _L("Mavi ekran: ", "Blue screen: ") + (_L(*st) if st else BUGCHECK.get(code, ""))}
        out.insert(0 if named or (not k and code in STOP) else len(out), item)
    return out
