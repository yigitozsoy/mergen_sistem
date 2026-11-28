"""Donanım markaları: USB / PCI üretici kimliği ya da ad → marka; sürücü / destek sayfası ve üreticinin kontrol
yazılımı (kurulu mu diye programlar listesinde aranır). Bağlantılar yalnızca tıklanınca açılır, hiçbir şey indirilmez.

Logolar: markaların gerçek logoları tescilli olduğu için gömülü değil; arayüz marka adını yazı rozeti olarak çizer.
İstenirse `assets/brands/<anahtar>.png` (ya da .svg) konunca rozet yerine o resim kullanılır."""
import re
from urllib.parse import quote

# anahtar: (görünen ad, rozet rengi, sürücü/destek sayfası, (yazılım adı, indirme sayfası, programlar listesinde arama))
BRANDS = {
    "nvidia": ("NVIDIA", "#76b900", "https://www.nvidia.com/en-us/drivers/",
               ("NVIDIA App", "https://www.nvidia.com/en-us/software/nvidia-app/", r"NVIDIA App|GeForce Experience")),
    "amd": ("AMD", "#ed1c24", "https://www.amd.com/en/support/download/drivers.html",
            ("AMD Software: Adrenalin", "https://www.amd.com/en/products/software/adrenalin.html", r"AMD Software")),
    "intel": ("intel", "#0071c5", "https://www.intel.com/content/www/us/en/support/detect.html",
              ("Intel Driver & Support Assistant", "https://www.intel.com/content/www/us/en/support/detect.html",
               r"Driver & Support Assistant|Driver and Support Assistant")),
    "realtek": ("Realtek", "#1d3f8f", "https://www.realtek.com/Download/Overview", None),
    "logitech": ("logitech", "#00b8fc", "https://support.logi.com/hc/en-us",
                 ("Logitech G HUB", "https://www.logitechg.com/innovation/g-hub.html", r"G HUB|Logi Options")),
    "razer": ("RAZER", "#44d62c", "https://mysupport.razer.com/app/products",
              ("Razer Synapse", "https://www.razer.com/synapse-4", r"Razer Synapse")),
    "corsair": ("CORSAIR", "#ffcc00", "https://www.corsair.com/us/en/s/downloads",
                ("CORSAIR iCUE", "https://www.corsair.com/us/en/s/icue", r"iCUE")),
    "steelseries": ("SteelSeries", "#ff5200", "https://steelseries.com/gg/downloads",
                    ("SteelSeries GG", "https://steelseries.com/gg", r"SteelSeries GG")),
    "hyperx": ("HyperX", "#e31837", "https://hyperx.com/pages/support",
               ("HyperX NGENUITY", "https://hyperx.com/pages/ngenuity", r"NGENUITY")),
    "jbl": ("JBL", "#ff3300", "https://www.jbl.com/support", None),
    "sony": ("SONY", "#3c3c3c", "https://www.sony.com/electronics/support/downloads", None),
    "bose": ("BOSE", "#4a4a4a", "https://support.bose.com/", None),
    "apple": ("Apple", "#a2aaad", "https://support.apple.com/downloads", None),
    "samsung": ("SAMSUNG", "#1428a0", "https://www.samsung.com/us/support/downloads/", None),
    "microsoft": ("Microsoft", "#737373", "https://support.microsoft.com/",
                  ("Mouse and Keyboard Center", None,
                   r"Mouse and Keyboard Center")),
    "asus": ("ASUS", "#00539b", "https://www.asus.com/support/download-center/",
             ("Armoury Crate", "https://www.asus.com/supportonly/armoury%20crate/helpdesk_download/",
              r"Armoury Crate")),
    "msi": ("msi", "#ff0000", "https://www.msi.com/support/download", ("MSI Center", "https://www.msi.com/Landing/MSI-Center",
                                                              r"MSI Center")),
    "lenovo": ("Lenovo", "#e2231a", "https://pcsupport.lenovo.com/", ("Lenovo Vantage", None, r"Lenovo Vantage")),
    "dell": ("DELL", "#007db8", "https://www.dell.com/support/home/?app=drivers", None),
    "hp": ("HP", "#0096d6", "https://support.hp.com/drivers", ("HP Smart", "ms-windows-store://pdp/?ProductId=9WZDNCRFHWLH",
                                                               r"HP Smart")),
    "lg": ("LG", "#a50034", "https://www.lg.com/us/support/software-firmware-drivers", None),
    "acer": ("acer", "#83b81a", "https://www.acer.com/us-en/support/drivers-and-manuals", None),
    "gigabyte": ("GIGABYTE", "#f37021", "https://www.gigabyte.com/Support", None),
    "kingston": ("Kingston", "#c8102e", "https://www.kingston.com/en/support/technical/downloads", None),
    "wd": ("WD / SanDisk", "#0067b1", "https://www.westerndigital.com/support", None),
    "seagate": ("SEAGATE", "#6ebe49", "https://www.seagate.com/support/downloads/", None),
    "elgato": ("elgato", "#1e1e1e", "https://www.elgato.com/us/en/s/downloads", None),
    "creative": ("CREATIVE", "#e4002b", "https://support.creative.com/Downloads/", None),
    "sennheiser": ("Sennheiser", "#0096d6", "https://www.sennheiser.com/en-us/support/downloads-and-instructions", None),
    "jabra": ("Jabra", "#f4c300", "https://www.jabra.com/supportpages",
              ("Jabra Direct", "https://www.jabra.com/software-and-services/jabra-direct", r"Jabra Direct")),
    "chicony": ("Chicony", "#6d6d6d", None, None),
    "elan": ("ELAN", "#6d6d6d", None, None),
    "genesys": ("Genesys Logic", "#6d6d6d", None, None),
    "madlions": ("MADLIONS", "#6d6d6d", None, None),
    "clevo": ("CLEVO", "#6d6d6d", None, None),       # ODM: sürücüleri dizüstünün satıcısı dağıtır (Monster, XMG …)
    "monster": ("MONSTER", "#6d6d6d", "https://support.monsternotebook.com/tr/drivers/",
                ("Control Center", None, r"Control Center")),
    "bambu": ("Bambu Lab", "#00ae42", "https://bambulab.com/en/download",
              ("Bambu Studio", "https://bambulab.com/en/download/studio", r"Bambu Studio")),
}

# USB VID / PCI VEN → marka
IDS = {
    "10DE": "nvidia", "1002": "amd", "1022": "amd", "8086": "intel", "8087": "intel", "10EC": "realtek",
    "0BDA": "realtek", "046D": "logitech", "1532": "razer", "1B1C": "corsair", "1038": "steelseries",
    "0951": "hyperx", "03F0": "hp", "0ECB": "jbl", "054C": "sony", "05A7": "bose", "05AC": "apple", "004C": "apple",
    "04E8": "samsung", "144D": "samsung", "045E": "microsoft", "0B05": "asus", "1043": "asus", "1462": "msi",
    "0DB0": "msi", "17EF": "lenovo", "413C": "dell", "1028": "dell", "043E": "lg", "0502": "acer", "1458": "gigabyte",
    "0781": "wd", "1058": "wd", "0BC2": "seagate", "0FD9": "elgato", "041E": "creative", "1395": "sennheiser",
    "0B0E": "jabra", "04F2": "chicony", "04F3": "elan", "05E3": "genesys", "373B": "madlions", "1558": "clevo",
}
# Ada göre (Bluetooth aygıtları üretici kimliği taşımayabilir; HP HyperX'i satın aldığı için 03F0 HyperX de olabilir)
NAMES = [
    (r"hyper ?x", "hyperx"), (r"\bjbl\b", "jbl"), (r"airpods|iphone|ipad|macbook|apple", "apple"),
    (r"logi|logitech", "logitech"), (r"razer", "razer"), (r"corsair", "corsair"), (r"steelseries|arctis", "steelseries"),
    (r"galaxy|samsung|^SEC[0-9A-F]{12}$", "samsung"), (r"\bsony\b|wh-1000|wf-1000", "sony"), (r"\bbose\b", "bose"),
    (r"xbox|surface|microsoft", "microsoft"), (r"\basus\b|\brog\b", "asus"), (r"\bmsi\b", "msi"),
    (r"lenovo|thinkpad|legion", "lenovo"), (r"\bdell\b|alienware", "dell"), (r"\bhp\b|hewlett", "hp"),
    (r"\blg\b|ultragear", "lg"), (r"\bacer\b|predator", "acer"), (r"gigabyte|aorus", "gigabyte"),
    (r"kingston", "kingston"), (r"sandisk|\bwd\b|western digital", "wd"), (r"seagate", "seagate"),
    (r"elgato", "elgato"), (r"creative|sound blaster", "creative"), (r"sennheiser|epos", "sennheiser"),
    (r"jabra", "jabra"), (r"madlions", "madlions"), (r"monster|\babra\b|tulpar|semruk|\bhuma\b|pusat", "monster"), (r"bambu", "bambu"), (r"nvidia|geforce|rtx", "nvidia"),
    (r"radeon|\bamd\b", "amd"), (r"intel", "intel"), (r"realtek", "realtek"),
]


def vid_of(inst):
    """USB\\VID_xxxx, PCI\\VEN_xxxx, BTHENUM …_VID&0002xxxx / VID&0001xxxx → 4 haneli onaltılık kimlik."""
    s = str(inst or "")
    m = re.search(r"(?:VID|VEN)_([0-9A-F]{4})", s, re.I)
    if m:
        return m.group(1).upper()
    m = re.search(r"VID&000[12]([0-9A-F]{4})", s, re.I)
    return m.group(1).upper() if m else None


def detect(name=None, insts=(), manufacturer=None):
    """Önce ad (HyperX gibi alt markalar), sonra üretici kimliği."""
    text = " ".join(x for x in (name, manufacturer) if x)
    for rx, key in NAMES:
        if re.search(rx, text, re.I):
            return key
    for inst in insts:
        v = vid_of(inst)
        if v in IDS:
            return IDS[v]
    return None


def info(key):
    b = BRANDS.get(key)
    if not b:
        return None
    name, color, url, sw = b
    return {"key": key, "name": name, "color": color, "url": url,
            "software": {"name": sw[0], "url": sw[1], "match": sw[2]} if sw else None}


# Ürün / aygıt adıyla üreticinin kendi sitesinde arama (yalnızca adresi doğrulananlar; {q} = URL kodlu ad)
SEARCH = {
    "logitech": "https://support.logi.com/hc/en-us/search?query={q}",
}
# Windows'un genel aygıt adları: ürün araması için anlamsız
GENERIC_NAME = re.compile(r"^(usb input device|usb composite device|usb receiver|hid[- ]|generic |standard |"
                          r"microsoft |bluetooth |ps/2 )", re.I)
# Aygıt sınıfına göre daha doğru sayfa: (marka, sınıf) → adres. Sınıf: Win32_PnPEntity PNPClass (DiskDrive, Display …)
BY_CLASS = {
    ("samsung", "DiskDrive"): "https://semiconductor.samsung.com/consumer-storage/support/tools/",
    ("samsung", "SCSIAdapter"): "https://semiconductor.samsung.com/consumer-storage/support/tools/",
    ("intel", "Display"): "https://www.intel.com/content/www/us/en/support/detect.html",
    ("intel", "Net"): "https://www.intel.com/content/www/us/en/support/detect.html",
    ("intel", "Bluetooth"): "https://www.intel.com/content/www/us/en/support/detect.html",
    ("realtek", "Net"): "https://www.realtek.com/Download/Overview",
    ("hyperx", "AudioEndpoint"): "https://hyperx.com/pages/support",
}


def search_url(text):
    """Bilinmeyen marka: genel arama (Bing değil — Bing bağlantıları bazı sistemlerde Edge'i öne çıkarır)."""
    return "https://www.google.com/search?q=" + quote(f"{text} driver download".strip())


def driver_url(key, product=None, cls=None):
    """Markanın kendi sürücü / destek sayfası; ürün adı varsa ve marka sitesinde arama varsa ürünle; sınıfa özel sayfa
    öncelikli. Marka yoksa ürün adıyla genel arama."""
    if key and cls and (key, cls) in BY_CLASS:
        return BY_CLASS[(key, cls)]
    prod = re.sub(r"\((?:R|TM|C)\)|®|™", "", str(product or "")).strip()
    if key in SEARCH and prod and not GENERIC_NAME.match(prod):
        return SEARCH[key].format(q=quote(prod))
    b = BRANDS.get(key)
    if b and b[2]:
        return b[2]
    return search_url(product or key or "")


def software_installed(key, programs):
    """programs: programlar listesindeki adlar. → True / False / None (marka yazılımı yok)."""
    i = info(key)
    if not i or not i["software"]:
        return None
    rx = re.compile(i["software"]["match"], re.I)
    return any(rx.search(p or "") for p in programs)
