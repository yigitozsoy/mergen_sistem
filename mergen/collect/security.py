"""Güvenlik ve kaynak taraması (salt okunur): kaynak tüketen süreçler, gizli madenci (miner) belirtileri, şüpheli
süreçler, Microsoft Defender durumu.

Hiçbir şey ağa gönderilmez, hiçbir süreç kendiliğinden sonlandırılmaz. Kurallar sezgiseldir: puan yüksekse
"şüpheli", tek bir belirti "dikkat" — kesin hüküm değil; son karar Defender taramasıyla / kullanıcıyla.

    hogs(seconds)        → belirli sürede en çok işlemci / ekran kartı / bellek / disk kullananlar
    scan(sample=None)    → şüpheli süreçler (puanlı, gerekçeli)
    defender()           → Defender / güvenlik duvarı / üçüncü taraf antivirüs durumu
    defender_scan(kind)  → MpCmdRun ile hızlı / tam tarama ya da tek dosya taraması (görünür konsolda)"""
import os
import re
import subprocess
import time

from ..config import log_error
from ..i18n import is_tr

WINDIR = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
SYS32 = os.path.join(WINDIR, "system32")
WOW64 = os.path.join(WINDIR, "syswow64")
NO_WINDOW = 0x08000000


def _L(tr, en):
    return tr if is_tr() else en


# ------------------------------------------------------------------------------------------------ kaynak tüketenler
def _gpu_counters():
    try:
        from .pdh import Counters
        c = Counters()
        if not c.add("gpu", r"\GPU Engine(*)\Utilization Percentage"):
            c.close()
            return None
        c.collect()
        return c
    except Exception as e:
        log_error(f"security gpu pdh: {e!r}")
        return None


def hogs(seconds=3.0):
    """`seconds` boyunca örnekler → {"t": sn, "ncpu", "procs": [{pid, name, cpu, gpu, gpu_engine, mem, io, window}]}.
    cpu: tüm çekirdeklerin yüzdesi (Görev Yöneticisi gibi), io: B/sn (okuma + yazma + diğer), mem: özel çalışma kümesi."""
    import psutil
    from . import ntproc, procs
    ncpu = psutil.cpu_count() or 1
    gc = _gpu_counters()
    a = {p["pid"]: p for p in ntproc.snapshot()}
    t0 = time.time()
    time.sleep(max(0.5, seconds))
    b = ntproc.snapshot()
    dt = max(0.1, time.time() - t0)
    gpu = {}
    if gc is not None:
        try:
            from .pdh import gpu_engines
            gc.collect()
            _ad, gpu = gpu_engines(gc.array("gpu"))
        finally:
            gc.close()
    wins = procs.window_pids()
    out = []
    for p in b:
        pid = p["pid"]
        if pid == 0:
            continue
        q = a.get(pid)
        if q is None or q["create"] != p["create"]:
            continue
        cpu = max(0.0, (p["cpu_s"] - q["cpu_s"]) / dt / ncpu * 100)
        io = max(0, (p["io_read"] + p["io_write"] + p["io_other"]) - (q["io_read"] + q["io_write"] + q["io_other"])) / dt
        g = gpu.get(pid)
        out.append({"pid": pid, "ppid": p["ppid"], "name": p["name"], "cpu": min(100.0, cpu),
                    "gpu": min(100.0, g[0]) if g else 0.0, "gpu_engine": g[1] if g else "",
                    "mem": p["ws_private"] or p["private"], "io": io, "window": pid in wins,
                    "session": p["session"], "create": p["create"]})
    return {"t": dt, "ncpu": ncpu, "procs": out}


def group_by_name(rows):
    """Aynı adlı süreçleri topla (Chrome'un 30 süreci tek satır) → [{name, n, cpu, gpu, mem, io, window, pids}]."""
    g = {}
    for r in rows:
        k = r["name"].casefold()
        e = g.get(k)
        if e is None:
            e = g[k] = {"name": r["name"], "n": 0, "cpu": 0.0, "gpu": 0.0, "mem": 0, "io": 0.0, "window": False,
                        "pids": []}
        e["n"] += 1
        e["cpu"] += r["cpu"]
        e["gpu"] = max(e["gpu"], r["gpu"])
        e["mem"] += r["mem"] or 0
        e["io"] += r["io"]
        e["window"] = e["window"] or r["window"]
        e["pids"].append(r["pid"])
    for e in g.values():
        e["cpu"] = min(100.0, e["cpu"])
    return list(g.values())


# ------------------------------------------------------------------------------------------------ şüpheli süreçler
MINER_NAMES = {
    "xmrig", "xmrig-notls", "xmr-stak", "xmr-stak-rx", "nbminer", "t-rex", "trex", "phoenixminer", "lolminer",
    "gminer", "miner", "teamredminer", "nanominer", "ethminer", "cpuminer", "cpuminer-opt", "minerd", "bminer",
    "srbminer", "srbminer-multi", "cgminer", "bfgminer", "ccminer", "claymore", "ethdcrminer64", "nsgpucnminer",
    "excavator", "kawpowminer", "rigel", "bzminer", "onezerominer", "wildrig", "wildrig-multi", "z-enemy",
    "nicehashminer", "nicehash quickminer", "quickminer", "xmrminer", "minergate", "minergate-cli", "nheqminer",
    "ewbf", "miniz", "cryptodredge", "zjazz", "sgminer", "multiminer", "unmineable", "kryptex", "cudominer",
}
MINER_CMD = re.compile(
    r"stratum\d?\+(tcp|ssl|tls)://|--donate-level|--coin[ =]|--algo[ =]|\s-a\s+(ethash|etchash|kawpow|randomx|rx/0|"
    r"cn/r|autolykos2?|octopus|kheavyhash|equihash|beamhash|cuckoo\w*|zelhash|firopow|nexapow|fishhash|karlsenhash)|"
    r"nicehash\.com|minexmr|supportxmr|moneroocean|nanopool|2miners|f2pool|ethermine|hashvault|herominers|"
    r"unmineable|c3pool|xmrpool|hiveon|flypool|woolypooly|kryptex\.network|zpool\.ca|mining-dutch|prohashing|"
    r"--cuda|--opencl.*--pool|-o\s+(pool|xmr|eth|rvn|etc|erg)[\w.-]*:\d+", re.I)
POOL_PORTS = {3333, 3334, 3357, 4444, 5555, 5556, 7777, 8008, 9000, 10128, 10300, 10343, 13333, 14433, 14444,
              17777, 18081, 19999, 20535, 20580, 45560, 45700}

# Windows'un çekirdek süreçleri → yalnızca bu klasörlerden çalışır
SYSTEM_EXES = {
    "svchost.exe": (SYS32, WOW64), "csrss.exe": (SYS32,), "lsass.exe": (SYS32,), "services.exe": (SYS32,),
    "smss.exe": (SYS32,), "wininit.exe": (SYS32,), "winlogon.exe": (SYS32,), "explorer.exe": (WINDIR,),
    "dwm.exe": (SYS32,), "spoolsv.exe": (SYS32,), "taskhostw.exe": (SYS32,), "conhost.exe": (SYS32,),
    "rundll32.exe": (SYS32, WOW64), "dllhost.exe": (SYS32, WOW64), "runtimebroker.exe": (SYS32,),
    "sihost.exe": (SYS32,), "ctfmon.exe": (SYS32, WOW64), "lsm.exe": (SYS32,), "wmiprvse.exe": (SYS32, WOW64, os.path.join(SYS32, "wbem"), os.path.join(WOW64, "wbem")),
    "taskmgr.exe": (SYS32, WOW64), "regsvr32.exe": (SYS32, WOW64), "fontdrvhost.exe": (SYS32,),
    "searchindexer.exe": (SYS32,), "audiodg.exe": (SYS32,), "msmpeng.exe": (),
}
SCRIPT_HOSTS = {"powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe", "mshta.exe", "cmd.exe", "rundll32.exe",
                "regsvr32.exe", "msbuild.exe", "installutil.exe", "certutil.exe", "bitsadmin.exe"}
BAD_SCRIPT = re.compile(
    r"-e(nc|ncodedcommand)?\s+[A-Za-z0-9+/=]{40,}|-w(indowstyle)?\s+h(idden)?\b.*(iex|invoke-expression|downloadstring|"
    r"frombase64string)|iex\s*\(\s*(new-object|\(new-object|iwr|irm|invoke-webrequest)|downloadstring\(|"
    r"frombase64string\(|mshta\s+(https?|javascript|vbscript):|regsvr32.*/i:\s*https?|scrobj\.dll|"
    r"certutil.*-urlcache.*-f|bitsadmin.*/transfer|rundll32.*javascript:|"
    r"\\(appdata\\local\\temp|users\\public|programdata)\\[^\\]+\.(js|jse|vbs|vbe|hta|ps1|bat|cmd|wsf)\b", re.I)


def _user_dirs():
    home = os.path.normcase(os.path.expanduser("~"))
    tmp = os.path.normcase(os.environ.get("TEMP", os.path.join(home, "AppData", "Local", "Temp")))
    return {
        "temp": [tmp, os.path.join(WINDIR, "temp")],
        "downloads": [os.path.join(home, "downloads")],
        "public": [os.path.normcase(os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public")))],
        "recycle": [os.path.normcase("C:\\$recycle.bin")],
        "roaming_root": [os.path.join(home, "appdata", "roaming")],
        "programdata_root": [os.path.normcase(os.environ.get("ProgramData", r"C:\ProgramData"))],
        "localappdata_root": [os.path.join(home, "appdata", "local")],
    }


def location_kind(exe, dirs=None):
    """Exe şüpheli bir yerde mi → "temp" | "downloads" | "public" | "recycle" | "*_root" (o klasörün hemen altında,
    alt klasörsüz) | ""."""
    if not exe:
        return ""
    p = os.path.normcase(exe)
    folder = os.path.dirname(p)
    for kind, roots in (dirs or _user_dirs()).items():
        for root in roots:
            if kind.endswith("_root"):
                if folder == root:
                    return kind
            elif folder == root or folder.startswith(root + os.sep):
                return kind
    return ""


def _lev1(a, b):
    """a ile b arasında tek harf farkı (ekleme / silme / değiştirme / yer değiştirme) var mı."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    s, t_ = (a, b) if len(a) < len(b) else (b, a)
    for i in range(len(t_)):
        if t_[:i] + t_[i + 1:] == s:
            return True
    return False


def lookalike(name):
    """"svch0st.exe", "scvhost.exe", "lsas.exe" gibi bir sistem adını taklit eden ad → taklit edilen ad ya da None."""
    n = (name or "").casefold()
    if n in SYSTEM_EXES or not n.endswith(".exe"):
        return None
    base = n[:-4].replace("0", "o").replace("1", "l")
    for s in SYSTEM_EXES:
        sb = s[:-4]
        if len(sb) >= 5 and (base == sb or _lev1(base, sb)):
            return s
    return None


def evaluate(p, sig=None, conns=(), usage=None, dirs=None):
    """Tek süreç için belirtiler (saf işlev, test edilebilir).
    p: {pid, name, exe, cmdline}; sig: signature.check sonucu; conns: [(uzak ip, uzak port)];
    usage: {cpu, gpu, window}. → (puan, [(kod, ağırlık, metin)])"""
    name = (p.get("name") or "").casefold()
    stem = name[:-4] if name.endswith(".exe") else name
    exe = p.get("exe") or ""
    cmd = p.get("cmdline") or ""
    reasons = []

    def add(code, w, tr, en):
        reasons.append((code, w, _L(tr, en)))

    signed = (sig or {}).get("status") == "signed"
    signer = (sig or {}).get("signer") or ""
    if stem in MINER_NAMES or re.search(r"(^|[-_ ])(xmrig|miner|nbminer|lolminer|t-rex)([-_ .]|$)", stem):
        add("miner_name", 5, "bilinen madenci (miner) adı", "known crypto-miner name")
    if MINER_CMD.search(cmd):
        add("miner_cmd", 6, "komut satırında madencilik havuzu / algoritma", "mining pool / algorithm in command line")
    pool = sorted({port for _ip, port in conns if port in POOL_PORTS})
    if pool:
        add("pool_port", 3, f"madencilik havuzlarının bağlantı noktasına bağlı ({', '.join(map(str, pool))})",
            f"connected to a mining-pool port ({', '.join(map(str, pool))})")
    if name in SYSTEM_EXES and exe:
        allowed = SYSTEM_EXES[name]
        folder = os.path.normcase(os.path.dirname(exe))
        if allowed and folder not in allowed:
            add("masquerade", 6, f"Windows süreci adı ama {os.path.dirname(exe)} içinden çalışıyor",
                f"Windows process name but runs from {os.path.dirname(exe)}")
    look = lookalike(name)
    if look and not signed:
        add("lookalike", 4, f"{look} adını taklit ediyor", f"imitates {look}")
    loc = location_kind(exe, dirs)
    if loc:
        txt = {"temp": ("geçici klasörden çalışıyor", "runs from a temp folder"),
               "downloads": ("İndirilenler'den çalışıyor", "runs from Downloads"),
               "public": ("Ortak (Public) klasörden çalışıyor", "runs from the Public folder"),
               "recycle": ("Geri Dönüşüm Kutusu'ndan çalışıyor", "runs from the Recycle Bin")}.get(
            loc, ("AppData / ProgramData kökünden çalışıyor", "runs directly from AppData / ProgramData"))
        add("location", 3 if loc in ("temp", "recycle", "public") else 2, *txt)
    if sig is not None and os.path.isabs(exe):
        st = sig.get("status")
        if st == "missing":
            add("deleted", 3, "çalışan dosya diskte yok (silinmiş)", "running file no longer exists on disk")
        elif st in ("unsigned",):
            add("unsigned", 1, "imzasız", "unsigned")
        elif st in ("untrusted", "invalid"):
            add("bad_sig", 2, "imzası geçersiz / bozuk" if st == "invalid" else "imzası güvenilmeyen bir sertifikadan",
                "invalid / tampered signature" if st == "invalid" else "signed by an untrusted certificate")
    if name in SCRIPT_HOSTS and BAD_SCRIPT.search(cmd):
        add("script", 5, "gizlenmiş / indirip çalıştıran betik komutu", "obfuscated / download-and-run script command")
    u = usage or {}
    if u and not u.get("window") and not signed:
        if u.get("gpu", 0) >= 40:
            add("bg_gpu", 3, f"penceresiz, imzasız ve ekran kartını %{u['gpu']:.0f} kullanıyor",
                f"windowless, unsigned and using {u['gpu']:.0f}% GPU")
        elif u.get("cpu", 0) >= 25:
            add("bg_cpu", 2, f"penceresiz, imzasız ve işlemciyi %{u['cpu']:.0f} kullanıyor",
                f"windowless, unsigned and using {u['cpu']:.0f}% CPU")
    score = sum(w for _c, w, _t in reasons)
    # Güvenilir bir yayımcının imzası tek başına zayıf belirtileri (konum, arka plan) siler
    if signed and signer and score and all(c in ("location",) for c, _w, _t in reasons):
        score = 0
    return score, reasons


def level(score):
    return "high" if score >= 6 else "medium" if score >= 3 else "low" if score > 0 else ""


def _connections():
    """{pid: [(uzak ip, uzak port)]} — yalnızca kurulu TCP bağlantıları."""
    import psutil
    out = {}
    try:
        for c in psutil.net_connections(kind="tcp"):
            if c.raddr and c.pid and c.status == psutil.CONN_ESTABLISHED:
                out.setdefault(c.pid, []).append((c.raddr.ip, c.raddr.port))
    except Exception as e:
        log_error(f"security conns: {e!r}")
    return out


def scan(sample=None, sample_secs=3.0, min_score=2, progress=None):
    """Tüm süreçleri tarar → [{pid, name, exe, cmdline, score, level, reasons: [metin], codes, signer, sig,
    cpu, gpu, mem, window}] puana göre. sample: hogs() sonucu (yoksa alınır)."""
    import psutil
    from . import signature
    if sample is None:
        if progress:
            progress(_L("kaynak kullanımı ölçülüyor…", "measuring resource use…"))
        sample = hogs(sample_secs)
    usage = {r["pid"]: r for r in sample["procs"]}
    conns = _connections()
    dirs = _user_dirs()
    if progress:
        progress(_L("süreçler ve imzalar denetleniyor…", "checking processes and signatures…"))
    out = []
    for proc in psutil.process_iter(["pid", "name", "exe", "cmdline", "ppid"]):
        info = proc.info
        pid = info["pid"]
        if pid in (0, 4):
            continue
        exe = info.get("exe") or ""
        try:
            cmd = " ".join(info.get("cmdline") or [])
        except Exception:
            cmd = ""
        sig = signature.check(exe) if exe and os.path.isabs(exe) else None
        u = usage.get(pid) or {}
        score, reasons = evaluate({"name": info.get("name"), "exe": exe, "cmdline": cmd}, sig, conns.get(pid, ()),
                                  u, dirs)
        if score < min_score:
            continue
        out.append({"pid": pid, "ppid": info.get("ppid"), "name": info.get("name") or "", "exe": exe,
                    "cmdline": cmd, "score": score, "level": level(score), "reasons": [r[2] for r in reasons],
                    "codes": [r[0] for r in reasons], "signer": (sig or {}).get("signer") or "",
                    "sig": (sig or {}).get("status") or "", "cpu": u.get("cpu", 0.0), "gpu": u.get("gpu", 0.0),
                    "mem": u.get("mem") or 0, "window": bool(u.get("window")),
                    "remote": sorted({f"{ip}:{port}" for ip, port in conns.get(pid, ())})[:8]})
    out.sort(key=lambda r: (-r["score"], r["name"].casefold()))
    return out


# ------------------------------------------------------------------------------------------------ Defender
def _wmi_first(q, ns):
    from . import wmi
    try:
        return (wmi.query(q, ns, quiet=True) or [{}])[0]
    except Exception:
        return {}


def defender():
    """{defender: {av, realtime, tamper, sig_age, quick_age, full_age, sig_version, engine} | None,
    products: [{name, enabled, uptodate}], firewall: {Domain: bool, Private: bool, Public: bool} | {}, uac: bool | None,
    threats: [{name, severity, time, path}]}"""
    from . import wmi
    out = {"defender": None, "products": [], "firewall": {}, "uac": None, "threats": []}
    st = _wmi_first("SELECT * FROM MSFT_MpComputerStatus", "root\\Microsoft\\Windows\\Defender")
    if st:
        out["defender"] = {
            "av": bool(st.get("AntivirusEnabled")), "realtime": bool(st.get("RealTimeProtectionEnabled")),
            "tamper": st.get("IsTamperProtected"), "sig_age": st.get("AntivirusSignatureAge"),
            "quick_age": st.get("QuickScanAge"), "full_age": st.get("FullScanAge"),
            "sig_version": st.get("AntivirusSignatureVersion"), "engine": st.get("AMEngineVersion"),
            "running_mode": st.get("AMRunningMode")}
    try:
        for p in wmi.query("SELECT displayName,productState FROM AntiVirusProduct", "root\\SecurityCenter2",
                           quiet=True):
            state = int(p.get("productState") or 0)
            out["products"].append({"name": p.get("displayName") or "?", "enabled": (state >> 12) & 0xF in (1, 3),
                                    "uptodate": ((state >> 4) & 0xF) == 0})
    except Exception:
        pass
    try:
        for f in wmi.query("SELECT Name,Enabled FROM MSFT_NetFirewallProfile", "root\\StandardCimv2", quiet=True):
            out["firewall"][f.get("Name")] = bool(f.get("Enabled"))
    except Exception:
        pass
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System") as k:
            out["uac"] = bool(winreg.QueryValueEx(k, "EnableLUA")[0])
    except OSError:
        pass
    try:
        names = {}
        for t_ in wmi.query("SELECT ThreatID,ThreatName,SeverityID FROM MSFT_MpThreat",
                            "root\\Microsoft\\Windows\\Defender", quiet=True):
            names[t_.get("ThreatID")] = (t_.get("ThreatName"), t_.get("SeverityID"))
        for d in wmi.query("SELECT ThreatID,InitialDetectionTime,Resources,ThreatStatusID FROM MSFT_MpThreatDetection",
                           "root\\Microsoft\\Windows\\Defender", quiet=True)[:50]:
            nm, sev = names.get(d.get("ThreatID"), ("?", None))
            res = d.get("Resources") or []
            out["threats"].append({"name": nm, "severity": sev, "time": str(d.get("InitialDetectionTime") or "")[:19],
                                   "path": (list(res)[0] if res else ""), "status": d.get("ThreatStatusID")})
    except Exception:
        pass
    return out


def mpcmdrun():
    base = os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Microsoft", "Windows Defender", "Platform")
    try:
        vers = sorted((d for d in os.listdir(base) if re.match(r"\d", d)),
                      key=lambda v: [int(x) for x in re.findall(r"\d+", v)])
        for v in reversed(vers):
            p = os.path.join(base, v, "MpCmdRun.exe")
            if os.path.isfile(p):
                return p
    except OSError:
        pass
    p = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Windows Defender", "MpCmdRun.exe")
    return p if os.path.isfile(p) else None


def defender_cmd(kind="quick", path=None):
    """kind: quick | full | file → MpCmdRun komutu (liste) ya da None."""
    exe = mpcmdrun()
    if not exe:
        return None
    if kind == "file":
        if not path or not os.path.exists(path):
            return None
        return [exe, "-Scan", "-ScanType", "3", "-File", os.path.abspath(path)]
    return [exe, "-Scan", "-ScanType", "2" if kind == "full" else "1"]


def defender_scan(kind="quick", path=None, console=True):
    """Defender taramasını başlatır. console=True: görünür konsolda (kullanıcı ilerlemeyi görür) → Popen.
    console=False: bekler → (çıkış kodu, çıktı). Bulunan tehditleri Defender kendi ilkesine göre işler."""
    cmd = defender_cmd(kind, path)
    if not cmd:
        return None
    if console:
        line = subprocess.list2cmdline(cmd)
        return subprocess.Popen(["cmd.exe", "/c", line + " & echo. & pause"],
                                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x10))
    p = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW, timeout=4 * 3600)
    return p.returncode, (p.stdout or b"").decode("utf-8", "replace")
