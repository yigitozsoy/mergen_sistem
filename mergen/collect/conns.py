"""Bağlantılar: hangi program internete / ağa bağlı, hangisi dışarıdan bağlantı bekliyor (netstat karşılığı).

IP'lerin adı yalnızca Windows'un DNS önbelleğinden bulunur; ağa hiçbir soru gitmez."""
import ipaddress
import os

import psutil

from ..config import log_error
from . import wmi

PORTS = {20: "FTP", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 67: "DHCP", 80: "HTTP", 110: "POP3", 123: "NTP",
         135: "RPC", 137: "NetBIOS", 138: "NetBIOS", 139: "NetBIOS", 143: "IMAP", 389: "LDAP", 443: "HTTPS", 445: "SMB",
         465: "SMTP", 587: "SMTP", 853: "DNS (TLS)", 993: "IMAP", 995: "POP3", 1433: "SQL Server", 1883: "MQTT", 1900: "SSDP",
         3306: "MySQL", 3389: "RDP", 5040: "Windows", 5228: "Google Push", 5353: "mDNS", 5355: "LLMNR", 5357: "WSD", 5432: "PostgreSQL",
         5900: "VNC", 6379: "Redis", 7680: "Windows Update", 8080: "HTTP", 8883: "MQTT", 27017: "MongoDB"}


def scope(ip):
    """"local" (bu bilgisayar) | "lan" (ev ağı) | "net" (internet) | "any" (bütün ağlar)."""
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return "net"
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    if a.is_unspecified:
        return "any"
    if a.is_loopback:
        return "local"
    if a.is_private or a.is_link_local or a.is_multicast or a in ipaddress.ip_network("100.64.0.0/10"):
        return "lan"
    return "net"


def dns_names():
    """{IP: ad} Windows DNS önbelleğinden (A / AAAA)."""
    out = {}
    for r in wmi.query("SELECT Entry, Data, Type FROM MSFT_DNSClientCache WHERE Type=1 OR Type=28", "root\\StandardCimv2", quiet=True):
        if r.get("Data") and r.get("Entry"):
            out.setdefault(r["Data"], r["Entry"])
    return out


def rows_from(conns, info, names):
    """Saf: psutil bağlantıları → satırlar. info: {pid: (ad, exe)}."""
    out, seen = [], set()
    for c in conns:
        if not c.laddr:
            continue
        udp = c.type == 2
        name, exe = info.get(c.pid or 0, ("System" if c.pid in (0, 4) else "?", ""))
        if c.raddr:
            kind, sc, port = "out", scope(c.raddr.ip), c.raddr.port
        elif udp or c.status == psutil.CONN_LISTEN:
            kind, sc, port = "listen", scope(c.laddr.ip), c.laddr.port
        else:
            continue
        key = (kind, c.pid, udp, sc, port, c.raddr.ip if c.raddr else "", c.laddr.port if c.raddr else 0)
        if key in seen:
            continue
        seen.add(key)
        out.append({"id": "|".join(map(str, key)), "kind": kind, "pid": c.pid or 0, "name": name, "exe": exe,
                    "proto": "UDP" if udp else "TCP", "port": port, "service": PORTS.get(port, ""), "scope": sc,
                    "remote": c.raddr.ip if c.raddr else "", "host": names.get(c.raddr.ip, "") if c.raddr else "",
                    "state": "" if udp else c.status, "local": c.laddr.port})
    return out


def collect():
    try:
        conns = psutil.net_connections(kind="inet")
    except (psutil.Error, OSError) as e:
        log_error(f"conns: {e!r}")
        return []
    info = {}
    for pid in {c.pid for c in conns if c.pid}:
        try:
            p = psutil.Process(pid)
            name = p.name()
        except psutil.Error:
            continue
        try:
            exe = p.exe()
        except (psutil.Error, OSError):
            exe = ""
        info[pid] = (name, exe if os.path.isabs(exe or "") else "")
    rows = rows_from(conns, info, dns_names())
    from . import signature
    for r in rows:
        s = signature.check(r["exe"]) if r["exe"] else {"status": "", "signer": ""}
        r["sig"], r["signer"] = s["status"], s["signer"]
    rows.sort(key=lambda r: (r["kind"] != "out", r["name"].lower()))
    return rows
