"""Gezinme modeli (arayüzsüz, test edilebilir): sayfa grupları, Basit / Uzman görünümü, komut paleti girdileri.

Soldaki çubukta yalnızca gruplar var; grubun sayfaları içerik alanının üstündeki ince sekme satırında. Basit
görünüm (tercih `ui_mode` = "simple") ev kullanıcısının nadiren gereksindiği sayfaları gezinmeden çıkarır; komut
paleti (Ctrl+K) yine de hepsini bulur ve açar."""
from .i18n import t

# (grup, simge, sayfalar) — sayfa sırası grup içindeki sekme sırası
GROUPS = [
    ("home", "home", ["home"]),
    ("hardware", "computer", ["system", "desk", "device", "devices", "sensors"]),
    ("monitor", "show_chart", ["performance", "processes"]),
    ("trouble", "build", ["doctor", "security", "fix", "network", "health"]),
    ("care", "tune", ["programs", "cleanup", "tweaks"]),
]
# Taşınan sekmeler: eski (sayfa, sekme) → yeni (önbellekteki check-up bulguları eski adresi taşıyabilir)
MOVED = {("doctor", "security"): ("security", "security"), ("network", "netsec"): ("security", "netsec"),
         ("fix", "fxaccess"): ("security", "fxaccess")}
SIMPLE_HIDDEN = {"devices", "sensors", "processes", "health", "tweaks"}
IT_HIDDEN = {"desk", "sensors", "performance"}
GROUP_OF = {p: g for g, _i, pages in GROUPS for p in pages}

# Paletin anladığı ek sözcükler (sayfa ya da "sayfa/sekme" anahtarı → sözcükler). Kullanıcı ekranda yazmayan
# şeyi arar: "yazıcı", "wifi şifresi", "fan", "ram"… İki dilde.
KEYWORDS = {
    "home": "ana sayfa genel sağlık özet puan home overview general health",
    "system": "dxdiag bilgi model seri işlemci cpu ram bellek ekran kartı gpu bios anakart disk pil specs info",
    "desk": "kulaklık fare klavye hoparlör mikrofon kamera bluetooth yazıcı printer usb giriş port headset mouse",
    "device": "güç fan ısı sıcaklık parlaklık klavye ışığı power plan brightness clevo",
    "devices": "aygıt yöneticisi sürücü driver device manager",
    "sensors": "sıcaklık fan voltaj watt temperature hwinfo",
    "performance": "cpu bellek ram disk ağ gpu grafik kullanım usage",
    "processes": "görev yöneticisi süreç işlem kapat sonlandır task manager kill process",
    "doctor": "check-up kontrol puan",
    "security": "güvenlik siber virüs koruma karne sertleştirme hardening security",
    "security/harden": "karne sertleştirme bellek bütünlüğü hvci lsa smartscreen uac asr pua fidye ransomware secure boot tpm spectre wdigest llmnr ntlm powershell uzantı autorun kilit hardening",
    "doctor/checkup": "check-up kontrol puan sorunlar",
    "security/security": "virüs antivirüs defender güvenlik duvarı madenci miner malware",
    "doctor/hogs": "yavaş kasıyor donuyor kaynak tüketen slow lag",
    "doctor/upgrade": "yükseltme ssd ram bellek ekle upgrade",
    "doctor/install": "program kur winget yükle install",
    "fix": "sorun çalışmıyor arıza problem troubleshoot fix-safe sysrepair sfc dism",
    "fix/fxsolve": "yazıcı printer ses gelmiyor mikrofon kamera bluetooth usb uyku windows update",
    "fix/fxchanges": "ne değişti son değişiklik changes",
    "fix/fxbackup": "yedek geri yükleme onedrive backup restore",
    "security/fxaccess": "hesap parola yönetici kullanıcı uzak masaüstü account password",
    "fix/fxconns": "bağlantı port dinleyen connections",
    "fix/fxlock": "dosya kullanımda silinmiyor kilitli locked file",
    "fix/fxcode": "hata kodu error code mavi ekran bsod",
    "fix/fxtest": "test deneme stres disk hızı stress",
    "security/netsec": "güvenlik açık port kapı upnp güvenlik duvarı firewall wps wep şifreleme dns ele geçirme hijack kara liste blacklist spamhaus uzak masaüstü rdp smb anydesk hosts vekil proxy ip güvenliği",
    "network/nettest": "hız testi speed test ping gecikme jitter titreşim kayıp dns site erişim engel açılmıyor traceroute rota mtu ipv6 cgnat oyun",
    "network": "internet wifi ağ bağlantı kopuyor yavaş modem router network",
    "network/netstatus": "internet yok bağlanmıyor kopuk no internet",
    "network/netinfo": "ip dns mac wifi şifre ağ bilgisi password",
    "network/netrouter": "modem router arayüz gateway",
    "network/netnear": "çevredeki wifi kanal sinyal channel",
    "network/netdev": "ağdaki cihazlar tara scan devices",
    "network/nethist": "kopma geçmişi disconnect history",
    "health": "mavi ekran çökme olay günlüğü crash bsod event log",
    "programs": "program kaldır uninstall yüklü uygulama",
    "programs/updates": "güncelleme update winget",
    "programs/startup": "başlangıç açılış startup yavaş açılıyor",
    "programs/services": "servis hizmet service",
    "programs/paths": "path ortam değişkeni environment",
    "programs/sizes": "büyük klasör disk dolu yer kaplayan large folder",
    "cleanup": "temizlik disk dolu yer aç geçici dosya cleanup temp",
    "tweaks": "windows ayarları telemetri debloat winutil",
    "tweaks/context": "sağ tık menüsü context menu",
    "tweaks/onedrive": "onedrive kaldır",
    "tweaks/dns": "dns cloudflare google",
}


def fold(s):
    return (s or "").replace("İ", "i").replace("I", "ı").casefold()


def mode():
    from .config import prefs
    m = prefs.get("ui_mode")
    return m if m in ("simple", "it", "expert") else "expert"


def visible_pages(group, available, ui_mode=None):
    """Grubun gezinmede görünen sayfaları (available: bu bilgisayarda kurulabilen sayfa anahtarları)."""
    ui_mode = ui_mode or mode()
    pages = next((p for g, _i, p in GROUPS if g == group), [])
    hidden = SIMPLE_HIDDEN if ui_mode == "simple" else IT_HIDDEN if ui_mode == "it" else set()
    return [p for p in pages if p in available and p not in hidden]


def entries(page_classes):
    """Komut paletinin sayfa / sekme girdileri: {kind, key, tab, title, sub, words}."""
    out = []
    by_key = {c.key: c for c in page_classes}
    for g, _icon, pages in GROUPS:
        for key in pages:
            cls = by_key.get(key)
            if cls is None:
                continue
            gname = t("group_" + g)
            out.append({"kind": "page", "key": key, "tab": None, "title": t("page_" + key),
                        "sub": gname if gname != t("page_" + key) else "", "words": KEYWORDS.get(key, "")})
            for tab, label in cls.tab_items():
                out.append({"kind": "tab", "key": key, "tab": tab, "title": label,
                            "sub": f"{gname} › {t('page_' + key)}", "words": KEYWORDS.get(f"{key}/{tab}", "")})
    return out


def search(items, query, limit=40):
    """Her sözcük başlıkta, alt satırda ya da anahtar sözcüklerde geçmeli. Başlığın başında geçen önce."""
    words = fold(query).split()
    if not words:
        return list(items)[:limit]
    scored = []
    for i, it in enumerate(items):
        title, hay = fold(it["title"]), fold(" ".join((it["title"], it.get("sub", ""), it.get("words", ""))))
        if not all(w in hay for w in words):
            continue
        s = 0 if title.startswith(words[0]) else 1 if all(w in title for w in words) else 2
        s = s * 2 + (0 if it["kind"] in ("page", "action") else 1)
        scored.append((s, i, it))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [it for _s, _i, it in scored[:limit]]


# Sayfa / alt sekmenin komut satırı karşılığı ("mergen <komut>"); konsol çekmecesi ve "CLI karşılığını kopyala".
# Anahtar "sayfa" ya da "sayfa/sekme"; <…> kullanıcının dolduracağı yer. Komut adları cli.COMMANDS'ta olmalı (smoke).
CLI = {
    "home": "summary", "system": "system", "device": "power", "devices": "devices", "sensors": "sensors",
    "performance": "perf", "processes": "procs --sort cpu --top 15",
    "doctor": "checkup", "doctor/checkup": "checkup", "doctor/hogs": "hogs",
    "security": "harden", "security/harden": "harden", "security/security": "security", "security/netsec": "net security", "security/fxaccess": "access",
    "doctor/upgrade": "upgrade-advice", "doctor/install": "bundles --installed",
    "fix": "fix", "fix/fxsolve": "fix", "fix/fxchanges": "changes", "fix/fxbackup": "backup",
    "fix/fxconns": "connections", "fix/fxlock": "who-locks <yol>", "fix/fxcode": "errcode <kod>", "fix/fxtest": "hw-test disk",
    "network": "net status", "network/netstatus": "net status", "network/netinfo": "net info",
    "network/netrouter": "net routers", "network/netnear": "net nearby", "network/netdev": "net devices",
    "network/nethist": "net history",
    "network/nettest": "net test all --yes",
    "health": "health", "programs": "programs", "programs/updates": "updates", "programs/startup": "startup",
    "programs/services": "services", "cleanup": "cleanup", "tweaks": "tweaks list", "tweaks/updates": "tweaks status",
    "tweaks/fixes": "tweaks actions", "tweaks/dns": "tweaks dns",
}


def cli_for(page, tab=None):
    """→ "mergen …" ya da None (saf)."""
    cmd = CLI.get(f"{page}/{tab}") if tab else None
    cmd = cmd or CLI.get(page)
    return f"mergen {cmd}" if cmd else None
