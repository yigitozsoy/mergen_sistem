"""Darboğaz ipuçları (Performans sekmesi): son ölçümlerden saf kural motoru, arayüzsüz ve test edilebilir.

hints(history, temps=None, span=30) → [(anahtar, biçim değerleri, düzey)], düzey: "warn" (dikkat) / "info".
history: monitor örnekleri (en yeni sonda). temps: {"cpu": °C, "gpu": °C} son sıcaklıklar (yoksa None).
Eşikler bilinçli olarak tutucu: kısa sıçramalar değil, `span` saniyelik ortalamalar."""


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _top_name(s, k):
    top = (s or {}).get("top", {}).get(k) or []
    return top[0][0] if top else None


def hints(history, temps=None, span=30):
    hist = list(history)[-span:]
    if len(hist) < min(5, span):
        return []
    cur = hist[-1]
    out = []

    # işlemci
    cpu = _avg([s["cpu"]["util"] for s in hist if s.get("cpu")])
    cores = [s["cpu"].get("cores") or [] for s in hist if s.get("cpu")]
    ncores = min((len(c) for c in cores), default=0)
    core_avg = [_avg([c[i] for c in cores]) for i in range(ncores)]
    busiest = max(core_avg) if core_avg else None
    if cpu is not None and cpu >= 90:
        out.append(("hint_cpu_high", {"v": round(cpu), "p": _top_name(cur, "cpu") or "—"}, "warn"))
    elif busiest is not None and busiest >= 95 and cpu is not None and cpu < 60 and ncores > 1:
        out.append(("hint_single_thread", {"i": core_avg.index(busiest), "p": _top_name(cur, "cpu") or "—"}, "info"))
    c = cur.get("cpu") or {}
    mhz = _avg([s["cpu"].get("mhz") for s in hist if s.get("cpu")])
    if c.get("base_mhz") and mhz and cpu is not None and cpu >= 70 and mhz < 0.6 * c["base_mhz"]:
        out.append(("hint_throttle", {"v": round(mhz), "b": round(c["base_mhz"])}, "warn"))
    t = (temps or {}).get("cpu")
    if t is not None and t >= 95:
        out.append(("hint_cpu_hot", {"v": round(t)}, "warn"))
    t = (temps or {}).get("gpu")
    if t is not None and t >= 87:
        out.append(("hint_gpu_hot", {"v": round(t)}, "warn"))

    # bellek
    mem = _avg([s["mem"]["util"] for s in hist if s.get("mem")])
    m = cur.get("mem") or {}
    if mem is not None and mem >= 90:
        out.append(("hint_mem_high", {"v": round(mem), "p": _top_name(cur, "mem") or "—"}, "warn"))
    if m.get("commit") and m.get("commit_limit") and m["commit"] / m["commit_limit"] >= 0.9:
        out.append(("hint_commit", {"v": round(100 * m["commit"] / m["commit_limit"])}, "warn"))

    # diskler
    for d in cur.get("disks", []):
        series = [x for s in hist for x in s.get("disks", []) if x.get("id") == d.get("id")]
        act = _avg([x.get("active") for x in series])
        resp = _avg([x.get("resp_ms") for x in series])
        name = f"{d.get('id')}" + (f" ({d['letters']})" if d.get("letters") else "")
        if act is not None and act >= 90:
            out.append(("hint_disk_busy", {"d": name, "v": round(act), "p": _top_name(cur, "disk") or "—"}, "warn"))
        elif resp is not None and resp >= 50 and act is not None and act >= 20:
            out.append(("hint_disk_slow", {"d": name, "v": round(resp)}, "info"))

    # ekran kartları
    for g in cur.get("gpus", []):
        series = [x for s in hist for x in s.get("gpus", []) if x.get("luid") == g.get("luid")]
        u = _avg([x.get("util") for x in series])
        if u is not None and u >= 95:
            out.append(("hint_gpu_bound", {"g": g.get("name") or g.get("index")}, "info"))
        if g.get("ded_total") and g.get("ded_used") and g["ded_used"] / g["ded_total"] >= 0.95:
            out.append(("hint_vram_full", {"g": g.get("name") or g.get("index")}, "warn"))
    return out
