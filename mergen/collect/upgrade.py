"""Yükseltme danışmanı: bu bilgisayara hangi disk / bellek alınabilir (salt okunur, ağ yok).

Veri: SMBIOS yuvaları (`system.storage_slots`: M.2 yuvası boş mu, PCIe nesli / hat sayısı), MSFT_PhysicalDisk,
birim doluluğu, Win32_PhysicalMemory / PhysicalMemoryArray (tür, biçim, hız, yuva, BIOS'un bildirdiği en yüksek
kapasite), kasa türü (dizüstü / masaüstü).

    advise() → {"laptop": bool, "sections": [{key, title, current: [metin], recs: [{title, detail, spec}]}]}
Metinler seçili dilde; `spec` satın alırken aranacak kısa özellik satırı (ör. "M.2 2280 NVMe PCIe 3.0 x4, 1 TB")."""
import re

from ..config import log_error
from ..i18n import is_tr

LAPTOP_CHASSIS = {8, 9, 10, 11, 12, 14, 18, 21, 30, 31, 32}
PRACTICAL_GBS = {3: 3.5, 4: 7.0, 5: 12.0}          # x4 NVMe'nin gerçekte gördüğü sıralı okuma (GB/s)
MEM_TYPES = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 27: "LPDDR", 28: "LPDDR2", 29: "LPDDR3", 30: "LPDDR4",
             34: "DDR5", 35: "LPDDR5"}
FORM = {8: "DIMM", 12: "SO-DIMM"}
GB = 1024 ** 3


def _L(tr, en):
    return tr if is_tr() else en


def _gb(n):
    if not n:
        return "—"
    v = n / GB
    if v >= 1000:
        return f"{v / 1024:.1f}".rstrip("0").rstrip(".").replace(".", "," if is_tr() else ".") + " TB"
    return f"{v:.0f} GB"


def _size_name(tb):
    return f"{tb:g} TB".replace(".", "," if is_tr() else ".") if tb >= 1 else f"{int(tb * 1000)} GB"


def suggest_size(used_bytes, current_total=0):
    """Önerilen yeni disk boyutu (TB): kullanılan alanın en az 2 katı, en az 1 TB, 1 / 2 / 4 / 8 TB basamakları."""
    need = max(used_bytes * 2, current_total * 1.5, 1e12) / 1e12
    for s in (1, 2, 4, 8):
        if s >= need * 0.95:
            return s
    return 8


def storage_advice(slots, disks, used_bytes, laptop):
    """Saf işlev. slots: storage_slots() sonucu; disks: [{name, media, bus, size, health}]; → bölüm sözlüğü."""
    cur = []
    for d in disks:
        kind = "NVMe SSD" if d.get("bus") == "NVMe" else (d.get("media") or "?")
        cur.append(f"{d['name']} — {kind}, {_gb(d.get('size'))}" + (f", {d['bus']}" if d.get("bus") not in (None, "NVMe")
                                                                   else ""))
    total = sum(d.get("size") or 0 for d in disks if d.get("bus") != "USB")
    cur.append(_L(f"Kullanılan alan: {_gb(used_bytes)} / {_gb(total)}", f"Used space: {_gb(used_bytes)} / {_gb(total)}"))
    recs = []
    size = _size_name(suggest_size(used_bytes, total))
    free = [s for s in slots.get("slots", []) if not s.get("used_by")]
    used = [s for s in slots.get("slots", []) if s.get("used_by")]
    for s in slots.get("slots", []):
        state = _L("dolu: " + s["used_by"], "used: " + s["used_by"]) if s.get("used_by") else _L("boş", "free")
        link = f"PCIe {s['gen']}.0 x{s['lanes']}" if s.get("gen") and s.get("lanes") else (
            f"PCIe x{s['lanes']}" if s.get("lanes") else "")
        guess = _L(" (tahmin)", " (estimated)") if s.get("guess") else ""
        cur.append(f"{s['name']}: {state}" + (f", {link}{guess}" if link else ""))
    for s in free:
        gen, lanes = s.get("gen"), s.get("lanes") or 4
        if s.get("sata"):
            recs.append({
                "title": _L(f"{s['name']} yuvasına SATA M.2 SSD", f"SATA M.2 SSD in slot {s['name']}"),
                "detail": _L("Bu yuva SATA görünüyor: NVMe disk takılırsa çalışmayabilir. ~550 MB/s.",
                             "This slot looks SATA: an NVMe drive may not work. ~550 MB/s."),
                "spec": f"M.2 2280 SATA SSD, {size}"})
            continue
        fast = PRACTICAL_GBS.get(gen)
        fs = f"{fast:g}".replace(".", ",") if fast and is_tr() else (f"{fast:g}" if fast else "")
        spec = "M.2 2280 NVMe" + (f" PCIe {gen}.0 x{lanes}" if gen else "") + f", {size}"
        detail = _L(
            "Boş yuva: ikinci disk olarak eklenir, mevcut disk yerinde kalır (Windows'u taşımaya gerek yok).",
            "Free slot: added as a second drive, the current one stays (no need to move Windows).")
        if gen:
            detail += _L(
                f" Bu yuva PCIe {gen}.0 x{lanes}: daha yeni nesil (ör. PCIe {gen + 1}.0) bir disk de çalışır ama "
                f"~{fs} GB/s ile sınırlı kalır; fiyatı yakınsa yine de alınabilir." if fast else "",
                f" This slot is PCIe {gen}.0 x{lanes}: a newer (e.g. PCIe {gen + 1}.0) drive also works but is limited "
                f"to ~{fs} GB/s; fine to buy if the price is close." if fast else "")
            if s.get("guess"):
                detail += _L(" (Nesil boş yuvadan okunamadığı için yonga setinden tahmin edildi.)",
                             " (The generation can't be read from an empty slot; estimated from the chipset.)")
            if s.get("via") == "pch":
                detail += _L(" Yuva yonga seti (PCH) üzerinden bağlı: oyun / büyük dosyalar için işlemciye bağlı "
                             "yuvadaki disk biraz daha hızlıdır.",
                             " The slot hangs off the chipset (PCH): the CPU-attached slot is slightly faster for "
                             "games / large files.")
        if laptop:
            detail += _L(" Dizüstünde: soğutucusuz, tek taraflı (single-sided) 2280 model seçin; kalın soğutuculu "
                         "masaüstü sürümleri sığmaz. Uzunluğu (2242 / 2280) kapağı açıp vida yerinden doğrulayın.",
                         " Laptop: pick a single-sided 2280 drive without a heatsink; thick desktop versions won't "
                         "fit. Confirm the length (2242 / 2280) at the screw post.")
        recs.append({"title": _L(f"{s['name']} yuvasına NVMe SSD ekle", f"Add an NVMe SSD in slot {s['name']}"),
                     "detail": detail, "spec": spec})
    if not free:
        fastest = max((s.get("gen") or 0 for s in used), default=0)
        spec = "M.2 2280 NVMe" + (f" PCIe {fastest}.0 x4" if fastest else "") + f", {size}"
        if used or any(d.get("bus") == "NVMe" for d in disks):
            recs.append({
                "title": _L("Mevcut diski daha büyüğüyle değiştir", "Replace the drive with a bigger one"),
                "detail": _L("Boş yuva yok: yeni disk eskisinin yerine takılır. Önce diski klonlayın (ör. Macrium "
                             "Reflect / Clonezilla, USB-NVMe kutusuyla) ya da Windows'u temiz kurun; eski disk harici "
                             "kutuda yedek olarak kullanılabilir.",
                             "No free slot: the new drive replaces the old one. Clone the disk first (e.g. Macrium "
                             "Reflect / Clonezilla with a USB-NVMe enclosure) or reinstall Windows; the old drive can "
                             "live on as a backup in an external enclosure."),
                "spec": spec})
    if any(d.get("media") == "HDD" for d in disks if d.get("bus") != "USB"):
        recs.insert(0, {
            "title": _L("Sabit diskten SSD'ye geçin", "Move from the hard disk to an SSD"),
            "detail": _L("Windows mekanik diskte (HDD) — açılış ve program başlatma için en büyük hız artışı bu olur.",
                         "There's a mechanical hard disk (HDD) — this gives the biggest boost to boot and app start."),
            "spec": "2.5\" SATA SSD" + (" / M.2 NVMe" if slots.get("slots") else "") + f", {size}"})
    ext = slots.get("external") or []
    if slots.get("tb"):
        recs.append({"title": _L("Harici hızlı disk: Thunderbolt NVMe kutusu", "Fast external: Thunderbolt NVMe enclosure"),
                     "detail": _L("Thunderbolt girişi var: Thunderbolt 3/4 / USB4 NVMe kutusu ~2,5–3 GB/s verir "
                                  "(USB 3.2 10 Gbps kutular ~1 GB/s).",
                                  "There's a Thunderbolt port: a Thunderbolt 3/4 / USB4 NVMe enclosure gives ~2.5–3 GB/s "
                                  "(USB 3.2 10 Gbps enclosures ~1 GB/s)."),
                     "spec": _L("Thunderbolt 3/4 / USB4 M.2 NVMe kutusu", "Thunderbolt 3/4 / USB4 M.2 NVMe enclosure")})
    elif any(re.search(r"Type.?C|USB", x or "", re.I) for x in ext):
        recs.append({"title": _L("Harici disk: USB-C NVMe kutusu", "External drive: USB-C NVMe enclosure"),
                     "detail": _L("USB 3.2 Gen 2 (10 Gbps) kutuyla ~1 GB/s; yedek ve taşınabilir arşiv için uygun.",
                                  "~1 GB/s with a USB 3.2 Gen 2 (10 Gbps) enclosure; good for backups and archives."),
                     "spec": "USB 3.2 Gen 2 (10 Gbps) M.2 NVMe"})
    return {"key": "storage", "title": _L("Depolama", "Storage"), "current": cur, "recs": recs}


def memory_advice(mods, slots_total, maxcap, laptop, total_bytes=None, commit_pct=None):
    """Saf işlev. mods: [{size, type, form, speed, part, locator}]; maxcap: bayt (BIOS'un bildirdiği)."""
    cur = []
    installed = sum(m.get("size") or 0 for m in mods) or (total_bytes or 0)
    types = sorted({m.get("type") for m in mods} - {None})
    forms = sorted({m.get("form") for m in mods} - {None})
    speeds = sorted({m.get("speed") for m in mods} - {None, 0})
    kind = " ".join(x for x in (types[0] if types else "", forms[0] if forms else "") if x)
    speed = speeds[-1] if speeds else None
    cur.append(_L(f"Takılı: {_gb(installed)}", f"Installed: {_gb(installed)}") +
               (f" — {kind}" if kind else "") + (f" {speed} MT/s" if speed else ""))
    for m in mods:
        cur.append(f"{m.get('locator') or '?'}: {_gb(m.get('size'))}" + (f", {m['part']}" if m.get("part") else ""))
    if slots_total:
        cur.append(_L(f"Yuva: {len(mods)} / {slots_total} dolu", f"Slots: {len(mods)} / {slots_total} used"))
    if maxcap:
        cur.append(_L(f"BIOS'un bildirdiği en yüksek: {_gb(maxcap)}", f"Max reported by BIOS: {_gb(maxcap)}"))
    if commit_pct is not None:
        cur.append(_L(f"Şu anki bellek kullanımı: %{commit_pct:.0f}", f"Memory in use now: {commit_pct:.0f}%"))
    recs = []
    soldered = (types and types[0].startswith("LPDDR")) or (not slots_total and laptop)
    if soldered:
        recs.append({"title": _L("Bellek lehimli", "Memory is soldered"),
                     "detail": _L("LPDDR bellek anakarta lehimlidir, yükseltilemez.",
                                  "LPDDR memory is soldered to the board and can't be upgraded."), "spec": ""})
        return {"key": "memory", "title": _L("Bellek", "Memory"), "current": cur, "recs": recs}
    spec_kind = kind or (types[0] if types else "")
    sp = f" {speed} MT/s" if speed else ""
    empty = max(0, (slots_total or 0) - len(mods))
    sizes = sorted({m.get("size") for m in mods if m.get("size")})
    if empty and mods:
        same = sizes[-1] if sizes else 8 * GB
        recs.append({
            "title": _L(f"Boş yuvaya {_gb(same)} ekle → {_gb(installed + same)}",
                        f"Add {_gb(same)} to the empty slot → {_gb(installed + same)}"),
            "detail": _L(("Tek modül tek kanalda çalışır: aynı boyutta ikinci modül çift kanalı açar, bellek bant "
                          "genişliği ~2 katına çıkar (oyun / tümleşik ekran kartı için belirgin). " if len(mods) == 1
                          else "") + "Aynı tür ve hızda (ya da daha hızlısı — hepsi en yavaş modülün hızında çalışır) "
                         "bir modül alın; aynı üretici / parça numarası en sorunsuzudur.",
                         ("A single module runs single-channel: a second one of the same size enables dual-channel, "
                          "~2x memory bandwidth (noticeable in games / integrated graphics). " if len(mods) == 1
                          else "") + "Buy the same type and speed (or faster — all run at the slowest module's "
                         "speed); the same maker / part number is the safest."),
            "spec": f"{spec_kind}{sp}, {_gb(same)}" + (f" ({mods[0]['part']})" if mods[0].get("part") else "")})
    target = None
    for t_ in (16, 32, 64, 128):
        if t_ * GB > installed and (not maxcap or t_ * GB <= maxcap):
            target = t_ * GB
            break
    if target and slots_total and not empty:
        per = target // slots_total
        recs.append({
            "title": _L(f"Modülleri değiştir → {_gb(target)}", f"Replace the modules → {_gb(target)}"),
            "detail": _L(f"Yuvaların hepsi dolu: {slots_total} × {_gb(per)} eş takım (kit) alın; eski modüller çıkar. "
                         "Eş takım çift kanal ve uyum için en güvenlisidir.",
                         f"All slots are used: buy a matched {slots_total} × {_gb(per)} kit; the old modules come out. "
                         "A matched kit is safest for dual-channel and compatibility."),
            "spec": f"{spec_kind}{sp}, {slots_total} × {_gb(per)} kit"})
    if maxcap and installed >= maxcap:
        recs.append({"title": _L("En yüksek kapasitede", "At maximum capacity"),
                     "detail": _L("BIOS'un bildirdiği en yüksek kapasite takılı.", "The BIOS-reported maximum is installed."),
                     "spec": ""})
    if maxcap:
        recs.append({"title": _L("En yüksek kapasite hakkında", "About maximum capacity"),
                     "detail": _L(f"BIOS {_gb(maxcap)} bildiriyor; çoğu zaman işlemcinin desteklediği daha yüksektir. "
                                  "Daha büyüğünü almadan önce üreticinin destek sayfasına / işlemcinin özelliklerine bakın.",
                                  f"The BIOS reports {_gb(maxcap)}; the CPU often supports more. Check the maker's "
                                  "support page / CPU specs before buying larger."), "spec": ""})
    if commit_pct is not None and commit_pct >= 85 and installed <= 16 * GB:
        recs.insert(0, {"title": _L("Bellek yetersiz kalıyor", "Memory is running short"),
                        "detail": _L("Bellek kullanımı yüksek: yükseltme en belirgin hız artışını sağlar.",
                                     "Memory use is high: an upgrade gives the most noticeable speed-up."),
                        "spec": ""})
    return {"key": "memory", "title": _L("Bellek", "Memory"), "current": cur, "recs": recs}


def collect_inputs():
    """advise() için ham veri (WMI; COM iş parçacığında çağır)."""
    import psutil
    from . import system, wmi
    enc = wmi.query("SELECT ChassisTypes FROM Win32_SystemEnclosure", quiet=True)
    chassis = set()
    for e in enc:
        chassis |= set(e.get("ChassisTypes") or [])
    laptop = bool(chassis & LAPTOP_CHASSIS)
    try:
        import psutil as _p
        laptop = laptop or bool(_p.sensors_battery())
    except Exception:
        pass
    try:
        slots = system.storage_slots()
    except Exception as e:
        log_error(f"upgrade slots: {e!r}")
        slots = {"slots": [], "external": [], "tb": False}
    pds = wmi.query("SELECT FriendlyName,MediaType,BusType,Size,HealthStatus FROM MSFT_PhysicalDisk",
                    "root\\Microsoft\\Windows\\Storage", quiet=True)
    disks = [{"name": wmi.clean(d.get("FriendlyName")) or "?", "media": system.MEDIA.get(d.get("MediaType")),
              "bus": system.BUS.get(d.get("BusType")), "size": int(d.get("Size") or 0),
              "health": d.get("HealthStatus")} for d in pds]
    used = 0
    for p in psutil.disk_partitions():
        if "fixed" in (p.opts or "") or p.fstype:
            try:
                used += psutil.disk_usage(p.mountpoint).used
            except OSError:
                pass
    mods = []
    for m in wmi.query("SELECT DeviceLocator,Capacity,Speed,ConfiguredClockSpeed,SMBIOSMemoryType,FormFactor,PartNumber "
                       "FROM Win32_PhysicalMemory", quiet=True):
        mods.append({"size": int(m.get("Capacity") or 0), "type": MEM_TYPES.get(m.get("SMBIOSMemoryType")),
                     "form": FORM.get(m.get("FormFactor")), "speed": m.get("Speed") or m.get("ConfiguredClockSpeed"),
                     "part": wmi.clean(m.get("PartNumber")), "locator": wmi.clean(m.get("DeviceLocator"))})
    arr = wmi.query("SELECT MemoryDevices,MaxCapacityEx,MaxCapacity FROM Win32_PhysicalMemoryArray", quiet=True)
    slots_total = sum(int(a.get("MemoryDevices") or 0) for a in arr)
    maxcap = sum(int(a.get("MaxCapacityEx") or a.get("MaxCapacity") or 0) for a in arr) * 1024
    vm = psutil.virtual_memory()
    return {"laptop": laptop, "slots": slots, "disks": disks, "used": used, "mods": mods, "slots_total": slots_total,
            "maxcap": maxcap, "total": vm.total, "mem_pct": vm.percent}


def advise(inputs=None):
    d = inputs or collect_inputs()
    secs = [storage_advice(d["slots"], d["disks"], d["used"], d["laptop"]),
            memory_advice(d["mods"], d["slots_total"], d["maxcap"], d["laptop"], d["total"], d["mem_pct"])]
    if d["laptop"]:
        secs.append({"key": "other", "title": _L("Diğer", "Other"), "current": [], "recs": [{
            "title": _L("Ekran kartı / işlemci", "Graphics card / CPU"),
            "detail": _L("Dizüstünde işlemci ve ekran kartı anakarta lehimlidir, değiştirilemez. Bellek ve disk "
                         "yükseltmesi, temiz Windows, termal macun yenileme ve fan temizliği en etkili adımlardır.",
                         "In a laptop the CPU and GPU are soldered and can't be replaced. Memory and disk upgrades, a "
                         "clean Windows, fresh thermal paste and a fan clean-out are the most effective steps."),
            "spec": ""}]})
    return {"laptop": d["laptop"], "sections": secs}
