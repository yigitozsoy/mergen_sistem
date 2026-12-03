"""Donanım denemeleri: disk hızı (geçici dosya, Windows önbelleği devre dışı) ve işlemci yük denemesi (saat düşüyor mu?).

İkisi de yalnızca kullanıcı başlatınca, süresi sınırlı çalışır; durdurulabilir. Disk denemesi yalnızca kendi geçici
dosyasını yazar ve siler."""
import ctypes
import hashlib
import mmap
import os
import random
import tempfile
import threading
import time
from ctypes import wintypes

from ..i18n import is_tr

MB = 1024 * 1024
BLOCK = 4 * MB
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.restype = ctypes.c_void_p
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
for _n in ("ReadFile", "WriteFile"):
    getattr(_k32, _n).argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
_k32.SetFilePointerEx.argtypes = [ctypes.c_void_p, ctypes.c_longlong, ctypes.c_void_p, wintypes.DWORD]
_k32.CloseHandle.argtypes = [ctypes.c_void_p]


def _L(tr, en):
    return tr if is_tr() else en


def disk_speed(folder=None, size_mb=512, cancelled=lambda: False, progress=None):
    """→ {"write", "read" (MB/s), "iops4k", "lat4k_ms", "size_mb", "drive"} ya da None (iptal)."""
    import psutil
    folder = folder or tempfile.gettempdir()
    if psutil.disk_usage(folder).free < (size_mb + 1024) * MB:
        raise OSError(_L("Diskte deneme için yeterli yer yok.", "Not enough free space for the test."))
    path = os.path.join(folder, f"mergen-disk-{os.getpid()}-{random.randrange(10 ** 9)}.tmp")
    buf = mmap.mmap(-1, BLOCK)                          # sayfa hizalı bellek (önbelleksiz G/Ç şartı)
    buf.write(os.urandom(BLOCK))
    addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
    n = wintypes.DWORD()
    # CREATE_NEW, NO_BUFFERING | WRITE_THROUGH | DELETE_ON_CLOSE: çökse de dosya kalmaz
    h = _k32.CreateFileW(path, 0xC0000000, 0, None, 1, 0x20000000 | 0x80000000 | 0x04000000, None)
    if h in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    blocks = max(1, size_mb * MB // BLOCK)
    try:
        def step(tr, en, fn):
            if progress:
                progress(_L(tr, en))
            _k32.SetFilePointerEx(h, 0, None, 0)
            t0 = time.perf_counter()
            for _i in range(blocks):
                if cancelled():
                    return None
                if not fn(h, addr, BLOCK, ctypes.byref(n), None) or n.value != BLOCK:
                    raise ctypes.WinError(ctypes.get_last_error())
            return blocks * BLOCK / MB / max(1e-6, time.perf_counter() - t0)
        w = step("yazma ölçülüyor…", "measuring writes…", _k32.WriteFile)
        r = step("okuma ölçülüyor…", "measuring reads…", _k32.ReadFile) if w else None
        if not r:
            return None
        if progress:
            progress(_L("küçük dosya hızı ölçülüyor…", "measuring small reads…"))
        cnt, t0 = 0, time.perf_counter()
        while time.perf_counter() - t0 < 3 and not cancelled():
            _k32.SetFilePointerEx(h, random.randrange(blocks * BLOCK // 4096) * 4096, None, 0)
            if not _k32.ReadFile(h, addr, 4096, ctypes.byref(n), None):
                raise ctypes.WinError(ctypes.get_last_error())
            cnt += 1
        el = time.perf_counter() - t0
        return {"write": w, "read": r, "iops4k": cnt / el, "lat4k_ms": el * 1000 / max(1, cnt), "size_mb": blocks * BLOCK // MB,
                "drive": os.path.splitdrive(os.path.abspath(folder))[0]}
    finally:
        _k32.CloseHandle(h)


def disk_verdict(r):
    """Saf: ölçümden sade yorum."""
    if r["iops4k"] < 400:
        return _L("Mekanik disk hızında. Windows bu diskteyse SSD büyük fark yaratır.", "Hard disk speed. An SSD would make a big difference.")
    if r["read"] < 250:
        return _L("SSD için yavaş. USB bağlantısı, eski SSD ya da arıza olabilir.", "Slow for an SSD: USB, old drive or a fault.")
    if r["read"] < 700:
        return _L("SATA SSD hızında, normal.", "SATA SSD speed, normal.")
    return _L("NVMe SSD hızında, iyi.", "NVMe SSD speed, good.")


def cpu_stress(seconds=30, cancelled=lambda: False, progress=None, temp=None, limit=97, critical=100):
    """Bütün çekirdekleri yükler. temp(): °C ya da None; 5 sn boyunca limit'in ya da 1 sn critical'in üstündeyse durur
    (fanlar geç hızlanır: anlık tepe durdurmaz).
    → {"seconds", "first", "last" (MB/s işleme hızı), "drop" (%), "max_temp", "stopped"}"""
    stop = threading.Event()
    n = os.cpu_count() or 4
    counts = [0] * n
    chunk = bytes(MB)

    def work(i):
        while not stop.is_set():
            hashlib.sha256(chunk).digest()              # GIL'i bırakır, çekirdek başına tam yük
            counts[i] += 1
    ts = [threading.Thread(target=work, args=(i,), daemon=True) for i in range(n)]
    for x in ts:
        x.start()
    rates, mx, why, prev, hot, crit, t0 = [], None, None, 0, 0, 0, time.perf_counter()
    last = t0
    try:
        while True:
            el = time.perf_counter() - t0
            if el >= seconds:
                break
            if cancelled():
                why = "cancel"
                break
            time.sleep(0.5)
            now, tot = time.perf_counter(), sum(counts)
            rates.append((tot - prev) / (now - last))
            prev, last = tot, now
            c = None
            try:
                c = temp() if temp else None
            except Exception:
                c = None
            if c is not None:
                mx = c if mx is None else max(mx, c)
                hot = hot + 1 if c >= limit else 0
                crit = crit + 1 if c >= critical else 0
                if hot >= 10 or crit >= 2:
                    why = "hot"
                    break
            if progress:
                progress(_L(f"{el:.0f} / {seconds} sn", f"{el:.0f} / {seconds} s") + (f" · {c:.0f} °C" if c is not None else ""))
    finally:
        stop.set()
        for x in ts:
            x.join(2)
    k = max(1, len(rates) // 5)
    first, end = sorted(rates[:k + 1])[-1] if rates else 0, sum(rates[-k:]) / k if rates else 0
    return {"seconds": time.perf_counter() - t0, "first": first, "last": end, "max_temp": mx, "stopped": why,
            "drop": max(0.0, (1 - end / first) * 100) if first else 0.0}


def cpu_verdict(r):
    if r["stopped"] == "hot":
        return _L("Uzun süre çok sıcak kaldığı için durduruldu. İnce dizüstülerde olabilir; eskiden olmuyorsa fan temizliği ve termal macun gerekebilir.",
                  "Stopped: too hot for too long. Thin laptops may do this; if it is new, clean the fans and renew the paste.")
    if r["stopped"] == "cancel":
        return _L("Durduruldu.", "Stopped.")
    if r["drop"] > 25:
        return _L(f"Yük altında hız %{r['drop']:.0f} düştü: ısı ya da güç sınırı. Fan temizliği ve güç modunu deneyin.",
                  f"Speed fell {r['drop']:.0f}% under load: heat or power limit. Clean the fans, check the power mode.")
    if r["drop"] > 12:
        return _L(f"Hız %{r['drop']:.0f} düştü; dizüstülerde olağan.", f"Speed fell {r['drop']:.0f}%; usual for laptops.")
    return _L("Yük altında hızını koruyor, iyi.", "Holds its speed under load, good.")
