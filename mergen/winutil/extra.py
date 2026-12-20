"""Windows gizli özellikleri ve WinUtil tercihlerinin Türkçe meta verisi + görsel anahtarları.

WinUtil'in upstream `data/tweaks.json` dosyasına dokunulmaz; mergen'in kendi gizli Windows ayarları
burada aynı şemayla tanımlanır ve `engine.py` tarafından aynı önizleme / geri alma / test yönlendirme
motoruyla çalıştırılır."""
import os
import struct

from ..config import DATA_DIR

ICONS_DIR = os.path.join(DATA_DIR, "icons")
BLANK_ICO = os.path.join(ICONS_DIR, "blank.ico")


def ensure_blank_ico(path=None):
    """Windows 11'de kısayol okunu siyah kare olmadan kaldırmak için tam saydam 32x32 ICO üretir."""
    target = path or BLANK_ICO
    if os.path.isfile(target) and os.path.getsize(target) >= 64:
        return target
    os.makedirs(os.path.dirname(target), exist_ok=True)
    w = h = 32
    # BITMAPINFOHEADER (40 bayt): 32-bit BGRA, yükseklik 2*h (XOR + AND maskeleri)
    bih = struct.pack("<IIIHHIIIIII", 40, w, h * 2, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    xor_mask = b"\x00" * (w * h * 4)            # tam saydam piksel
    and_mask = b"\xff" * ((w // 8) * h)         # tüm bitler saydam
    img = bih + xor_mask + and_mask
    # ICONDIR (6 bayt) + ICONDIRENTRY (16 bayt)
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(img), 22)
    with open(target, "wb") as f:
        f.write(header + entry + img)
    return target


# Tercihler kategorileri (gösterim sırası)
PREF_GROUPS = (
    "desktop",     # Masaüstü ve kısayollar
    "anim",        # Animasyonlar ve hız
    "explorer",    # Dosya Gezgini
    "taskbar",     # Görev çubuğu
    "appearance",  # Görünüm ve ekran
    "input",       # Giriş ve donanım
    "system",      # Sistem ve güç
)


# mergen'in kendi gizli Windows ayarları (WinUtil tweaks.json şemasıyla birebir uyumlu)
def extra_tweaks():
    blank = BLANK_ICO
    return {
        "MergenNoShortcutArrow": {
            "Content": "Kısayol okunu kaldır",
            "Description": "Masaüstü ve klasörlerdeki kısayol simgelerinin köşesindeki küçük oku kaldırır. Siyah kare oluşmaması için şeffaf simge dosyası kullanır.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Icons",
                "Name": "29",
                "Type": "String",
                "Value": blank,
                "OriginalValue": "<RemoveEntry>",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "_ensure_blank_ico": True,
        },
        "MergenNoShortcutSuffix": {
            "Content": "\"- Kısayol\" son ekini kaldır",
            "Description": "Yeni kısayol oluşturduğunda dosya adının sonuna otomatik eklenen \"- Kısayol\" ekini kapatır.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer",
                "Name": "link",
                "Type": "Binary",
                "Value": "00000000",
                "OriginalValue": "1e000000",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenShowSuperHidden": {
            "Content": "Korunan sistem dosyalarını göster",
            "Description": "Dosya Gezgini'nde desktop.ini gibi gizli sistem dosyalarını görünür yapar. Yanlışlıkla silmemek için dikkatli kullan.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "Name": "ShowSuperHidden",
                "Type": "DWord",
                "Value": "1",
                "OriginalValue": "0",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenCompactDesktopIcons": {
            "Content": "Masaüstü simge aralığını sıkılaştır",
            "Description": "Masaüstü simgeleri arasındaki yatay ve dikey boşluğu daraltır; aynı alana daha fazla simge sığar.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [
                {
                    "Path": r"HKCU:\Control Panel\Desktop\WindowMetrics",
                    "Name": "IconSpacing",
                    "Type": "String",
                    "Value": "-900",
                    "OriginalValue": "-1128",
                    "DefaultState": "false",
                },
                {
                    "Path": r"HKCU:\Control Panel\Desktop\WindowMetrics",
                    "Name": "IconVerticalSpacing",
                    "Type": "String",
                    "Value": "-900",
                    "OriginalValue": "-1128",
                    "DefaultState": "false",
                },
            ],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
        },
        "MergenNoWindowAnim": {
            "Content": "Pencere animasyonlarını kapat",
            "Description": "Pencere açma, kapatma ve simge durumuna küçültme animasyonlarını kapatır. Yazı tipi yumuşatma ve küçük resimler korunur.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Control Panel\Desktop\WindowMetrics",
                "Name": "MinAnimate",
                "Type": "String",
                "Value": "0",
                "OriginalValue": "1",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenNoTaskbarAnim": {
            "Content": "Görev çubuğu animasyonlarını kapat",
            "Description": "Görev çubuğundaki simge ve önizleme kayma animasyonlarını kapatır; geçişler anlık olur.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "Name": "TaskbarAnimations",
                "Type": "DWord",
                "Value": "0",
                "OriginalValue": "1",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenFastMenus": {
            "Content": "Menü açılma gecikmesini azalt",
            "Description": "Alt menülerin açılma beklemesini 400 ms'den 20 ms'ye indirir; menüler fareyle gelince anında açılır.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Control Panel\Desktop",
                "Name": "MenuShowDelay",
                "Type": "String",
                "Value": "20",
                "OriginalValue": "400",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenFastHover": {
            "Content": "Görev çubuğu önizleme gecikmesini azalt",
            "Description": "Görev çubuğunda bir uygulama simgesinin üstüne gelince küçük önizleme penceresinin 50 ms içinde açılmasını sağlar.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "Name": "ExtendedUIHoverTime",
                "Type": "DWord",
                "Value": "50",
                "OriginalValue": "<RemoveEntry>",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
        },
        "MergenNoTransparency": {
            "Content": "Saydamlık (Mica / Acrylic) efektlerini kapat",
            "Description": "Başlat menüsü, görev çubuğu ve pencerelerdeki bulanık saydamlık efektlerini kapatır; daha net kontrast ve daha az GPU yükü sağlar.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                "Name": "EnableTransparency",
                "Type": "DWord",
                "Value": "0",
                "OriginalValue": "1",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenFastShutdown": {
            "Content": "Kapanmayan uygulama bekleme süresini kısalt",
            "Description": "Bilgisayarı kapatırken yanıt vermeyen uygulamaları bekleme süresini kısaltır (5 sn → 2 sn).",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [
                {
                    "Path": r"HKCU:\Control Panel\Desktop",
                    "Name": "WaitToKillAppTimeout",
                    "Type": "String",
                    "Value": "2000",
                    "OriginalValue": "5000",
                    "DefaultState": "false",
                },
                {
                    "Path": r"HKCU:\Control Panel\Desktop",
                    "Name": "HungAppTimeout",
                    "Type": "String",
                    "Value": "1000",
                    "OriginalValue": "5000",
                    "DefaultState": "false",
                },
            ],
        },
        "MergenExplorerThisPC": {
            "Content": "Dosya Gezgini'ni \"Bu Bilgisayar\" ile aç",
            "Description": "Dosya Gezgini açıldığında son dosyalar (Giriş) yerine doğrudan disklerin göründüğü \"Bu Bilgisayar\" ekranını açar.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "Name": "LaunchTo",
                "Type": "DWord",
                "Value": "1",
                "OriginalValue": "2",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenExplorerFullPath": {
            "Content": "Başlık çubuğunda tam klasör yolunu göster",
            "Description": "Dosya Gezgini penceresinin başlık çubuğunda yalnızca klasör adı yerine tam yolu (C:\\...) gösterir.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\CabinetState",
                "Name": "FullPath",
                "Type": "DWord",
                "Value": "1",
                "OriginalValue": "0",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenHideGallery": {
            "Content": "Gezgin sol menüsünden \"Galeri\"yi gizle",
            "Description": "Windows 11 Dosya Gezgini'nin sol gezinti bölmesindeki Galeri girdisini gizler; dosyaların silinmez.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Classes\CLSID\{e88865ea-0e1c-4e20-9aa6-edcd0212c87c}",
                "Name": "System.IsPinnedToNameSpaceTree",
                "Type": "DWord",
                "Value": "0",
                "OriginalValue": "<RemoveEntry>",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
        },
        "MergenTaskbarSeconds": {
            "Content": "Görev çubuğu saatinde saniyeyi göster",
            "Description": "Sağ alttaki görev çubuğu saatine saniye hanesini (21:09:42) ekler.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "Name": "ShowSecondsInSystemClock",
                "Type": "DWord",
                "Value": "1",
                "OriginalValue": "0",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate"],
        },
        "MergenTaskbarLastClick": {
            "Content": "Görev çubuğunda tek tıkla son pencereye geç",
            "Description": "Aynı uygulamanın birden çok penceresi açıkken görev çubuğu simgesine tıklayınca önizleme açmak yerine son aktif pencereye geçer.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "Name": "LastActiveClick",
                "Type": "DWord",
                "Value": "1",
                "OriginalValue": "<RemoveEntry>",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
        },
        "MergenClassicAltTab": {
            "Content": "Klasik Alt+Tab görünümü",
            "Description": "Büyük canlı pencere önizlemeleri yerine hafif ve hızlı klasik simge şeridiyle Alt+Tab geçişi kullanır.",
            "category": "Customize Preferences",
            "Type": "Toggle",
            "registry": [{
                "Path": r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer",
                "Name": "AltTabSettings",
                "Type": "DWord",
                "Value": "1",
                "OriginalValue": "<RemoveEntry>",
                "DefaultState": "false",
            }],
            "InvokeScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
            "UndoScript": ["Invoke-WinUtilExplorerUpdate -action restart"],
        },
    }


# Tek tık "Hızlı ve net" profili (animasyonları ve gecikmeleri kapatır; ClearType ve küçük resimleri korur)
FAST_PROFILE_IDS = [
    "MergenNoWindowAnim",
    "MergenNoTaskbarAnim",
    "MergenFastMenus",
    "MergenFastHover",
    "MergenNoTransparency",
]


# Hem mergen gizli özellikleri hem WinUtil Tercihleri için birleşik meta veri:
# tid -> {"group": ..., "visual": ..., "tr": (ad, açıklama), "en": (ad, açıklama)}
PREF_META = {
    # --- Masaüstü ve kısayollar ---
    "MergenNoShortcutArrow": {
        "group": "desktop", "visual": "shortcut_arrow",
        "tr": ("Kısayol okunu kaldır", "Masaüstü ve klasörlerdeki kısayol simgelerinin köşesindeki küçük oku kaldırır. Şeffaf simge kullandığı için siyah kare oluşmaz."),
        "en": ("Remove shortcut arrow", "Removes the small arrow overlay from shortcut icons using a transparent .ico (no black box on Windows 11)."),
    },
    "MergenNoShortcutSuffix": {
        "group": "desktop", "visual": "shortcut_suffix",
        "tr": ("\"- Kısayol\" son ekini kaldır", "Yeni kısayol oluştururken adın sonuna otomatik eklenen \"- Kısayol\" ekini kapatır."),
        "en": ("Remove \"- Shortcut\" suffix", "Stops Windows from appending \"- Shortcut\" to newly created shortcuts."),
    },
    "WPFToggleShowExt": {
        "group": "desktop", "visual": "file_ext",
        "tr": ("Dosya uzantılarını göster", "Bilinen dosya türlerinin sonundaki .pdf, .exe, .png gibi uzantıları her zaman gösterir."),
        "en": ("Show file extensions", "Always show file name extensions like .pdf, .exe, and .png in File Explorer."),
    },
    "WPFToggleHiddenFiles": {
        "group": "desktop", "visual": "hidden_files",
        "tr": ("Gizli dosya ve klasörleri göster", "AppData, .git gibi gizli işaretli klasör ve dosyaları Dosya Gezgini'nde görünür yapar."),
        "en": ("Show hidden files and folders", "Display hidden items such as AppData and .git in File Explorer."),
    },
    "MergenShowSuperHidden": {
        "group": "desktop", "visual": "super_hidden",
        "tr": ("Korunan sistem dosyalarını göster", "desktop.ini gibi korunan işletim sistemi dosyalarını gösterir. Yanlışlıkla silmemek için dikkatli kullan."),
        "en": ("Show protected OS files", "Displays protected system files such as desktop.ini in File Explorer."),
    },
    "MergenCompactDesktopIcons": {
        "group": "desktop", "visual": "icon_spacing",
        "tr": ("Masaüstü simge aralığını sıkılaştır", "Masaüstündeki simgeler arasındaki yatay ve dikey boşluğu daraltır."),
        "en": ("Compact desktop icon spacing", "Tightens horizontal and vertical spacing between desktop icons."),
    },
    # --- Animasyonlar ve hız ---
    "MergenNoWindowAnim": {
        "group": "anim", "visual": "window_anim",
        "tr": ("Pencere animasyonlarını kapat", "Pencere açma, kapatma ve küçültme animasyonlarını kapatır. Yazı tipi yumuşatma ve küçük resimler korunur."),
        "en": ("Disable window animations", "Disables minimize/maximize window animations while keeping font smoothing and thumbnails intact."),
    },
    "MergenNoTaskbarAnim": {
        "group": "anim", "visual": "taskbar_anim",
        "tr": ("Görev çubuğu animasyonlarını kapat", "Görev çubuğundaki kayma ve geçiş animasyonlarını kapatır."),
        "en": ("Disable taskbar animations", "Turns off sliding animations on the taskbar for snappier switching."),
    },
    "MergenFastMenus": {
        "group": "anim", "visual": "menu_delay",
        "tr": ("Menü açılma gecikmesini azalt", "Alt menülerin açılma beklemesini 400 ms'den 20 ms'ye düşürür."),
        "en": ("Reduce menu show delay", "Lowers submenu open delay from 400 ms to 20 ms."),
    },
    "MergenFastHover": {
        "group": "anim", "visual": "hover_delay",
        "tr": ("Görev çubuğu önizleme gecikmesini azalt", "Görev çubuğu simgesinin üstüne gelince küçük önizlemenin 50 ms içinde açılmasını sağlar."),
        "en": ("Faster taskbar thumbnails", "Reduces taskbar thumbnail hover delay to 50 ms."),
    },
    "MergenNoTransparency": {
        "group": "anim", "visual": "transparency",
        "tr": ("Saydamlık (Mica / Acrylic) efektlerini kapat", "Pencere ve görev çubuğundaki saydam bulanıklık efektlerini kapatır; daha keskin görünüm ve daha az GPU yükü."),
        "en": ("Disable transparency effects", "Turns off Mica/Acrylic blur for crisper contrast and lower GPU overhead."),
    },
    "MergenFastShutdown": {
        "group": "anim", "visual": "fast_shutdown",
        "tr": ("Kapanmayan uygulama bekleme süresini kısalt", "Kapanışta yanıt vermeyen uygulamalar için bekleme süresini 5 sn'den 2 sn'ye düşürür."),
        "en": ("Faster app shutdown wait", "Shortens wait timeout for unresponsive apps at shutdown from 5 s to 2 s."),
    },
    # --- Dosya Gezgini ---
    "MergenExplorerThisPC": {
        "group": "explorer", "visual": "explorer_thispc",
        "tr": ("Dosya Gezgini'ni \"Bu Bilgisayar\" ile aç", "Dosya Gezgini açılışta Giriş yerine doğrudan disklerin olduğu Bu Bilgisayar ekranıyla açılır."),
        "en": ("Open Explorer to This PC", "Opens File Explorer directly to This PC instead of Home."),
    },
    "MergenExplorerFullPath": {
        "group": "explorer", "visual": "explorer_path",
        "tr": ("Başlık çubuğunda tam yolu göster", "Dosya Gezgini pencere başlığında yalnızca klasör adı yerine tam klasör yolunu gösterir."),
        "en": ("Show full path in title bar", "Displays the full folder path in File Explorer's title bar."),
    },
    "MergenHideGallery": {
        "group": "explorer", "visual": "hide_gallery",
        "tr": ("Gezgin sol menüsünden \"Galeri\"yi gizle", "Windows 11 Dosya Gezgini sol menüsündeki Galeri girdisini kaldırır; fotoğrafların silinmez."),
        "en": ("Hide Gallery from navigation pane", "Hides the Gallery node from File Explorer's sidebar without touching your files."),
    },
    "WPFToggleLongPaths": {
        "group": "explorer", "visual": "explorer_path",
        "tr": ("Uzun dosya yollarını etkinleştir (>260 karakter)", "Windows'un 260 karakterlik eski dosya yolu sınırını kaldırır."),
        "en": ("Enable long paths (>260 chars)", "Removes the legacy 260-character MAX_PATH limit."),
    },
    # --- Görev çubuğu ---
    "MergenTaskbarSeconds": {
        "group": "taskbar", "visual": "taskbar_seconds",
        "tr": ("Görev çubuğu saatinde saniyeyi göster", "Sağ alttaki sistem saatine saniye hanesini (21:09:42) ekler."),
        "en": ("Show seconds in taskbar clock", "Adds seconds to the system tray clock."),
    },
    "MergenTaskbarLastClick": {
        "group": "taskbar", "visual": "taskbar_lastclick",
        "tr": ("Tek tıkla son pencereye geç", "Aynı uygulamanın çoklu pencerelerinde görev çubuğuna tıklayınca önizleme yerine son aktif pencereye geçer."),
        "en": ("Switch to last active window on click", "Clicking a grouped taskbar icon jumps straight to the last active window."),
    },
    "WPFToggleTaskbarAlignment": {
        "group": "taskbar", "visual": "taskbar_align",
        "tr": ("Görev çubuğu simgelerini ortala", "Görev çubuğundaki uygulama simgelerini ortada veya sola yaslı gösterir."),
        "en": ("Center taskbar icons", "Aligns taskbar icons to the center (or left when off)."),
    },
    "WPFToggleTaskbarSearch": {
        "group": "taskbar", "visual": "taskbar_search",
        "tr": ("Görev çubuğunda Arama simgesi", "Görev çubuğundaki arama kutusunu / simgesini açar veya gizler."),
        "en": ("Taskbar search icon", "Shows or hides the search icon on the taskbar."),
    },
    "WPFToggleTaskView": {
        "group": "taskbar", "visual": "taskbar_view",
        "tr": ("Görev çubuğunda Görev Görünümü", "Sanal masaüstü / Görev Görünümü düğmesini görev çubuğunda gösterir veya gizler."),
        "en": ("Taskbar Task View icon", "Shows or hides the Task View button on the taskbar."),
    },
    "WPFToggleBatteryPercentage": {
        "group": "taskbar", "visual": "battery_pct",
        "tr": ("Sistem tepsisinde pil yüzdesi", "Görev çubuğu pil simgesinin yanında yüzde değerini gösterir (destekleyen Windows 11 derlemelerinde)."),
        "en": ("System tray battery percentage", "Shows battery percentage next to the tray icon."),
    },
    # --- Görünüm ve ekran ---
    "WPFToggleDarkMode": {
        "group": "appearance", "visual": "dark_mode",
        "tr": ("Windows koyu tema", "Windows arayüzü ve destekleyen uygulamalar için koyu temayı açar."),
        "en": ("Dark theme for Windows", "Enables dark mode for Windows and apps."),
    },
    "MergenClassicAltTab": {
        "group": "appearance", "visual": "classic_alttab",
        "tr": ("Klasik Alt+Tab görünümü", "Büyük önizleme kartları yerine hafif klasik simge şeridiyle Alt+Tab geçişi kullanır."),
        "en": ("Classic Alt+Tab switcher", "Uses the lightweight classic icon strip for Alt+Tab."),
    },
    "WPFToggleScrollbars": {
        "group": "appearance", "visual": "scrollbars",
        "tr": ("Kaydırma çubuklarını her zaman göster", "Modern uygulamalarda kaydırma çubuklarının kendiliğinden incelip gizlenmesini kapatır."),
        "en": ("Always show scrollbars", "Prevents scrollbars from auto-hiding in Windows apps."),
    },
    "WPFToggleWindowSnapping": {
        "group": "appearance", "visual": "window_snap",
        "tr": ("Pencere tutturma (Snap)", "Pencereleri ekran kenarına sürükleyince otomatik yarı/çeyrek ekrana yerleştirir."),
        "en": ("Window snapping", "Automatically snaps windows when dragged to screen edges."),
    },
    "WPFToggleLoginBlur": {
        "group": "appearance", "visual": "login_blur",
        "tr": ("Oturum açma ekranı bulanıklığı", "Parola girme ekranındaki arka plan bulanıklığını açar veya kapatır."),
        "en": ("Logon screen acrylic blur", "Enables or disables background blur on the sign-in screen."),
    },
    "WPFToggleDisableLockscreen": {
        "group": "appearance", "visual": "lockscreen",
        "tr": ("Kilit ekranını devre dışı bırak", "Uyanınca kilit ekranı perdesini atlayıp doğrudan oturum açma ekranına geçer."),
        "en": ("Disable lock screen", "Skips the lock screen curtain and goes straight to sign-in."),
    },
    "WPFToggleBingSearch": {
        "group": "appearance", "visual": "bing_search",
        "tr": ("Başlat menüsünde Bing web araması", "Başlat menüsüne yazınca web sonuçlarının gelmesini açar veya kapatır."),
        "en": ("Start Menu Bing search", "Toggles web search results inside the Start Menu."),
    },
    "WPFToggleStartMenuRecommendations": {
        "group": "appearance", "visual": "start_rec",
        "tr": ("Başlat menüsü önerileri", "Başlat menüsündeki önerilen dosya ve uygulama bölümünü açar veya kapatır."),
        "en": ("Start Menu recommendations", "Shows or hides recommended items in the Start Menu."),
    },
    "WPFToggleHideSettingsHome": {
        "group": "appearance", "visual": "generic",
        "tr": ("Ayarlar \"Giriş\" sayfasını gizle", "Windows Ayarlar uygulamasındaki Giriş özet sayfasını gizler."),
        "en": ("Hide Settings Home page", "Hides the Home page in Windows Settings."),
    },
    # --- Giriş ve donanım ---
    "WPFToggleMouseAcceleration": {
        "group": "input", "visual": "mouse_accel",
        "tr": ("Fare ivmesi (İşaretçi hassasiyetini artır)", "Fare hızına göre imleç ivmelenmesini açar veya kapatır (oyun ve hassas çizim için kapalı önerilir)."),
        "en": ("Mouse acceleration", "Toggles Enhance Pointer Precision (off gives 1:1 linear movement)."),
    },
    "WPFToggleNumLock": {
        "group": "input", "visual": "numlock",
        "tr": ("Açılışta Num Lock açık", "Windows açıldığında sayısal tuş takımını otomatik etkinleştirir."),
        "en": ("Num Lock on startup", "Turns Num Lock on automatically when Windows starts."),
    },
    "WPFToggleStickyKeys": {
        "group": "input", "visual": "generic",
        "tr": ("Yapışkan tuşlar uyarısı", "Shift tuşuna 5 kez basınca çıkan Yapışkan Tuşlar penceresini açar veya kapatır."),
        "en": ("Sticky Keys prompt", "Toggles the Sticky Keys popup when pressing Shift 5 times."),
    },
    "WPFToggleGameMode": {
        "group": "input", "visual": "generic",
        "tr": ("Windows Oyun Modu", "Oyun sırasında arka plan güncellemelerini ve bildirimleri sınırlar."),
        "en": ("Windows Game Mode", "Optimizes background activity while playing games."),
    },
    "WPFMultiplaneOverlay": {
        "group": "input", "visual": "generic",
        "tr": ("Multiplane Overlay (MPO)", "Bazı ekran kartlarında titreme/takılma sorunları için donanım katman bindirmesini ayarlar."),
        "en": ("Multiplane Overlay (MPO)", "Controls hardware Multiplane Overlay to troubleshoot display flicker."),
    },
    # --- Sistem ve güç ---
    "WPFToggleDetailedBSoD": {
        "group": "system", "visual": "bsod",
        "tr": ("Ayrıntılı mavi ekran (BSoD)", "Mavi ekran çökmelerinde ek teknik parametreleri gösterir."),
        "en": ("Detailed BSoD info", "Displays extra technical parameters on Blue Screen errors."),
    },
    "WPFToggleVerboseLogon": {
        "group": "system", "visual": "verbose_logon",
        "tr": ("Ayrıntılı açılış / kapanış mesajları", "\"Hoş geldiniz\" yerine hangi servisin başlatıldığı veya kapatıldığı ayrıntılı yazılır."),
        "en": ("Verbose logon status messages", "Shows detailed startup and shutdown service status messages."),
    },
    "WPFToggleStandbyFix": {
        "group": "system", "visual": "generic",
        "tr": ("S0 uykuda ağ bağlantısı", "Modern bekleme (S0) sırasında ağ bağlantısını keserek pil tüketimini azaltır."),
        "en": ("S0 sleep network connectivity", "Controls network activity during Modern Standby (S0)."),
    },
    "WPFToggleS3Sleep": {
        "group": "system", "visual": "generic",
        "tr": ("Klasik S3 uyku kipi", "Modern bekleme yerine klasik S3 uyku kipini tercih eder (donanım desteği gerekir)."),
        "en": ("Classic S3 sleep", "Switches from Modern Standby to classic S3 sleep if supported."),
    },
    "WPFToggleNewOutlook": {
        "group": "system", "visual": "generic",
        "tr": ("Yeni Microsoft Outlook", "Klasik Posta yerine yeni Outlook uygulamasını etkinleştirir veya kapatır."),
        "en": ("New Microsoft Outlook", "Toggles the new Microsoft Outlook client."),
    },
}


def pref_meta(tw, lang="tr"):
    """Bir Tweak için (grup, görsel_anahtar, ad, açıklama) döndürür."""
    m = PREF_META.get(tw.id)
    if not m:
        return "system", "generic", tw.name, tw.desc.replace("\n", " ")
    loc = m.get(lang) or m.get("tr") or (tw.name, tw.desc)
    return m["group"], m["visual"], loc[0], loc[1]


# Tercihler öğeleri için marka / özellik logosu
PREF_BRAND = {
    "MergenNoShortcutArrow": "shortcut",
    "MergenNoShortcutSuffix": "shortcut",
    "WPFToggleShowExt": "explorer",
    "WPFToggleHiddenFiles": "explorer",
    "MergenShowSuperHidden": "shield",
    "MergenCompactDesktopIcons": "windows",
    "MergenNoWindowAnim": "perf",
    "MergenNoTaskbarAnim": "taskbar",
    "MergenFastMenus": "perf",
    "MergenFastHover": "taskbar",
    "MergenNoTransparency": "perf",
    "MergenFastShutdown": "power",
    "MergenExplorerThisPC": "explorer",
    "MergenExplorerFullPath": "explorer",
    "MergenHideGallery": "explorer",
    "WPFToggleLongPaths": "explorer",
    "MergenTaskbarSeconds": "clock",
    "MergenTaskbarLastClick": "taskbar",
    "WPFToggleTaskbarAlignment": "taskbar",
    "WPFToggleTaskbarSearch": "bing",
    "WPFToggleTaskView": "taskbar",
    "WPFToggleBatteryPercentage": "battery",
    "WPFToggleDarkMode": "windows",
    "MergenClassicAltTab": "windows",
    "WPFToggleScrollbars": "windows",
    "WPFToggleWindowSnapping": "windows",
    "WPFToggleLoginBlur": "shield",
    "WPFToggleDisableLockscreen": "shield",
    "WPFToggleBingSearch": "bing",
    "WPFToggleStartMenuRecommendations": "windows",
    "WPFToggleHideSettingsHome": "windows",
    "WPFToggleMouseAcceleration": "mouse",
    "WPFToggleNumLock": "keyboard",
    "WPFToggleStickyKeys": "keyboard",
    "WPFToggleGameMode": "xbox",
    "WPFMultiplaneOverlay": "perf",
    "WPFToggleDetailedBSoD": "shield",
    "WPFToggleVerboseLogon": "windows",
    "WPFToggleStandbyFix": "power",
    "WPFToggleS3Sleep": "power",
    "WPFToggleNewOutlook": "outlook",
}


def pref_brand(tid):
    return PREF_BRAND.get(tid, "windows")


# 40 WinUtil ayarının tamamı için Türkçe başlık, sade açıklama, risk düzeyi ve marka/özellik logosu
# risk: "safe" (Güvenli) | "caution" (Dikkat) | "advanced" (İleri düzey)
TWEAK_META = {
    "WPFTweaksTelemetry": {
        "brand": "telemetry", "risk": "safe",
        "tr": ("Telemetri ve veri toplamayı kapat", "Windows'un kullanım istatistikleri, tanılama ve reklam kimliği gönderimini kapatır."),
    },
    "WPFTweaksActivity": {
        "brand": "telemetry", "risk": "safe",
        "tr": ("Etkinlik geçmişini kapat", "Açtığın uygulama ve dosyaların Microsoft hesabına etkinlik geçmişi olarak gönderilmesini durdurur."),
    },
    "WPFTweaksLocation": {
        "brand": "telemetry", "risk": "safe",
        "tr": ("Konum izlemeyi kapat", "Windows ve uygulamaların cihaz konumunu izlemesini kapatır."),
    },
    "WPFTweaksConsumerFeatures": {
        "brand": "store", "risk": "safe",
        "tr": ("Önerilen reklam uygulamalarını kapat", "Windows'un kendiliğinden sponsorlu Store uygulamaları (Candy Crush vb.) kurmasını engeller."),
    },
    "WPFTweaksWidget": {
        "brand": "taskbar", "risk": "safe",
        "tr": ("Görev çubuğu Widget'larını kaldır", "Sol alttaki haber / hava durumu Widget panelini ve arka plan WebView yükünü kapatır."),
    },
    "WPFTweaksDisableStoreSearch": {
        "brand": "store", "risk": "safe",
        "tr": ("Microsoft Store arama önerilerini kapat", "Arama kutusunda Microsoft Store'dan önerilen uygulama sonuçlarını kapatır."),
    },
    "WPFTweaksDeliveryOptimization": {
        "brand": "network", "risk": "safe",
        "tr": ("Güncelleme P2P paylaşımını kapat", "Windows güncellemelerinin internetten başka bilgisayarlara yüklenmesini (bant genişliği tüketimini) kapatır."),
    },
    "WPFTweaksServices": {
        "brand": "perf", "risk": "safe",
        "tr": ("Gereksiz servisleri 'Elle' başlata al", "Her açılışta boşuna çalışan ikincil Windows servislerini yalnızca gerektiğinde başlayacak şekilde ayarlar."),
    },
    "WPFTweaksHiber": {
        "brand": "power", "risk": "caution",
        "tr": ("Hazırda bekletmeyi (Hibernation) kapat", "hiberfil.sys dosyasını silip diskte GB'larca yer açar. Dizüstünde kapağı kapatınca hazırda bekletme kullanıyorsan kapatma."),
    },
    "WPFTweaksRestorePoint": {
        "brand": "shield", "risk": "safe",
        "tr": ("Sistem geri yükleme noktası oluştur", "Değişiklik yapmadan önce Windows'a anlık bir geri yükleme noktası kaydeder."),
    },
    "WPFTweaksEndTaskOnTaskbar": {
        "brand": "taskbar", "risk": "safe",
        "tr": ("Görev çubuğunda sağ tıkla 'Görevi sonlandır'", "Donan bir uygulamanın görev çubuğu simgesine sağ tıklayıp doğrudan sonlandırma seçeneğini ekler."),
    },
    "WPFTweaksRevertStartMenu": {
        "brand": "windows", "risk": "safe",
        "tr": ("Klasik Başlat menüsü düzeni", "Windows 11 Başlat menüsünü daha sade önceki düzene döndürür."),
    },
    "WPFTweaksDisableBitLocker": {
        "brand": "shield", "risk": "caution",
        "tr": ("Otomatik BitLocker şifrelemeyi kapat", "Yeni kurulum/sürücülerde kendiliğinden başlayan BitLocker şifrelemesini kapatır."),
    },
    "WPFTweaksWPBT": {
        "brand": "shield", "risk": "safe",
        "tr": ("BIOS yazılım enjeksiyonunu (WPBT) engelle", "Anakart BIOS'unun Windows açılışında habersiz üretici yazılımı çalıştırmasını engeller."),
    },
    "WPFTweaksPreventDeviceMetadataFromNetwork": {
        "brand": "network", "risk": "safe",
        "tr": ("Aygıt üretici yazılımlarını otomatik indirme", "Yeni bir donanım takınca Windows'un arka planda üretici yardımcı uygulamalarını indirmesini kapatır."),
    },
    "WPFTweaksDiskCleanup": {
        "brand": "disk", "risk": "safe",
        "tr": ("Disk Temizleme çalıştır", "Windows'un yerleşik Disk Temizleme aracını çalıştırıp eski sistem artıklarını temizler."),
    },
    "WPFTweaksDeleteTempFiles": {
        "brand": "disk", "risk": "safe",
        "tr": ("Geçici dosyaları (Temp) temizle", "Windows ve kullanıcı Temp klasörlerindeki kullanılmayan geçici dosyaları siler."),
    },
    "WPFTweaksDisableExplorerAutoDiscovery": {
        "brand": "explorer", "risk": "safe",
        "tr": ("Gezgin otomatik klasör türünü kapat", "İçinde resim/müzik olan klasörlerin yavaş açılmasına yol açan otomatik görünüm algılamasını kapatır."),
    },
    # --- Gelişmiş — dikkat ---
    "WPFTweaksWindowsAI": {
        "brand": "copilot", "risk": "caution",
        "tr": ("Windows AI ve Copilot'u kapat / kaldır", "Windows Copilot, Recall ve yerleşik yapay zeka bileşenlerini devre dışı bırakır."),
    },
    "WPFTweaksEdgeDebloat": {
        "brand": "edge", "risk": "safe",
        "tr": ("Microsoft Edge sadeleştir (Debloat)", "Edge'deki alışveriş, kenar çubuğu, arka plan çalışması ve telemetri özelliklerini kapatır; tarayıcı kalır."),
    },
    "WPFTweaksRemoveEdge": {
        "brand": "edge", "risk": "advanced",
        "tr": ("Microsoft Edge'i kaldır", "Microsoft Edge tarayıcısını sistemden kaldırmaya çalışır. Bazı Windows bileşenleri WebView2'ye ihtiyaç duyabilir."),
    },
    "WPFTweaksBraveDebloat": {
        "brand": "brave", "risk": "safe",
        "tr": ("Brave tarayıcıyı sadeleştir (Debloat)", "Brave Rewards, kripto cüzdanı, Brave News ve AI (Leo) bileşenlerini kapatır."),
    },
    "WPFTweaksRemoveOneDrive": {
        "brand": "onedrive", "risk": "advanced",
        "tr": ("Microsoft OneDrive'ı kaldır", "OneDrive'ı sistemden kaldırır. mergen'de veri kaybını önlemek için yalnızca OneDrive alt sekmesinden güvenli akışla yapılır."),
    },
    "WPFTweaksBlockAdobeNet": {
        "brand": "adobe", "risk": "caution",
        "tr": ("Adobe arka plan bağlantılarını engelle", "Adobe'nin telemetri ve lisans kontrol alan adlarını hosts dosyasıyla engeller."),
    },
    "WPFTweaksRazerBlock": {
        "brand": "razer", "risk": "safe",
        "tr": ("Razer otomatik kurulumunu engelle", "Razer fare/klavye takınca otomatik açılan Razer Synapse kurulum penceresini engeller."),
    },
    "WPFTweaksLogiBlock": {
        "brand": "logitech", "risk": "safe",
        "tr": ("Logitech otomatik kurulumunu engelle", "Logitech aygıt takınca kendiliğinden inen Logitech Download Assistant'ı engeller."),
    },
    "WPFTweaksRemoveHomeAndGallery": {
        "brand": "explorer", "risk": "safe",
        "tr": ("Dosya Gezgini 'Giriş' ve 'Galeri'yi kaldır", "Dosya Gezgini sol menüsünden Giriş ve Galeri düğümlerini gizler."),
    },
    "WPFTweaksRightClickMenu": {
        "brand": "windows", "risk": "safe",
        "tr": ("Klasik sağ tık menüsü (Windows 11)", "Windows 11'de 'Daha fazla seçenek göster' adımını atlayıp doğrudan tam sağ tık menüsünü açar."),
    },
    "WPFTweaksDisplay": {
        "brand": "perf", "risk": "caution",
        "tr": ("Görsel efektler: En iyi performans", "Tüm Windows görsel efektlerini kapatır (yazı tipi yumuşatma dahil). Daha dengeli ayar için Tercihler'deki 'Hızlı ve net profili' önerilir."),
    },
    "WPFTweaksDisableBGapps": {
        "brand": "perf", "risk": "caution",
        "tr": ("Arka plan Store uygulamalarını kapat", "Microsoft Store uygulamalarının kapalıyken arka planda çalışmasını engeller."),
    },
    "WPFTweaksDisableNotifications": {
        "brand": "bell", "risk": "caution",
        "tr": ("Sistem bildirimlerini ve takvimi kapat", "Sağ alttaki Windows bildirim merkezini ve açılır bildirimleri kapatır."),
    },
    "WPFTweaksDisableSearchIndexing": {
        "brand": "disk", "risk": "caution",
        "tr": ("Windows Arama dizinlemeyi kapat", "Arka plandaki dosya dizinleme servisini durdurur (disk yükü azalır ama Windows araması yavaşlar)."),
    },
    "WPFTweaksStorage": {
        "brand": "disk", "risk": "caution",
        "tr": ("Akıllı Depolama (Storage Sense) kapat", "Windows'un geçici dosyaları ve geri dönüşüm kutusunu otomatik temizlemesini kapatır."),
    },
    "WPFTweaksReservedStorage": {
        "brand": "disk", "risk": "caution",
        "tr": ("Ayrılmış depolama alanını kapat", "Windows güncellemeleri için diskte ayrılan ~7 GB alanı geri kazanır."),
    },
    "WPFTweaksUTC": {
        "brand": "clock", "risk": "advanced",
        "tr": ("Sistem saatini UTC yap (Linux çift önyükleme)", "Windows'un BIOS saatini yerel yerine UTC okumasını sağlar; Linux ile dual-boot saat kaymasını çözer."),
    },
    "WPFTweaksSvcHostSplitting": {
        "brand": "perf", "risk": "advanced",
        "tr": ("svchost.exe bölünmesini kapat", "4 GB+ RAM'li sistemlerde servislerin ayrı svchost süreçlerine bölünmesini kapatıp tek grupta toplar."),
    },
    "WPFTweaksDisableWarningForUnsignedRdp": {
        "brand": "network", "risk": "advanced",
        "tr": ("İmzasız RDP dosya uyarısını kapat", "Uzak Masaüstü (.rdp) dosyalarını açarken çıkan imzasız yayıncı uyarısını kapatır."),
    },
    "WPFTweaksIPv46": {
        "brand": "network", "risk": "caution",
        "tr": ("IPv6 yerine IPv4'ü önceliklendir", "IPv6 bağlantısı sorunlu ağlarda IPv4'ü varsayılan tercih yapar."),
    },
    "WPFTweaksDisableIPv6": {
        "brand": "network", "risk": "advanced",
        "tr": ("IPv6'yı tamamen kapat", "Ağ bağdaştırıcılarında IPv6 protokolünü devre dışı bırakır."),
    },
    "WPFTweaksTeredo": {
        "brand": "xbox", "risk": "caution",
        "tr": ("Teredo tünellemesini kapat", "Eski IPv6 tünelleme protokolünü kapatır. Xbox parti sohbeti / bazı Microsoft oyunları Teredo kullanabilir."),
    },
}


def tweak_meta(tw, lang="tr"):
    """WinUtil Ayarlar sekmesi için (brand, risk, ad, açıklama) döndürür."""
    m = TWEAK_META.get(tw.id)
    if not m:
        return "windows", ("caution" if tw.group == "advanced" else "safe"), tw.name, tw.desc.replace("\n", " ")
    if lang == "tr" and "tr" in m:
        return m["brand"], m["risk"], m["tr"][0], m["tr"][1]
    return m["brand"], m["risk"], tw.name, tw.desc.replace("\n", " ")

