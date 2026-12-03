"""Kopma kaydı (varsayılan kapalı, tercih `net_watch`): 10 sn'de bir router → modem → internet yoklanır; art arda iki kez
ulaşılamazsa kesinti başlar, ulaşılınca biter. Kayıt `%LOCALAPPDATA%\\mergen\\net-outages.json` (son 500). Ayar değiştirmez."""
import datetime
import os
import threading
import time

from .config import DATA_DIR, log_error, prefs, read_json, write_json

FILE = os.path.join(DATA_DIR, "net-outages.json")
EVERY = 10
_lock = threading.Lock()
_watch = None


def outages():
    return (read_json(FILE) or {}).get("outages", [])


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


class Tracker:
    """Saf durum makinesi: feed(internet var mı, nerede koptu, zaman) → biten kesinti ya da None."""

    def __init__(self):
        self.miss, self.first, self.where, self.open = 0, None, None, False

    def feed(self, ok, where, when):
        if ok:
            done = {"start": self.first, "end": when, "where": self.where} if self.open else None
            self.miss, self.first, self.where, self.open = 0, None, None, False
            return done
        self.miss += 1
        if self.miss == 1:
            self.first, self.where = when, where
        if self.miss >= 2:
            self.open = True
        return None


def probe():
    """→ (internet var mı, nerede koptu: link / router / modem / isp)."""
    from .collect import netinfo as N
    from .collect import netprobe as P
    from .collect.netdiag import PATH_CACHE, TARGETS
    if any(P.echo(t, 1500)["status"] == 0 for t in TARGETS) or any(P.tcp(t, 443, 2) is not None for t in TARGETS):
        return True, None
    a = N.primary(N.adapters())
    if not a or not a["gateway"] or not a["connected"]:
        return False, "link"
    mac = P.arp(a["gateway"])
    if not mac and P.echo(a["gateway"], 1000)["status"] != 0:
        return False, "router"
    modem = ((read_json(PATH_CACHE) or {}).get(mac) or {}).get("modem")
    if modem and P.echo(modem, 1500)["status"] != 0:
        return False, "modem"
    return False, "isp"


class Watch(threading.Thread):
    def __init__(self):
        super().__init__(name="mergen-netwatch", daemon=True)
        self._stop_ev = threading.Event()
        self.tracker = Tracker()

    def stop(self):
        self._stop_ev.set()

    def run(self):
        from .collect import wmi
        last = time.monotonic()
        with wmi.com_thread():
            while not self._stop_ev.wait(EVERY):
                if time.monotonic() - last > EVERY * 4:     # bilgisayar uyudu: aradaki süre kesinti sayılmaz
                    self.tracker = Tracker()
                last = time.monotonic()
                try:
                    done = self.tracker.feed(*probe(), _now())
                    if done:
                        with _lock:
                            write_json(FILE, {"outages": (outages() + [done])[-500:]})
                except Exception as e:
                    log_error(f"netwatch: {e!r}")
                last = time.monotonic()


def enabled():
    return bool(prefs.get("net_watch", False))


def set_enabled(on):
    prefs.set("net_watch", bool(on))
    start_if_enabled() if on else stop()


def start_if_enabled():
    global _watch
    if enabled() and _watch is None:
        _watch = Watch()
        _watch.start()


def stop():
    global _watch
    if _watch is not None:
        _watch.stop()
        _watch = None
