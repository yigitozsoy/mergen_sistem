"""Hızlı kurulum paketleri: yeni / sıfırlanmış bir bilgisayara tek seferde kurulacak temel programlar (winget).

Kimliklerin hepsi WinUtil'in applications.json listesinde de var (orada doğrulanmış winget kimlikleri). Kurulum
`winget install --id <kimlik> -e` ile, görünür bir konsolda sırayla; hiçbir şey arka planda / sessizce indirilmez.
Kurulu olanlar (winget list) atlanır."""
import re
import subprocess

from ..i18n import is_tr

# (anahtar, tr ad, en ad, [(winget kimliği, görünen ad, tr açıklama, en açıklama)])
BUNDLES = [
    ("basic", "Temel", "Basics", [
        ("Google.Chrome", "Google Chrome", "web tarayıcısı", "web browser"),
        ("Mozilla.Firefox", "Firefox", "web tarayıcısı", "web browser"),
        ("7zip.7zip", "7-Zip", "zip / rar / 7z arşivleri", "zip / rar / 7z archives"),
        ("VideoLAN.VLC", "VLC", "her biçimi oynatan medya oynatıcı", "plays every media format"),
        ("SumatraPDF.SumatraPDF", "SumatraPDF", "hafif PDF okuyucu", "lightweight PDF reader"),
        ("voidtools.Everything", "Everything", "anında dosya araması", "instant file search"),
        ("Notepad++.Notepad++", "Notepad++", "metin düzenleyici", "text editor"),
        ("ShareX.ShareX", "ShareX", "ekran görüntüsü / kayıt", "screenshots / recording"),
    ]),
    ("office", "Ofis", "Office", [
        ("TheDocumentFoundation.LibreOffice", "LibreOffice", "ücretsiz ofis paketi", "free office suite"),
        ("Adobe.Acrobat.Reader.64-bit", "Adobe Acrobat Reader", "PDF okuma / imzalama", "PDF reading / signing"),
        ("Mozilla.Thunderbird", "Thunderbird", "e-posta istemcisi", "e-mail client"),
        ("Bitwarden.Bitwarden", "Bitwarden", "parola yöneticisi", "password manager"),
    ]),
    ("comm", "İletişim", "Communication", [
        ("Discord.Discord", "Discord", "sesli / yazılı sohbet", "voice / text chat"),
        ("Zoom.Zoom", "Zoom", "görüntülü toplantı", "video meetings"),
        ("Microsoft.Teams", "Microsoft Teams", "görüntülü toplantı", "video meetings"),
        ("Telegram.TelegramDesktop", "Telegram", "mesajlaşma", "messaging"),
        ("SlackTechnologies.Slack", "Slack", "ekip sohbeti", "team chat"),
    ]),
    ("dev", "Geliştirici", "Developer", [
        ("Git.Git", "Git", "sürüm denetimi", "version control"),
        ("Microsoft.VisualStudioCode", "Visual Studio Code", "kod düzenleyici", "code editor"),
        ("Python.Python.3.14", "Python 3.14", "Python", "Python"),
        ("OpenJS.NodeJS.LTS", "Node.js LTS", "JavaScript çalışma ortamı", "JavaScript runtime"),
        ("Microsoft.WindowsTerminal", "Windows Terminal", "sekmeli terminal", "tabbed terminal"),
        ("Microsoft.PowerShell", "PowerShell 7", "yeni PowerShell", "modern PowerShell"),
        ("GitHub.GitHubDesktop", "GitHub Desktop", "Git arayüzü", "Git GUI"),
        ("Docker.DockerDesktop", "Docker Desktop", "kapsayıcılar", "containers"),
    ]),
    ("it", "IT araçları", "IT tools", [
        ("CrystalDewWorld.CrystalDiskInfo", "CrystalDiskInfo", "disk sağlığı (SMART)", "disk health (SMART)"),
        ("CrystalDewWorld.CrystalDiskMark", "CrystalDiskMark", "disk hız testi", "disk benchmark"),
        ("REALiX.HWiNFO", "HWiNFO", "ayrıntılı donanım / sensör", "detailed hardware / sensors"),
        ("CPUID.CPU-Z", "CPU-Z", "işlemci / bellek ayrıntıları", "CPU / memory details"),
        ("TechPowerUp.GPU-Z", "GPU-Z", "ekran kartı ayrıntıları", "graphics card details"),
        ("Microsoft.Sysinternals.Autoruns", "Autoruns", "tüm başlangıç noktaları", "every autostart location"),
        ("Microsoft.Sysinternals.ProcessExplorer", "Process Explorer", "ayrıntılı süreç görünümü",
         "detailed process view"),
        ("Microsoft.Sysinternals.TCPView", "TCPView", "ağ bağlantıları", "network connections"),
        ("AntibodySoftware.WizTree", "WizTree", "disk kullanımı haritası", "disk usage map"),
        ("Rufus.Rufus", "Rufus", "önyüklenebilir USB", "bootable USB"),
        ("Ventoy.Ventoy", "Ventoy", "çoklu ISO USB", "multi-ISO USB"),
        ("Microsoft.PowerToys", "PowerToys", "Windows yardımcıları", "Windows utilities"),
    ]),
    ("net", "Ağ / uzak bağlantı", "Network / remote", [
        ("WiresharkFoundation.Wireshark", "Wireshark", "ağ paketi çözümleme", "packet analysis"),
        ("angryziber.AngryIPScanner", "Angry IP Scanner", "ağdaki aygıtları bul", "find devices on the network"),
        ("Insecure.Nmap", "Nmap", "bağlantı noktası taraması", "port scanning"),
        ("PuTTY.PuTTY", "PuTTY", "SSH / seri bağlantı", "SSH / serial"),
        ("WinSCP.WinSCP", "WinSCP", "SFTP / FTP", "SFTP / FTP"),
        ("AnyDesk.AnyDesk", "AnyDesk", "uzak masaüstü", "remote desktop"),
        ("TeamViewer.TeamViewer", "TeamViewer", "uzak masaüstü", "remote desktop"),
    ]),
    ("runtime", "Çalışma ortamları", "Runtimes", [
        ("Microsoft.VCRedist.2015+.x64", "Visual C++ 2015-2022 (x64)", "birçok programın istediği kitaplık",
         "library many programs need"),
        ("Microsoft.DotNet.DesktopRuntime.8", ".NET 8 Desktop Runtime", ".NET masaüstü uygulamaları için",
         "for .NET desktop apps"),
    ]),
    ("media", "Medya / oyun", "Media / games", [
        ("OBSProject.OBSStudio", "OBS Studio", "ekran kaydı / yayın", "recording / streaming"),
        ("IrfanSkiljan.IrfanView", "IrfanView", "resim görüntüleyici", "image viewer"),
        ("Valve.Steam", "Steam", "oyun mağazası", "game store"),
        ("qBittorrent.qBittorrent", "qBittorrent", "torrent istemcisi", "torrent client"),
    ]),
]

ID_RE = re.compile(r"[A-Za-z0-9.\-_+]+")


def bundles():
    """[{key, name, apps: [{id, name, desc}]}] — dil seçili."""
    tr = is_tr()
    return [{"key": k, "name": ntr if tr else nen,
             "apps": [{"id": i, "name": n, "desc": dtr if tr else den} for i, n, dtr, den in apps]}
            for k, ntr, nen, apps in BUNDLES]


def find(name):
    """Paket anahtarı / adı ya da tek uygulama (winget kimliği / görünen ad) → [kimlik]. Bulunamazsa []."""
    q = (name or "").strip().casefold()
    for b in bundles():
        if q in (b["key"], b["name"].casefold()):
            return [a["id"] for a in b["apps"]]
    for b in bundles():
        for a in b["apps"]:
            if q in (a["id"].casefold(), a["name"].casefold()):
                return [a["id"]]
    return []


def all_apps():
    """{kimlik: {name, desc, bundle}}"""
    out = {}
    for b in bundles():
        for a in b["apps"]:
            out.setdefault(a["id"], {"name": a["name"], "desc": a["desc"], "bundle": b["name"]})
    return out


def install_line(ids, winget="winget"):
    """Görünür konsolda sırayla kuran tek cmd satırı. Geçersiz kimlik atılır."""
    agree = "--accept-source-agreements --accept-package-agreements"
    parts = [f'"{winget}" install --id "{i}" --exact --source winget {agree}' for i in ids if ID_RE.fullmatch(i or "")]
    return " & ".join(parts)


def run_install(ids):
    """winget'i yeni bir konsolda çalıştırır (kullanıcı ilerlemeyi görür, yükleyici UAC'ı kendisi sorar). → Popen."""
    from .updates import NEW_CONSOLE, winget_exe
    line = install_line(ids, winget_exe() or "winget")
    if not line:
        return None
    return subprocess.Popen(["cmd.exe", "/c", line + " & echo. & pause"], creationflags=NEW_CONSOLE)


def installed():
    """Kurulu winget kimlikleri (küçük harf kümesi) ya da winget yoksa None."""
    from ..winutil import actions
    return actions.winget_installed()
