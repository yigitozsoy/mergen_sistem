"""Ortak canlı örnekleyici: tek arka plan iş parçacığı saniyede bir sistem ölçümlerini (Performans) ve
istenirse süreç listesini (Görev yöneticisi) toplar, sinyallerle arayüze yollar.

Abonelik: monitor.want("perf", True) / monitor.want("procs", True). Kimse istemiyorsa iş parçacığı bekler
(gizli sekmede sorgu yok). Performans geçmişi burada tutulur: sekme gizliyken de birikir (Görev Yöneticisi gibi),
yalnızca çizim yapılmaz.

"perf" isteniyorsa her örneğe en çok kaynak kullanan süreçler de eklenir (s["top"]: cpu / mem / disk, her biri
TOP_N satır) — tek NtQuerySystemInformation çağrısı (~5 ms), psutil yok."""
import collections
import threading
import time

from PyQt6.QtCore import QObject, pyqtSignal

from .config import log_error

HISTORY = 3600         # en çok 1 sa (saniyede bir; örnek başına ~2 KB → ~7 MB)
TOP_N = 5


class Monitor(QObject):
    sample = pyqtSignal(dict)          # sistem ölçümleri (perf.SystemSampler.sample)
    procs = pyqtSignal(list)           # süreç satırları (procs.ProcessSampler.sample)

    def __init__(self, interval=1.0):
        super().__init__()
        self.interval = interval
        self._wants = set()
        self._cv = threading.Condition()
        self._stop = False
        self._thread = None
        self.history = collections.deque(maxlen=HISTORY)
        self._top = TopSampler()
        self.last = None

    def want(self, what, on):
        with self._cv:
            if on:
                self._wants.add(what)
            else:
                self._wants.discard(what)
            self._cv.notify_all()
        if on and self._thread is None:
            self._thread = threading.Thread(target=self._run, name="mergen-monitor", daemon=True)
            self._thread.start()

    def stop(self):
        with self._cv:
            self._stop = True
            self._cv.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=3)

    def _run(self):
        from .collect import perf, procs, wmi
        with wmi.com_thread():
            sysmp = prc = None
            try:
                while True:
                    with self._cv:
                        while not self._wants and not self._stop:
                            self._cv.wait()
                        if self._stop:
                            return
                        wants = set(self._wants)
                    t0 = time.time()
                    try:
                        if sysmp is None:
                            sysmp = perf.SystemSampler()
                        s = sysmp.sample()       # süreçlerin GPU sütunu da bu turdaki PDH verisinden gelir
                        if "perf" in wants:
                            try:
                                s["top"] = self._top.sample()
                            except Exception as e:
                                log_error(f"monitor top: {e!r}")
                        self.last = s
                        self.history.append(s)
                        self.sample.emit(s)
                        if "procs" in wants:
                            if prc is None:
                                prc = procs.ProcessSampler()
                            self.procs.emit(prc.sample(sysmp.gpu_per_pid))
                    except Exception as e:
                        log_error(f"monitor: {e!r}")
                    with self._cv:
                        self._cv.wait(max(0.05, self.interval - (time.time() - t0)))
                        if self._stop:
                            return
            finally:
                if sysmp is not None:
                    sysmp.close()


class TopSampler:
    """Ardışık iki süreç anlık görüntüsünden süreç başına CPU %, özel bellek ve disk G/Ç hızı; en yüksek TOP_N."""

    def __init__(self):
        import os
        self.ncpu = os.cpu_count() or 1
        self.prev = None
        self.t_prev = None

    def sample(self):
        from .collect import ntproc
        now = time.time()
        snap = ntproc.snapshot()
        cur = {(p["pid"], p["create"]): p for p in snap if p["pid"] not in (0,)}
        out = {"cpu": [], "mem": [], "disk": []}
        prev, dt = self.prev, (now - self.t_prev) if self.t_prev else None
        rows = []
        for key, p in cur.items():
            q = prev.get(key) if prev and dt else None
            cpu = max(0.0, (p["cpu_s"] - q["cpu_s"]) / dt / self.ncpu * 100) if q else None
            io = max(0.0, (p["io_read"] + p["io_write"] - q["io_read"] - q["io_write"]) / dt) if q else None
            rows.append((p["name"], p["pid"], cpu, p["ws_private"] or p["private"] or 0, io))
        self.prev, self.t_prev = cur, now
        for k, i in (("cpu", 2), ("mem", 3), ("disk", 4)):
            vals = [r for r in rows if r[i]]
            vals.sort(key=lambda r: r[i], reverse=True)
            out[k] = [(r[0], r[1], r[i]) for r in vals[:TOP_N]]
        return out


_monitor = None


def monitor():
    global _monitor
    if _monitor is None:
        _monitor = Monitor()
    return _monitor
