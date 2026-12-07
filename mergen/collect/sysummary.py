"""Sistem sekmesinin üstündeki tek ekranlık özet (saf işlev: sistem verisinden kutucuklar).

summary(data, live) → [{"id", "icon", "title", "value", "sub", "s"}]. data: collect.system.collect() çıktısı (ya da
önbellek); live: o an ölçülen değerler {"uptime_s", "disk": {"mount", "free", "total"}} — önbellek eski olsa da
çalışma süresi ve boş alan güncel görünsün. Değer yoksa kutucuk atlanır (masaüstünde pil kutucuğu çıkmaz)."""
import re

from . import fmt


def _sections(data):
    return {s.get("id"): s for s in (data or {}).get("sections", []) if isinstance(s, dict)}


def _row(sec, key):
    for r in (sec or {}).get("rows", []):
        if r.get("k") == key and r.get("v") not in (None, ""):
            return r.get("v")
    return None


def _grow(group, key):
    for r in group.get("rows", []):
        if r.get("k") == key and r.get("v") not in (None, ""):
            return r.get("v")
    return None


def _num(v):
    if isinstance(v, dict):
        v = v.get("v")
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def cpu_short(name):
    """"11th Gen Intel(R) Core(TM) i5-11400H @ 2.70GHz" → "Intel Core i5-11400H"."""
    s = re.sub(r"\((?:R|TM|C)\)|®|™", "", str(name or ""))
    s = re.sub(r"\s*@.*$", "", s)
    s = re.sub(r"^\d+(?:st|nd|rd|th) Gen\s+", "", s, flags=re.I)
    s = re.sub(r"\b(?:CPU|Processor|\d+-Core)\b", "", s, flags=re.I)
    return re.sub(r"\s{2,}", " ", s).strip() or None


def uptime_text(seconds, t):
    if seconds is None:
        return None
    m = int(seconds // 60)
    d, m = divmod(m, 1440)
    h, m = divmod(m, 60)
    return t("val_uptime", d=d, h=h, m=m)


def summary(data, t=None, live=None):
    if t is None:
        from ..i18n import t
    live = live or {}
    S = _sections(data)
    tx = lambda v: fmt.text(v, t)                                      # noqa: E731
    tiles = []

    def add(id_, icon, title, value, sub=None, s=False):
        if value in (None, "", "—"):
            return
        tiles.append({"id": id_, "icon": icon, "title": t(title), "value": value, "sub": sub or "", "s": s})

    g = S.get("general")
    mfr, model = _row(g, "lbl_manufacturer"), _row(g, "lbl_model")
    name = " ".join(str(x) for x in (mfr, model) if x and str(x) != "None")
    kind = _row(g, "lbl_system_type")
    add("pc", "computer", "sum_pc", name or None, tx(kind) if kind else None)

    c = S.get("cpu")
    cores, threads = _row(c, "lbl_cores"), _row(c, "lbl_threads")
    add("cpu", "memory", "sum_cpu", cpu_short(_row(c, "lbl_cpu_name")),
        t("sum_cores", c=cores, t=threads) if cores and threads else None)

    m = S.get("memory")
    inst = _row(m, "lbl_installed")
    parts = [tx(x) for x in (_row(m, "lbl_mem_type"), _row(m, "lbl_mem_speed"), _row(m, "lbl_channels")) if x]
    add("memory", "ram", "sum_memory", tx(inst) if inst else None, " · ".join(parts))

    gp = S.get("gpu") or {}
    gpus = [gr for gr in gp.get("groups", []) if gr.get("title")]
    if gpus:
        def score(gr):                                     # ayrık kart önce (büyük adanmış bellek)
            return _num(_grow(gr, "lbl_vram")) or 0
        gpus.sort(key=score, reverse=True)
        main = tx(gpus[0]["title"])
        main = re.sub(r"\((?:R|TM)\)", "", main).strip()
        vram = _grow(gpus[0], "lbl_vram")
        sub = [tx(vram)] if vram else []
        if len(gpus) > 1:
            sub.append(t("sum_more_gpu", n=len(gpus) - 1))
        add("gpu", "gpu", "sum_gpu", main, " · ".join(sub))

    dk = live.get("disk")
    st = S.get("storage") or {}
    disks = [gr for gr in st.get("groups", []) if _grow(gr, "lbl_disk_type") or _grow(gr, "lbl_size")]
    dsub = None
    if disks:
        dsub = " · ".join(x for x in (tx(disks[0]["title"]), tx(_grow(disks[0], "lbl_disk_type"))
                                      if _grow(disks[0], "lbl_disk_type") else None) if x)
    if dk and dk.get("total"):
        add("disk", "storage", "sum_disk", t("sum_free", m=dk.get("mount", ""), f=fmt.human_bytes(dk["free"]),
                                              s=fmt.human_bytes(dk["total"])), dsub)
    elif disks:
        add("disk", "storage", "sum_disk", tx(_grow(disks[0], "lbl_size")), dsub)

    win = _row(g, "lbl_windows")
    if isinstance(win, dict) and isinstance(win.get("a"), dict):
        add("windows", "desktop", "sum_windows", win["a"].get("name"), t("sum_build", b=win["a"].get("build")))
    elif win:
        add("windows", "desktop", "sum_windows", tx(win))

    bt = S.get("battery") or {}
    for gr in bt.get("groups", [])[:1]:
        h = _num(_grow(gr, "lbl_battery_health"))
        if h is not None:
            ch = _num(_grow(gr, "lbl_charge"))
            sub = [t("sum_charge", p=round(ch))] if ch is not None else []
            st_ = _grow(gr, "lbl_power_state")
            if st_:
                sub.append(tx(st_))
            add("battery", "battery", "sum_battery", t("sum_health", p=round(h)), " · ".join(sub))

    up = live.get("uptime_s")
    add("uptime", "schedule", "sum_uptime", uptime_text(up, t) if up is not None else
        (tx(_row(g, "lbl_uptime")) if _row(g, "lbl_uptime") else None),
        tx(_row(g, "lbl_last_boot")) if _row(g, "lbl_last_boot") else None)
    return tiles


def live_values():
    """O anki çalışma süresi ve sistem sürücüsünün boş alanı (hızlı; arayüz iş parçacığında çağrılabilir)."""
    import os
    import shutil
    import time
    out = {}
    try:
        import psutil
        out["uptime_s"] = max(0, time.time() - psutil.boot_time())
    except Exception:
        pass
    drive = (os.environ.get("SystemDrive") or "C:") + "\\"
    try:
        u = shutil.disk_usage(drive)
        out["disk"] = {"mount": drive.rstrip("\\"), "free": u.free, "total": u.total}
    except OSError:
        pass
    return out
