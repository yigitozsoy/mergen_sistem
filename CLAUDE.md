> **Ortak hafıza:** Çalışma tarzı, tasarım zevki ve iş akışı kuralları `C:\Users\yigit\Documents\bilig\AGENTS.md` dosyasında (tek kaynak, tüm hesaplar ve Gemini için).
> İşe başlarken onu ve `C:\Users\yigit\Documents\bilig\20 Projeler\Uygulamalar\mergen\DEVIR.md` dosyasını oku; kullanıcı "devret" deyince DEVIR.md'nin en üstüne kayıt ekle.
> Uygulamalar `C:\Users\yigit\OneDrive\Desktop\apps\<ad>` altında.

# mergen — Claude için proje notları ve yapım planı

Bu dosya hem proje belleği hem de **ilk yapım planı**. Repo şu an boş; yeni oturum bu planı izleyerek kurar.
Plan bittikçe bu dosyayı "plan" yerine "nasıl çalışıyor / bilinen tuzaklar" notlarına dönüştür (diğer tamga
uygulamalarının CLAUDE.md'leri gibi).

---

## 1. Proje nedir

**mergen**, tamga ailesinin **sistem bilgisi + donanım izleme + görev yöneticisi** uygulaması. Göktürkçe/eski Türkçe
"usta, keskin nişancı, bilge". Ad her yerde küçük harf: **mergen**.

Hedef: **her Windows 10/11 64-bit bilgisayarda** çalışan, dxdiag + Aygıt Yöneticisi + Programlar ve Özellikler +
Görev Yöneticisi + HWiNFO/LibreHardwareMonitor tarzı sensör ekranı + Chris Titus Tech WinUtil tarzı Windows
ince ayarlarını (telemetri, sağ tık menüsü, OneDrive, debloat) tek, sade, tamga görünümlü pencerede toplayan
çok detaylı bir araç. Üretici kontrol yazılımları (Clevo Control Center gibi) ek **cihaz modülleri** olarak gelir;
çekirdek uygulama hiçbir üreticiye bağımlı değildir.

Çıkış noktası: kullanıcının laptopu (Monster Abra A5 V17.2, Clevo tabanlı, i5-11400H, RTX 3050 Ti, BIOS 1.07.11)
fan/ısı ayarlarını Clevo "Control Center 3.0" ile yapıyor; mergen onun yerini de alabilmeli ama bu yalnızca bir modül.

### tamga ailesi
- Aile: **erk** (planlayıcı, `Desktop\erk`), **bediz** (Bambu yazıcı, `Desktop\bediz`, .NET), **kamug** (oynatıcı,
  `Desktop\kamug`), **yazıt** (not/çizim, `Desktop\yazıt`), **tamga** (başlatıcı, `Desktop\tamga`), **mergen** (bu repo).
- Çalışma tarzı, tasarım zevki ve iş akışı kuralları **kamug ile aynı**: `..\kamug\CLAUDE.md` bölüm 2'yi baştan sona oku.
  Özet: Türkçe yaz, makul varsayılanla ilerle; sade varsayılanlar, her şey açılıp kapatılabilir; **gri vurgu, AMOLED
  siyah, mor/eflatun yok**; önce gerçekten çalıştırıp doğrula; derleme/commit/push yalnızca istenince.
- Uygulamaların eski adları (gamma, alpha, beta, delta) hiçbir yerde görünmez.
- Logo: Göktürk **m** harfi 𐰢 (U+10C22), diğerleri gibi `packaging/make_logo.py` üretir (logo.png beyaz saydam,
  logo.ico açık gri kare + koyu harf; bediz/kamug'un make_logo.py'sini örnek al).
- Tema: `mergen/theme.py` = `..\yazıt\yazit\theme.py` / `..\tamga\tamga\palette.py` ile **birebir aynı** tema çeşitleri ve
  vurgular. Ortak ayarlar için `..\tamga\sync\tamga_sync.py`'nin kopyası `mergen/tamga_sync.py` (ortak anahtarlar:
  `theme`, `dark_variant`, `light_variant`, `accent`, `language`; tercihler `%LOCALAPPDATA%\mergen\preferences.json`).
- tamga başlatıcısına kart eklenecek: `..\tamga\tamga\apps.py` kataloğuna mergen girdisi (o repoda ayrı iş, yalnızca
  kullanıcı isteyince). mergen'in Inno **AppId**'si: `{98384CE8-F966-4B98-BEB8-3AFB0064834E}` (değiştirme).
- Kimlikler: paket `mergen/`, `mergen.exe`, kurulum `{autopf}\mergen` (kullanıcı başına, yönetici istemeyen Inno
  kurulumu; diğerleri gibi), veri `%LOCALAPPDATA%\mergen`, tek örnek `QLocalServer` adı `mergen-<kullanıcı>`,
  AppUserModelID `tamga.mergen`, çıktı `mergen-setup-<sürüm>.exe` + `mergen-portable-<sürüm>.zip`.
- Sürüm tek yerde: `mergen/__init__.py` → `__version__` — iki parçalı kısa biçim "ana.alt" (ör. 0.2, 1.1; 0.1.0 eskiydi). GitHub deposu: `yigitozsoy/mergen_sistem`
  önerisi — depo açmak / push kullanıcıya sorulur.

---

## 2. Teknoloji

- **Python 3.14 · PyQt6** (ailenin geri kalanıyla aynı). Python tam yolu:
  `%LOCALAPPDATA%\Python\pythoncore-3.14-64\python.exe` (çıplak `python` bu makinede bazen takılıyor).
- `psutil` (süreçler, CPU/RAM/disk/ağ sayaçları), `pywin32` (WMI/COM, servisler, kayıt defteri, PDH),
  canlı grafikler QPainter ile elle çizilir (`pages/performance.py` Graph; pyqtgraph denendi, gereksiz bulundu), `pynvml` (NVIDIA GPU, isteğe bağlı), `ctypes` (Win32, DXGI, SetupAPI).
- **Sensör yardımcısı** (sıcaklık, fan, voltaj, güç): **LibreHardwareMonitorLib** (.NET, MPL-2.0) üstüne küçük bir
  C# konsol uygulaması `sensors/mergen-sensors.exe`. Ana uygulama Python; yardımcıyı alt süreç olarak çalıştırır,
  adlandırılmış kanal (`\\.\pipe\mergen-sensors`) üzerinden saniyede bir JSON alır.
  - Neden ayrı süreç: LHM .NET; pythonnet paketlemeyi zorlaştırıyor ve sensör okuma **yönetici izni** ister.
    Ana pencere yöneticisiz kalır, yalnızca yardımcı yükseltilmiş çalışır.
  - UAC'ı her açılışta sormamak için: ilk kurulumda (kullanıcı onayıyla) "en yüksek ayrıcalıkla" çalışan bir
    Görev Zamanlayıcı görevi `mergen-sensors` oluşturulur; ana uygulama onu `schtasks /run` ile başlatır.
    Kullanıcı istemezse sensör sekmesi "yönetici izni gerekli — şimdi aç" düğmesiyle tek seferlik UAC ister.
  - Sürücü: LHM'nin yeni sürümleri çekirdek erişimi için **PawnIO** kullanır (eski WinRing0, Defender'da
    "savunmasız sürücü" olarak işaretleniyor — **WinRing0 kullanma**). PawnIO kurulu değilse kullanıcıya açıkla,
    onayla kur; kurulmazsa yalnızca WMI/ACPI + NVML ile gelebilen sensörler gösterilir.
  - .NET: yardımcıyı self-contained, tek dosya yayınla (kullanıcıda .NET runtime şartı olmasın). bediz'in
    `windows\build.ps1`'i dotnet publish örneği.
- Yönetici gerektiren tüm yazma işlemleri (fan, güç modu, sürücü/servis değişikliği, Windows ayarları) yardımcıdan
  geçer. Yardımcı yalnızca sensör okumadığı için adı **`mergen-helper`** olsun (exe, kanal `\\.\pipe\mergen-helper`,
  zamanlanmış görev); yukarıdaki "mergen-sensors" adları bununla değiştirilir. Yardımcı yalnızca bilinen, tipli komutlar
  kabul eder (rastgele komut/betik çalıştıran genel bir kapı açma); kanal yalnızca aynı kullanıcıya açık.

---

## 3. Arayüz

Çerçevesiz pencere + kamug/yazıt ile aynı başlık çubuğu. Solda dar dikey sekme çubuğu (simge + ad), sağda içerik.
Üstte arama kutusu: hangi sekmedeysen onu süzer (program adı, süreç, aygıt, sürücü). Varsayılan sade; ayrıntılı
sütunlar "•••" › Tercihler › Kişiselleştirme'den açılır.

### Sekme 1 — Sistem (dxdiag gibi, salt okunur)
Kart kart, her kartta "Kopyala" ve tümü için **Rapor dışa aktar** (TXT / HTML / JSON). Açılışta önbellekten hızlı
gösterir, arka planda (QThread) WMI'dan tazeler — WMI sorguları yavaş, arayüzü asla dondurma.
- **Genel:** bilgisayar adı, üretici/model (Win32_ComputerSystem), Windows sürümü + derleme + yükleme tarihi + son
  açılış, kullanıcı, dil/bölge, etkinleştirme durumu, Güvenli Önyükleme, TPM, BIOS/UEFI.
- **İşlemci:** ad, çekirdek/iş parçacığı, taban/en yüksek saat, önbellekler (L1/L2/L3), soket, mikrokod, sanallaştırma,
  komut setleri (AVX2, AVX-512…, `IsProcessorFeaturePresent` + cpuid).
- **Anakart + BIOS:** üretici, model, seri (gizlenebilir), BIOS sürümü/tarihi.
- **Bellek:** toplam/kullanılabilir, **her modül** (Win32_PhysicalMemory: yuva, boyut, hız, yapılandırılmış hız,
  üretici, parça no), kanal düzeni, boş yuvalar (Win32_PhysicalMemoryArray).
- **Ekran kartları:** her GPU (DXGI EnumAdapters1: ad, adanmış/paylaşılan bellek, LUID), sürücü sürümü/tarihi,
  **DirectX** özellik düzeyi, WDDM sürümü, DirectX 12 Ultimate / ray tracing desteği (D3D12 CheckFeatureSupport),
  NVIDIA ise NVML'den PCIe bağı, güç sınırı, VBIOS.
- **Ekranlar:** her monitör (EDID: WmiMonitorID / kayıt defteri), çözünürlük, yenileme hızı, HDR, ölçek, bağlı GPU.
- **Depolama:** fiziksel diskler (MSFT_PhysicalDisk: model, tür SSD/HDD/NVMe, veri yolu, boyut, sağlık),
  **SMART / NVMe sağlık** (sıcaklık, kalan ömür, çalışma saati — yardımcı üzerinden), bölümler ve birimler.
- **Ses, Ağ, USB, Bluetooth:** aygıtlar, MAC/IP (gizlenebilir), bağlantı hızı, Wi-Fi standardı.
- **Pil (varsa):** tasarım kapasitesi, tam şarj kapasitesi, **sağlık %**, çevrim sayısı, kimya, üretici
  (root\WMI BatteryStaticData / BatteryFullChargedCapacity / BatteryCycleCount; yedek: `powercfg /batteryreport`).

### Sekme 2 — Programlar ve sürücüler
Alt sekmeler (üstte çip çubuğu, erk'in ChipBar'ı gibi):
- **Programlar:** kayıt defteri Uninstall anahtarları (HKLM, HKLM WOW6432Node, HKCU) + Microsoft Store paketleri
  (Get-AppxPackage eşdeğeri, `winrt`/PowerShell). Sütunlar: ad, yayımcı, sürüm, kurulum tarihi, boyut, **kurulum
  klasörü**, kaldırma komutu. Sağ tık: klasörü aç, kaldır (Windows'un kendi kaldırıcısını çalıştırır), kayıt defterinde göster.
- **Başlangıç:** Run anahtarları, Başlangıç klasörleri, zamanlanmış görevler (oturum açılışında), servisler
  (otomatik). Aç/kapat = Görev Yöneticisi'nin kullandığı `StartupApproved` anahtarı (silmeden devre dışı bırakır).
- **Servisler:** ad, durum, başlangıç türü, exe yolu, açıklama; başlat/durdur yönetici ister.
- **Sürücüler:** Win32_PnPSignedDriver + SetupAPI: aygıt, sınıf, sağlayıcı, sürüm, tarih, **.inf ve .sys yolu**,
  imza; sorunlu aygıtlar (ConfigManagerErrorCode ≠ 0) en üstte kırmızı değil **gri vurgulu rozet**le.
- **Dosya yolları:** ortam değişkenleri, PATH girdileri (var olmayanlar işaretli), bilinen klasörler, büyük klasörler
  (isteğe bağlı disk kullanımı taraması, arka planda).

### Sekme 3 — Sensörler
- Ağaç/kart görünümü: donanım başına (CPU, GPU, anakart, diskler, pil) sıcaklık, fan devri / %, voltaj, güç (W),
  saat hızı, yük. Her değerde **anlık / en düşük / en yüksek / ortalama** (HWiNFO gibi), sıfırla düğmesi.
- Uyarılar (varsayılan kapalı): "CPU 95 °C'yi 30 sn aşarsa bildirim" — Windows bildirimi, AUMID `tamga.mergen`.
- Kayıt: CSV'ye günlük (varsayılan kapalı).

### Sekme 4 — Performans (Görev Yöneticisi'nin Performans sekmesi gibi)
- Solda küçük canlı mini grafikler: CPU, Bellek, her disk, her ağ bağdaştırıcısı, her GPU. Seçileni sağda büyük.
- CPU: toplam + **çekirdek başına** grafik, saat hızı, süreç/iş parçacığı/tanıtıcı sayısı, çalışma süresi.
- GPU: **tüm üreticiler** için "GPU Engine" / "GPU Adapter Memory" PDH sayaçları (3D, Copy, Video Decode/Encode
  motorları, adanmış/paylaşılan bellek) — Task Manager da bunu kullanır; NVIDIA'da ek olarak NVML (sıcaklık, güç, saat).
- Grafik geçmişi 60 sn varsayılan, 5/10 dk seçilebilir. QPainter, saniyede 1 güncelleme, gizli sekmede çizim yok.

### Sekme 5 — Görev yöneticisi
- Süreç listesi (psutil): ad, PID, CPU %, bellek, disk, ağ (ETW yoksa yalnızca disk G/Ç), GPU % (PDH, PID başına),
  **exe yolu**, komut satırı, kullanıcı, başlama zamanı, öncelik. Ağaç görünümü (üst süreç) aç/kapa.
- Sağ tık: sonlandır / süreç ağacını sonlandır (onay ister), öncelik, benzeşim, dosya konumunu aç, özellikler, çevrimiçi ara.
- Uygulamalar / arka plan süreçleri / Windows süreçleri grupları (Task Manager gibi).

### Sekme 6 — Cihaz (yalnızca desteklenen donanımda görünür)
Üretici modülleri `mergen/vendors/<üretici>.py`, ortak arayüz: `detect() -> bool`, `capabilities()`,
`read() -> dict`, `set_fan(...)`, `set_power_mode(...)`, `set_keyboard(...)`. Desteklenmeyen cihazda sekme hiç görünmez.

**İlk modül: Clevo (Monster, Tulpar ve diğer Clevo tabanlılar)** — bu makinede bulunanlar (2026-11-24):
- Control Center 3.0 bir MSIX paketi (`CLEVOCO.ControlCenter3.0` 7.68.1.0); yanında `CLEVOCO.LedKeyboardSetting`,
  `CLEVOCO.Flexikey`, `CLEVOCO.FnhotkeysandOSD`. Servis `CCDCHUService`
  (`C:\Windows\System32\DriverStore\FileRepository\acpibridge1.inf_amd64_*\DCHUService.exe`).
- Donanıma giden yol: **`InsydeDCHU.dll`** (aynı DriverStore klasöründe; Control Center kendi kopyasını da taşır) →
  **`AcpiBridge1.sys`** sürücüsü. DLL'nin dışa açtığı fonksiyonlar:
  `GetDCHU_Data_Integer`, `GetDCHU_Data_Buffer`, `SetDCHU_Data`, `ReadAppSettings`, `WriteAppSettings`.
- Algılama: Win32_ComputerSystem üretici "Notebook" / Clevo + `CCDCHUService` var + DriverStore'da `InsydeDCHU.dll`.
  DLL'yi **DriverStore'dan yükle**, kopyalama/paketleme (Clevo'nun dosyası, dağıtma).
- **Komut kodları belgesiz.** İmzalar ve kodlar (fan duty, fan modu otomatik/max/özel, güç modu Quiet/Power Saving/
  Entertainment/Performance, klavye rengi/parlaklık/uyku süresi, CPU/GPU sıcaklık ve fan RPM okuma) açık kaynak Clevo
  projelerinden araştırılıp doğrulanmalı; gerekirse Control Center'ın DLL çağrıları (API Monitor / x64dbg
  kesme noktası) izlenerek çıkarılır.
- **Güvenlik kuralı:** önce yalnızca `Get*` okuma çağrıları. Her `SetDCHU_Data` kodunu ilk kez denemeden önce
  kullanıcıya hangi kodu, ne değerle göndereceğini söyle ve **onay al**. Fan "özel" modunda bir güvenlik ağı olsun:
  CPU/GPU 90 °C'yi geçerse otomatik moda dön. Uygulama kapanırken/çökerken fan otomatik moda döndürülür.
- Control Center ile aynı anda fanı yönetme: ikisi birbirini ezer. Cihaz sekmesinde "Control Center açık" uyarısı.
- Kural motoru (varsayılan kapalı): "CPU > X °C → Performans modu + fan max; Y °C altına inince eski moda dön",
  "fişten çekilince Güç Tasarrufu".
- Sonraki aday modüller (araştırıp ekle, yalnızca istenince): Lenovo Legion (WMI), ASUS (ATKACPI/WMI),
  MSI (EC/WMI), Dell (dell-smm / WMI), HP Omen (WMI).

Genel (üreticiden bağımsız) ayarlar da bu sekmede: **Windows güç planı / güç modu** (powercfg, `PowerSetActiveOverlayScheme`),
ekran parlaklığı (WmiMonitorBrightnessMethods).

### Sekme 7 — Windows ayarları (Chris Titus Tech WinUtil entegrasyonu)
Kullanıcı Chris Titus Tech'in **WinUtil** debloater'ının (github.com/ChrisTitusTech/winutil, **MIT lisanslı**) tüm
işlevlerinin mergen'de olmasını istiyor (2026-11-24): telemetri kapatma, sağ tık menüsü, OneDrive'ı kaldırma, gereksiz
uygulamaları silme vb.

**Nasıl entegre edilir (kural):**
- WinUtil'i **asla** `irm christitus.com/win | iex` ile çalıştırma ve çalışma anında internetten betik indirme.
  Belirli bir sürüm etiketini (release tag) seç, deposundaki **`config/*.json`** dosyalarını (tweaks.json,
  applications.json, feature.json, preset.json, dns.json…) `mergen/winutil/data/` altına **kopyala**, sürümü ve
  commit'i `mergen/winutil/VERSION` dosyasına yaz, MIT lisans metnini `mergen/winutil/LICENSE-winutil` olarak koy ve
  Hakkında penceresinde "Windows ayarları Chris Titus Tech WinUtil'den uyarlandı (MIT)" diye atıf ver.
  Güncelleme = yeni etiketin JSON'larını elle alıp farkı gözden geçirmek (bir betik `tools/update_winutil.py` yardım eder).
- O JSON'larda her ayar zaten yapısal: `registry` (Path, Name, Type, **Value**, **OriginalValue**), `service`
  (Name, StartupType, OriginalType), `ScheduledTask` (State, OriginalState), `appx`, `InvokeScript` / `UndoScript`
  (PowerShell). mergen bunları **kendi Python motoruyla** uygular (`mergen/winutil/engine.py`):
  kayıt defteri `winreg`, servisler `sc`/pywin32, görevler `schtasks`, appx PowerShell. Yalnızca `InvokeScript`
  içeren ayarlarda PowerShell betiği çalışır; bu betikler ekranda gösterilir, gözden geçirilmeden uygulanmaz.
- **Her uygulama geri alınabilir:** uygulamadan önce o anki gerçek değerler okunup
  `%LOCALAPPDATA%\mergen\tweaks-undo.json`'a yazılır (JSON'daki OriginalValue'ya güvenme; makinedeki gerçek değer esas).
  İlk ayar uygulanmadan önce (kullanıcı onayıyla) **sistem geri yükleme noktası** oluştur (`Checkpoint-Computer`
  eşdeğeri). "Geri al" düğmesi tek tek ya da hepsi.
- Önizleme: "Uygula"ya basınca ne değişecek tam liste (kayıt defteri yolu: eski → yeni, servis, görev, betik) gösterilir,
  sonra onay. Yönetici isteyen değişiklikler yükseltilmiş yardımcıdan geçer (bkz. bölüm 2; yardımcının adı bu yüzden
  genel: `mergen-helper`, sensör okuma + sistem yazma).

**Alt sekmeler** (WinUtil'in sekmelerine karşılık, mergen görünümünde):
- **Önerilen / Gelişmiş ayarlar (Tweaks):** telemetri ve veri toplama, Etkinlik Geçmişi, konum izleme, Copilot / Recall,
  Bing araması, Wi-Fi Sense, hazırda bekletme, servisleri elle başlata alma, Edge/Store önerileri, reklam kimliği, vb.
  WinUtil'in "Standard / Minimal" ön ayarları (preset.json) tek tıkla seçilebilir. "Gelişmiş — dikkat" grubu ayrı
  ve varsayılan kapalı.
- **Tercihler (anlık açma/kapama anahtarları):** koyu tema, klasik sağ tık menüsü (Windows 11), dosya uzantılarını
  göster, gizli dosyalar, Bing arama, Num Lock açılışta, yapışkan tuşlar, görev çubuğu ayarları, fare hızlandırma vb.
- **Sağ tık menüsü (mergen'in kendi eklentisi, WinUtil'de tam yok):**
  Windows 11 klasik/yeni menü anahtarı (`HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32`
  boş varsayılan değer) + **menü düzenleyici**: `HKCR\*\shell`, `Directory\shell`, `Directory\Background\shell`,
  `Drive\shell`, `shellex\ContextMenuHandlers` ve Windows 11 paketli menü öğeleri listelenir; her öğe kapatılabilir
  (silmeden: `LegacyDisable` değeri ya da `Shell Extensions\Blocked` anahtarı), geri açılabilir. Explorer'ı yeniden
  başlat düğmesi.
- **Uygulamalar:** WinUtil'in applications.json listesiyle **winget** üzerinden toplu kurulum/güncelleme (seçilenleri
  kur) + yerleşik Store uygulamalarını kaldırma (debloat). Kaldırılacaklar listesi önizlenir; Store, Fotoğraflar,
  Hesap Makinesi gibi temel uygulamalar varsayılan seçili değil.
- **OneDrive:** iki ayrı işlem, ikisi de ayrı onaylı:
  1. **Klasörleri OneDrive'dan geri al** (Known Folder Move'u geri çevir): `HKCU\...\Explorer\User Shell Folders`
     ve `Shell Folders` içindeki Masaüstü/Belgeler/Resimler… yolları `%USERPROFILE%\OneDrive\...` yerine
     `%USERPROFILE%\...` olur, **dosyalar taşınır** (kopyala → doğrula → sonra eskisini kaldır; asla önce silme).
  2. **OneDrive'ı tamamen kaldır** (WinUtil'in RemoveOnedrive ayarı): yalnızca 1. adım bittikten ve dosyaların
     yerel kopyası doğrulandıktan sonra izin verilir; "çevrimiçi yalnız" (Files On-Demand, yerelde olmayan) dosya
     varsa işlem durur ve listeler.
  ⚠ **Bu makinede kullanıcının tüm projeleri `C:\Users\yigit\OneDrive\Desktop\` altında** (mergen dahil, tamga
  ailesi, yigitozsoy.net). Taşıma; repoların CLAUDE.md'lerindeki mutlak yolları, Claude Code proje bellek
  klasörlerini (yol adından türetiliyor), kısayolları ve kurulu uygulamaların tercihlerindeki yolları kırar.
  Bu makinede uygulamadan önce kullanıcıyla ayrıca konuş; mergen geliştirilirken bu işlemi **gerçek sistemde test
  etme** (yalnızca sahte kayıt defteri/klasörle birim testi ya da sanal makine).
- **Windows Update:** WinUtil'in Varsayılan / Yalnızca güvenlik / Kapalı seçenekleri (kapalı = kırmızı değil, açık
  uyarılı gri rozet).
- **Özellikler ve düzeltmeler (feature.json):** .NET 3.5, Hyper-V, WSL, Sandbox açma; Windows Update sıfırlama,
  ağ sıfırlama, `sfc /scannow` + `DISM /RestoreHealth` çalıştırma (çıktı canlı gösterilir).
- **DNS:** WinUtil'in dns.json listesi (Cloudflare, Google, Quad9…) ile bağdaştırıcı başına DNS seçimi.

Bu sekmedeki hiçbir işlem varsayılan olarak seçili gelmez; mergen yalnızca bilgi gösteren bir araç olarak açılır.

---

### Cihazlar sekmesi — 3B masa (KALDIRILDI 2026-12-04)
2026-11-24'te QPainter'lı kendi 3B motoruyla masa (`desk3d/`, `widgets/scene3d.py`) ve Güç › "Dizüstünün içi"
(`widgets/laptop3d.py`) yapıldı; kullanıcı beğenmedi, ikisi de silindi. Cihazlar 2026-12-22'den beri düz satır listesi (şema da kaldırıldı). **3B görsel
önerme / geri getirme.** bediz okuyucu, elle ekleme (`desk_items`) ve gizleme (`desk_hidden`) kaldı; `desk_view`,
`desk_styles`, `desk_slots`, `desk_pc`, `desk_show`, `dev_inside*` tercihleri artık okunmuyor.

### Sıradaki plan — kullanım kolaylığı ve eksikler (2026-12-04; A + B + C + D + G yapıldı, E / F öneri)
Kullanıcı: 3B görsellerden (Cihazlar 3B masa, Güç › Dizüstünün içi) vazgeçti, "sevmedim"; Sistem sekmesi "aşağı in
in bitmiyor"; düğme köşeleri uyumlu olsun; IT çalışanı ve ev kullanıcısı için eksikleri düşün.
Bugünkü durum (ekran görüntüleriyle): 14 sekme (sol çubuk taşıyor, kaydırılıyor), CLI 40+ komut, MCP 49 araç
(readOnly / destructive işaretli), uygulama içi konsol yok, kurulumda PATH'e eklenmiyor.

**A. ✅ Görsel düzen (tek tip ölçüler, `theme.py` sabitleri):** tüm düğme / çip / rozet / arama / tek satır girişler
tam yuvarlak (yükseklik/2; çip ve küçük düğme 32, birincil 36); kart, menü, açılır panel 12; tablo satırı, ipucu 6;
onay kutusu 6 + tik simgesi (şu an işaretli kutu düz gri kare). Kod içindeki `setStyleSheet` köşe değerleri
(desk.py, performance.py, kblight.py) temaya taşınır. Şu an: düğme 16 (yüksekliğe göre yarım yuvarlak), Pill 18,
Chip 8, Badge 8, giriş 8, kart 12, gezinme 10.
**B. ✅ 3B'yi kaldır:** `desk3d/`, `widgets/scene3d.py`, `widgets/laptop3d.py` silinir; Cihazlar yalnızca şema (biçim
menüsü `desk3d.models.STYLES`'a bağlı — sadeleşir); Güç sekmesi fan / sıcaklık kartlarıyla başlar. Testler ayıklanır.
**C. ✅ Sistem sekmesi:** üstte tek ekranlık **Özet** (model, işlemci, bellek, ekran kartı, disk boş alanı, Windows,
pil sağlığı, çalışma süresi, garanti / destek bağlantısı); kartlar varsayılan **kapalı** (başlık + 2–3 ana satır,
"Tüm ayrıntılar" ile açılır), solda bölüm atlama listesi.
**D. ✅ (2026-12-07) Sekmeleri grupla (14 → 5):** Genel bakış (yeni ana sayfa: puan, kritik bulgular, hızlı işlemler) ·
Donanım (Sistem, Aygıtlar, Cihazlar, Sensörler, Güç) · İzleme (Performans, Görevler) · Sorun çözme (Teşhis, Çözüm,
İnternet, Sağlık) · Bakım (Programlar, Temizlik, Windows ayarları). Alt sayfalar üstte çip. **Ctrl+K komut paleti**:
tüm sekme / eylem / ayarda arar ("yazıcı", "wifi şifresi"). Basit / Uzman görünümü.
**E. Ev kullanıcısı için eksikler:** kayıtlı Wi-Fi şifrelerini göster (onaylı), tek tık bakım (önce / sonra),
pil raporu (`powercfg /batteryreport`), büyük dosya bulucu, "yeni bilgisayara taşı" (winget export + Wi-Fi profilleri +
mergen ayarları → içe aktar), basit yedek (klasörleri harici diske, zamanlanmış robocopy), Hızlı Yardım (Quick Assist)
başlatıcısı, disk dolu / SMART / pil düşüşü bildirimleri.
**F. IT çalışanı için eksikler:** envanter / varlık raporu (seri, model, MAC, lisans, garanti, yazılımlar; CSV / HTML;
`inventory` CLI ile çok makineden toplanır), **destek paketi** (rapor + check-up + günlükler tek zip, kişisel bilgiler
çıkarılmış), etki alanı / Entra / Intune durumu (`dsregcmd /status`), gpresult özeti, yerel kullanıcı / gruplar,
BitLocker kurtarma anahtarı yedeklendi mi, eşlenmiş sürücüler, proxy / VPN, sertifika süreleri, saat eşitleme (w32tm),
hosts dosyası, ağ araçları (ping, tracert, kapı denetimi, DNS sorgusu, Wake-on-LAN), Windows araçları ızgarası
(devmgmt, services, eventvwr, compmgmt, gpedit, regedit, msinfo32).
**G. ✅ (2026-12-07) Konsol / CLI / MCP:** uygulama içi konsol çekmecesi (Ctrl+`, mergen komutları + otomatik tamamlama; her arayüz
eyleminde "CLI karşılığını kopyala"); kurulumda `mergen` komutu PATH'e (konsol alt sistemli küçük `mergen-cli.exe`,
borulamada çıktı düzgün); Ayarlar'da "Claude'a MCP olarak ekle" (onaylı, kurulu exe'yi `--mcp` ile yazar; `.mcp.json`
şu an geliştirme Python'unu gösteriyor); yeni komutlar `inventory`, `support-bundle`, `watch` (JSON akışı); MCP
prompt'ları ("check-up yap ve açıkla").
Önerilen sıra: A + B + C (görünür, küçük risk) → D → G → E / F seçilerek.
**H. Güvenlik (2026-12-07; ağ / IP güvenliği ✅, güvenlik karnesi + tek Güvenlik sayfası ✅, parola denetimi öneri):** önce **ağ / IP güvenliği** (parolasız okunabilenler): router'ın UPnP ile açtığı
port yönlendirmeleri (`GetGenericPortMappingEntry`), bu bilgisayarın dinleyen kapıları ve güvenlik duvarı durumu, DNS
ele geçirme denetimi (router DNS cevabı ↔ 1.1.1.1), dış IP kara listede mi (DNSBL, onaylı), Wi-Fi güvenliği (açık /
WEP / TKIP / WPS), modem arayüzü düz HTTP mi, CGNAT. Sonra küçük **parola sızıntı denetimi**: HIBP Pwned Passwords
k-anonimlik (SHA-1'in yalnızca ilk 5 karakteri gider, parola kaydedilmez, onaylı); e-posta sızıntı araması HIBP'de
ücretli API anahtarı ister → yalnızca haveibeenpwned.com'u açan bağlantı.

## 4. Klasör yapısı (hedef)
```
main.py                   kaynaktan başlatıcı (python main.py [--tray])
mergen/
  __init__.py             __version__, REPO
  app.py                  tek örnek (QLocalServer), dil, excepthook → %LOCALAPPDATA%\mergen\error.log
  config.py               yollar, Prefs (preferences.json)
  theme.py                yazıt/tamga ile birebir aynı tema çeşitleri + vurgular
  tamga_sync.py           ..\tamga\sync\tamga_sync.py kopyası (elle düzenleme; ana kopya tamga'da)
  i18n.py + locales/tr.json, en.json   (Türkçe varsayılan)
  window.py               çerçevesiz ana pencere, başlık çubuğu, sol sekme çubuğu, arama
  pages/                  system.py, programs.py, sensors.py, performance.py, processes.py, device.py, tweaks.py
  winutil/                data/*.json (WinUtil sürüm kopyası), VERSION, LICENSE-winutil, engine.py (uygula /
                          önizle / geri al), contextmenu.py (sağ tık düzenleyici), onedrive.py, winget.py
  collect/                saf veri toplama (arayüzsüz, test edilebilir):
                          wmi.py, dxgi.py, registry.py, appx.py, drivers.py, startup.py, services.py,
                          pdh.py (performans sayaçları), procs.py, battery.py, edid.py, power.py (güç planı / modu /
                          parlaklık), report.py (dışa aktarım)
  helper_client.py        yardımcıyı başlatır (görev / yükseltilmemiş / tek seferlik UAC), kanaldan okur, yeniden dener
  sensor_service.py       min/maks/ort, sıcaklık uyarısı, CSV günlüğü (sekme kapalıyken de, açıksa)
  vendors/                base.py, clevo.py
  widgets/                grafik, kart, rozet, tablo modeli (QAbstractTableModel — büyük listeler için şart)
helper/                   C# mergen-helper (MergenHelper.csproj, Program.cs; LibreHardwareMonitorLib 0.9.6, MPL-2.0)
packaging/                build.ps1, mergen.spec (PyInstaller), installer.iss, make_logo.py, make_meta.py
tests/                    smoke_test.py (offscreen, geçici LOCALAPPDATA, ağ yok, gerçek fan/güç yazımı ASLA yok)
```

---

## 5. Yapım sırası (aşamalar)

Her aşama sonunda: `python tests/smoke_test.py` + `python -m pyflakes mergen tests` temiz, uygulamayı gerçekten
çalıştırıp ekran görüntüsüyle doğrula. Derleme yalnızca kullanıcı "derle" deyince.

1. ✅ (2026-11-24) **İskelet:** klasör yapısı, main.py, app.py (tek örnek), theme + tamga_sync, çerçevesiz pencere, boş 6 sekme,
   logo (Göktürk 𐰢), i18n, smoke test altyapısı. `git init`, .gitignore (build/, __pycache__/, *.log).
2. ✅ (2026-11-24) **Sistem sekmesi** (yönetici gerekmez): collect/wmi, dxgi, edid, battery + kartlar + rapor dışa aktarım.
   Bu makinede ve mümkünse bir masaüstü/AMD makinede doğrula (değer yoksa "—", asla çökme).
3. ✅ (2026-11-24) **Görev yöneticisi + Performans** (psutil + PDH): süreç tablosu (model/view, 300+ süreçte akıcı), grafikler.
4. ✅ (2026-11-24) **Programlar ve sürücüler:** programlar, başlangıç, servisler, sürücüler, dosya yolları.
5. ✅ (2026-11-24; yükseltilmiş yol + görev kullanıcı UAC onayıyla denenecek) **Sensör yardımcısı:** C# LHM yardımcısı, kanal protokolü, zamanlanmış görev ile yükseltme, PawnIO kontrolü,
   Sensörler sekmesi, min/max/ort.
6. ◐ (2026-11-24 okuma + güç modu + klavye ışığı yazma bitti; fan güç artışı ve en yüksek kip 2026-11-24 kullanıcı onayıyla doğrulandı; 90 °C güvenlik ağı yalnızca sahte veriyle test edildi; 2026-11-28 kural motoru + yazılım fan eğrisi eklendi, ikisi de gerçek donanımda henüz çalıştırılmadı) **Cihaz sekmesi / Clevo modülü:** önce okuma; sonra kullanıcı onayıyla adım adım yazma (güç modu → klavye ışığı
   → fan). Güvenlik ağı ve kural motoru en son.
7. ◐ (2026-11-24 WinUtil 26.11.13: motor, Ayarlar/Tercihler/Sağ tık menüsü/Uygulamalar/Yerleşik/Güncellemeler/Özellikler/DNS bitti; 2026-11-28 OneDrive akışı eklendi — yalnızca sahte kayıt kökü / geçici klasörle test edildi, gerçek sistemde ASLA denenmedi) **Windows ayarları (WinUtil):** JSON'ları kopyala + lisans/atıf, motor (önizleme, geri alma kaydı, geri yükleme
   noktası), önce Tercihler anahtarları ve sağ tık menüsü, sonra Tweaks/ön ayarlar, Uygulamalar (winget), DNS,
   özellikler/düzeltmeler, en son OneDrive. Testler sahte kayıt defteri kökü (`HKCU\Software\mergen-test\...`'e
   yönlendirilmiş motor) ile; gerçek sistem ayarı testte asla değişmez.
8. ✅ (2026-11-24, 0.2) **Paketleme:** PyInstaller + Inno (yardımcı exe dahil), `mergen.exe --selfcheck`, taşınabilir zip; tamga
   kataloğuna ekleme (tamga reposunda, kullanıcı isteyince). Spec'te QtMultimedia dışlanmamalı (ses / kamera denemesi).
9. ✅ (2026-11-24) ~~**Cihazlar 3B masa**~~ — 2026-12-04 kaldırıldı (bediz okuyucu ve elle ekleme kaldı).
10. ✅ (2026-12-01, 1.0) **Teşhis (IT aracı):** check-up, güvenlik / madenci taraması, kaynak tüketenler, yükseltme danışmanı, winget hızlı kurulum, 11 yeni CLI komutu + 14 MCP aracı. Defender taraması, winget kurulumu ve CLI temizliği gerçek sistemde yalnızca önizlemeyle (--yes'siz) denendi.
11. ✅ (2026-12-03) **İnternet:** durum zinciri + neden kopuk, bağlantı bilgileri, modem / router, çevredeki Wi-Fi, ağdaki cihazlar, kopma geçmişi; `net` CLI + 3 MCP aracı. Hız ölçümü, dış IP, Düzelt işlemleri ve `netwatch` gerçek kopmada denenmedi; kopuk durumlar sahte veriyle sınandı.
12. ✅ (2026-12-03) **Çözüm:** ne çalışmıyor, ne değişti, yedek, hesaplar ve erişim, bağlantılar, kilitli dosya, hata kodu, donanım denemesi; 8 CLI komutu + 8 MCP aracı. Yazdırma kuyruğu temizleme ve program kapatma gerçekte denenmedi.

## 6. Dikkat
- Uygulama **her Windows'ta** çalışmalı: hiçbir alan belirli bir donanımı varsaymaz; sorgu başarısızsa "—" ve
  error.log'a not. Masaüstü (pilsiz), AMD, çift GPU, sanal makine durumlarını düşün.
- Seri numarası, MAC, IP, ürün anahtarı gibi kişisel/kimlik bilgileri varsayılan **gizli** (tıklayınca görünür) ve
  rapor dışa aktarımında "kişisel bilgileri çıkar" seçeneği varsayılan açık. Hiçbir veri ağa gönderilmez.
- WMI ve PDH çağrıları arayüz iş parçacığında yapılmaz. COM her iş parçacığında `CoInitialize` ister.
- Sistemi değiştiren her işlem (süreç sonlandırma, servis, başlangıç, kaldırma, fan, güç modu) onay ister ve geri
  alınabilir olanlar geri alınabilir olmalı.

## 7. Bilinen tuzaklar (yapım sırasında öğrenilenler)
- **WQL LIKE'ta ters bölü kullanma:** `DeviceID LIKE 'PCI\%'` 0 satır döner; `LIKE 'PCI%'` yaz.
- `MSFT_Partition` ve `MSFT_StorageReliabilityCounter` (SMART) yönetici ister → bölümler `Win32_LogicalDiskToPartition`
  ile, SMART yardımcıdan (5. aşama).
- pywin32 COM nesneleri `CoUninitialize`'dan önce bırakılmalı (`collect/wmi.py` `_run` ayrı işlevde bu yüzden);
  gömülü COM özellikleri (ör. `SupportedDisplayFeatures`) satıra taşınmaz.
- D3D12 aygıtı oluşturmak Optimus'ta harici GPU'yu kısa süre uyandırır; Sistem verisi önbelleğe alınır
  (`cache/system.json`), yalnızca sekme açılışında / Yenile'de tazelenir.
- D3D12 ışın izleme seviyesi 12 = 1.2 (Agility); enum'u sabit tabloyla değil `1.{v-10}` ile çöz.
- Kişisel satırlar: `s: True` ekranda gizli + raporda çıkarılır; `s: "r"` (bilgisayar/kullanıcı adı) ekranda görünür,
  yalnızca "kişisel bilgileri çıkar" açık raporda çıkarılır.
- Windows'ta Python ile dosya yamalarken `newline=""` kullan; aksi halde LF dosyalar CRLF'ye döner.
- **psutil süreç başına yavaş:** 300 süreçte `process_iter` + cpu/bellek/io 1,2 sn sürüyor. Sayılar
  `collect/ntproc.py` (tek `NtQuerySystemInformation(SystemProcessInformation)`, ~5 ms) ile; psutil yalnızca exe yolu /
  komut satırı / kullanıcı için, süreç başına bir kez ve tur başına 0,25 sn bütçeyle.
- **NVML'i saniyede bir sorgulama:** Optimus'ta harici GPU'yu uyanık tutar. Performans/Görev yöneticisi GPU verisi
  yalnızca PDH "GPU Engine" sayaçlarından; `dxgi.adapters(features=False)` D3D12 aygıtı oluşturmaz.
- PDH GPU motor türleri boşluksuz gelir (`VideoDecode`, `VideoEncode`, `OFA_0`, `LegacyOverlay`…); gösterirken
  `ENGINE_LABEL` ile çevir, ilk dört motoru `GPU_ENGINE_ORDER`'a göre seç.
- Stil sayfasında `QTreeView::item` kuralı varsa modelin BackgroundRole'ü yok sayılır → yoğunluk rengi
  `HeatDelegate` ile elle boyanır.
- Gri vurgu (#c4c4c4) açık temada grafik çizgisi olarak görünmez → `line_color()` karşıtlık düşükse text2 kullanır.
- Ortak örnekleyici `monitor.py`: tek iş parçacığı; Performans geçmişi sekme gizliyken de birikir (Görev Yöneticisi
  gibi), süreç listesi yalnızca Görevler sekmesi görünürken toplanır. Uygulama kapanırken `monitor().stop()`.
- **Win32_SystemDriver 7+ sn sürüyor:** sürücülerin .sys yolu `Services\<ad>\ImagePath`'ten (kayıt defteri), .inf'in
  DriverStore klasörü `HKLM\SYSTEM\DriverDatabase\DriverInfFiles\oemNN.inf`'ten. ImagePath önekleri (`\SystemRoot\`,
  `\??\`, `system32\`) `services.service_exe` ile çözülür.
- **Store paketleri:** Get-AppxPackage (~3 sn) yerine `HKCU\...\AppModel\Repository\Packages` okunur; "ms-resource:"
  adları `SHLoadIndirectString("@{TamAd?ms-resource://Ad/Resources/X}")` ile. Çözülemezse dönen değer "@{" ile başlar →
  başarısız say. `C:\Windows\SystemApps` paketleri (Windows bileşeni) listelenmez.
- **Başlangıç aç/kapat** Görev Yöneticisi'nin `StartupApproved` biçimiyle (02… etkin, 03+FILETIME devre dışı), girdi
  silinmez. HKCU doğrudan yazılır; HKLM, zamanlanmış görevler ve servis başlat/durdur şimdilik `actions.run_elevated`
  ile tek seferlik UAC (yalnızca reg.exe / schtasks / Start|Stop|Restart-Service) — 5. aşamada mergen-helper'a taşınacak.
- `widgets/table.py` (DataTable): tüm listeler için ortak model/proksi/görünüm; `Col(stretch=True)` kalan boşluğu
  doldurur ama tanımlı genişliğin altına inmez (QHeaderView Stretch çok sütunda sütunu eziyordu); `badge` bool ya da
  satır işlevi (gri hap).
- "Kayıt defterinde göster": regedit'in kendi `LastKey` değerine yazılır (kök adı dile göre "Bilgisayar"/"Computer",
  var olan değerden alınır) + `regedit /m`.
- **mergen-helper** (`helper/`): `dotnet publish -c Release -r win-x64 --self-contained -p:PublishSingleFile=true
  -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -o publish` → tek dosya ~40 MB.
  Kanal `\.\pipe\mergen-helper-<kullanıcı>`, DACL yalnızca kullanıcı SID + SYSTEM; satır başına JSON; komutlar
  yalnızca info / subscribe / unsubscribe / snapshot / bye / quit (yazma komutu YOK — 6. aşamada tipli eklenecek).
  İstemci yokken 60 sn, son istemciden 15 sn sonra kendiliğinden kapanır. Günlük `%LOCALAPPDATA%\mergen\helper.log`.
- LHM 0.9.6 PawnIO kullanır (WinRing0 yok). `PawnIo.IsInstalled`/`Version` statik, `IsLoaded` örnek özelliği.
  PawnIO yokken (ve yönetici değilken) işlemci sıcaklığı null, işlemci gücü/voltajı **0** döner → arayüz bunları gizler.
  Yönetici olmadan da NVIDIA/Intel GPU, bellek, pil okunur; diskler (SMART) ve anakart yönetici ister.
- **Zamanlanmış görev güvenliği:** görev, kullanıcının yazabildiği bir exe'yi en yüksek ayrıcalıkla çalıştırırsa UAC
  atlatma kapısı olur. Bu yüzden görev oluşturulurken (tek UAC) yardımcı `%ProgramFiles%\mergen-helper\`'a kopyalanır,
  görev oradan çalışır; görev XML'inin güvenlik tanımlayıcısı kullanıcıya yalnızca okuma+çalıştırma verir. Yardımcı
  sürümü değişince görev yeniden oluşturulmalı (Görünüm › görevi kaldır → yeniden "Her seferinde sorma").
- İstemci kanalı PeekNamedPipe ile yoklar: eşzamanlı tanıtıcıda bekleyen ReadFile aynı tanıtıcıdaki WriteFile'ı kilitler.
- GPU sensörlerini okumak (NVAPI/NVML) Optimus'ta harici GPU'yu uyanık tutar; sensörler yalnızca sekme görünürken
  (ya da uyarı/CSV açıkken) okunur, "Okunacak donanımlar" menüsünden ekran kartları kapatılabilir.
- **InsydeDCHU.dll arabellek taşması:** `GetDCHU_Data_Buffer` "256 bayt" arabelleğe **257 bayt** yazıyor (nöbetçi
  baytla ölçüldü). 256'lık ctypes arabelleği Python yığınını bozuyor → rastgele segfault (çıktı yönlendirilince
  görünür oldu). `vendors/clevo.py` 1024 baytlık arabellek kullanır; yeni bir DCHU çağrısında da büyük arabellek ver.
- Clevo okumaları (`GetDCHU_Data_Buffer` 12/13, `ReadAppSettings`) **yönetici istemez**; bir okuma turu ~60 ms.
  Bu makinede: buffer 13 [12] = 2 fan, [15] = klavye türü 6; ReadAppSettings(1,1,1) = güç modu (2 = Performans),
  (4,5,1) = fan modu (0 = otomatik), (4,7,1) = fan ofseti. DLL yalnızca CCDCHUService'in ImagePath klasöründen
  yüklenir (DriverStore'da eski kopyalar da var). `clevo.py`'de SetDCHU_Data / WriteAppSettings hiç bağlanmaz;
  smoke test bunu denetler.
- Control Center 3.0 süreci `ControlCenter30.exe` (MSIX, WindowsApps). `FnKey.exe` ve `DCHUService.exe` her zaman
  çalışır — "Control Center açık" uyarısı bunlara bakmaz.
- Cihaz sekmesi artık her bilgisayarda görünür (Windows güç planı / güç modu / parlaklık genel); üretici kartı
  yalnızca `vendors.detect_any()` bir modül döndürürse. Güç modu (overlay) yalnızca Dengeli planda seçilebilir;
  plan ve mod değişikliği onay ister, parlaklık kaydırıcısı (Windows'unki gibi) istemez.
- **Clevo güç modu yazma** (2026-11-24 kullanıcı onayıyla doğrulandı, 2 → 3 → 2): OutLog günlüğüne kaynak
  `PowerBIOSServer_Out` ile `clevocc30^101^<mod>` olayı yazılır (`win32evtlog.ReportEvent`, yönetici istemez).
  FnKey.exe olayı alır, BIOS'a `WMI_Write cmd=121 SubCMD=25 SetData=<mod>` yazar, fan tablosu / yenileme hızını
  ayarlar; ~1 sn sonra ReadAppSettings(1,1,1) yeni değeri döner. FnKey'in yaptıklarını görmek için OutLog'u oku
  (`Get-WinEvent -LogName OutLog -MaxEvents 15`). Smoke test `set_power_mode`'u yalnızca geçersiz değerle çağırır.
- **Parlaklık:** pywin32'de `m.WmiSetBrightness(0, p)` (konumsal) "Invalid parameter" verir; `Methods_("WmiSetBrightness")
  .InParameters.SpawnInstance_()` + `Timeout`/`Brightness` + `ExecMethod_` ile çağır (`power.set_brightness`).
- **Depolama yuvaları** SMBIOS ham tablosundan (`GetSystemFirmwareTable('RSMB')`, tip 9 yuva, tip 8 bağlantı noktası).
  Boş yuvanın PCIe kök portunu BIOS kapatır → Aygıt Yöneticisi'nde hiç görünmez; kök portlarda bağ hızı özelliği yok,
  nesil dolu yuvada NVMe denetleyicisinin `max_link_speed`'inden, boş yonga seti yuvasında (aygıt 27–29) PCH'den tahmin.
- **USB ayrıntıları** (`collect/usbinfo.py`): hub arabirimine IOCTL (CONNECTION_INFORMATION_EX / _EX_V2 / PORT_CONNECTOR
  _PROPERTIES / GET_DESCRIPTOR); eski IOCTL SuperSpeed aygıtı High Speed bildirir → V2 bayrakları (1 = SuperSpeed,
  4 = SuperSpeed+). Hub tanıtıcısı GENERIC_WRITE + FILE_SHARE_WRITE ile açılır, yönetici istemez.
- **Satın alma tarihi** hiçbir yerde okunamaz; anakart değişince BIOS tarihi/seri yeni kartındır. İpuçları: ekran
  panelinin EDID üretim yılı/haftası, SSD çalışma saati (SMART, yönetici).
- **Clevo EC sıcaklıkları:** yardımcı yönetici değilken / PawnIO yokken CPU sıcaklığı gelmez; `vendor.sensors()`
  Clevo EC'den (CPU/GPU °C, fan RPM / %) yardımcı biçiminde bir donanım (`/vendor/clevo`, tür EmbeddedController)
  döndürür, SensorService saniyede bir arka planda okuyup listenin başına ekler.
- **Clevo klavye ışığı** `SetDCHU_Data(103, 4 bayt LE = alt<<24 | değer)`: 0xF4 parlaklık 0–255, 0xF0/0xF1/0xF2 bölge
  rengi `BB<<16 | RR<<8 | GG`. Yalnızca `KB_SUBCMDS` beyaz listesi; 0xE0 (efekt kipi) bilerek yok. İlk yazmada
  bir kez onay (`clevo_kb_confirmed`), son değer `clevo_kb` tercihinde.
- **Aygıtlar sekmesi** (`pages/devices.py`, Programlar'dan ayrıldı): Win32_PnPEntity + PnPSignedDriver; sınıf adı
  `SetupDiGetClassDescriptionW`; sürücü bağlantıları `drivers.links()` (VEN/VID → yonga üreticisi, Microsoft Update
  Kataloğu, OEM araması) — hiçbir şey indirilmez. Windows özellikleri `devmgr.dll,DeviceProperties_RunDLL`.
- **Komut satırı + MCP** (`mergen/cli.py`, `mergen/mcp.py`; erk'teki gibi): `python -X utf8 -m mergen.cli <komut>`
  ya da `mergen.exe --cli <komut>` (pencereli exe AttachConsole ile konsola yazar); `--json` her komutta. Sistemi
  değiştiren komutlar `--yes` olmadan yalnızca ne yapacağını yazar, çıkış kodu 3. MCP sunucusu stdio JSON-RPC
  (`python -X utf8 -m mergen.mcp` / `mergen.exe --mcp`), araçlar cli.run()'ı çağırır; yazma araçları `confirm=true`
  ister. Repo kökündeki `.mcp.json` Claude Code'a "mergen" sunucusunu tanıtır. Uygulama penceresi gerekmez.
- **WinUtil** (`mergen/winutil/`): `data/*.json` sürüm kopyası (VERSION'da etiket + commit, LICENSE-winutil MIT).
  JSON'larda ham kontrol karakteri var → `json.loads(strict=False)`, utf-8-sig. engine.py: `plan()` → Step listesi
  (servis → kayıt → betik, WinUtil sırası), `state()`, uygulamadan ÖNCE gerçek eski değerler `tweaks-undo.json`'a.
  Yönetici adımları tek UAC'lı toplu betik: betik dosyaya yazılır, yükseltilmiş yükleyici SHA-256'sını komut
  satırındaki özetle karşılaştırır (tutmazsa çıkış 97), Start-Transcript `%LOCALAPPDATA%\mergen\winutil\last-run.log`
  (arayüz bunu canlı okur), sonuçlar `last-result.json`. Betiklerin beklediği `Invoke-WinUtilExplorerUpdate` /
  `Write-WinUtilLog` PS_PRELUDE'da taklit edilir. Testte `engine.redirect = "Software\mergen-test"` (tüm yollar HKCU
  altına) + `engine.elevated_runner` sahte; redirect'te gerçek UAC açılmaz (PermissionError).
- **WinUtil'den bilinçli sapmalar:** OneDrive kaldırma engelli (projeler OneDrive\Desktop altında); Ultimate
  Performance "kaldır" yalnızca o planı siler (WinUtil `/restoredefaultschemes` özel planları da siler); Windows
  Update sıfırlama Policies ağaçlarını / GroupPolicy klasörlerini silmez; araç indiren düğmeler (O&O ShutUp10,
  Autologon, PS profili, winget yeniden kurma) yalnızca resmi sayfayı açar; Store uygulamaları yalnızca bu kullanıcı
  için kaldırılır (Store bağlantısıyla geri kurulur); winget `--accept-*` onay penceresinde söylenir.
- **Sağ tık menüsü** (`winutil/contextmenu.py`): `scan()` fiilleri (`<konum>\shell\<ad>`) ve işleyicileri
  (`shellex\ContextMenuHandlers`) okur (~0,03 sn). Fiil kapatma = `LegacyDisable` değeri (HKLM'deki fiil yönetici
  ister), işleyici / Windows 11 öğesi = `HKCU\...\Shell Extensions\Blocked`; hiçbir şey silinmez, `engine.execute`
  ile uygulanır (redirect testte sahte köke). Klasik menü anahtarı doğrudan HKCU'ya yazar → testte çağrılmaz.
- **Cihazlar sekmesi** (`pages/desk.py`, anahtar `desk`; eski "Cihaz" sekmesinin adı artık **Güç**): ortada QPainter
  dizüstü silüeti (kamera / mikrofon noktaları, ekran, klavye, dokunmatik yüzey, yan girişler, işlemci / GPU marka
  çıkartmaları), çevrede kart başına bir cihaz, önce çizgiler sonra bilgisayar çizilir. Düz = kablo, kesikli =
  Bluetooth / 2.4 GHz / ağ, noktalı = bağlı değil. Girişlerin yanı Windows'ta yok (PLD `{540b947e…},9` panel
  bilgisi vermiyor) → girişler, bağlı kartların çoğunlukta olduğu yana dağıtılır (şematik; ekranda not var).
  Marka rozeti (`BrandBadge`) üreticinin sürücü sayfasını açar; logo gömülü değil, `mergen/assets/brands/<anahtar>.png`
  konursa resim kullanılır. Veri `desk.collect()` arka planda (~3 sn), görünürken 15 sn'de bir; Wi-Fi paneli 2 sn.
- **Cihaz birleştirme** (`collect/peripherals.py`): Win32_PnPEntity + `DEVPKEY_Device_ContainerId`
  `{8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c},2`; `00000000-0000-0000-ffff-ffffffffffff` = bilgisayarın kendisi (dahili
  klavye, dokunmatik yüzey, kamera…). Bluetooth pil `{104ea319-6ee2-4701-bd47-8ddbf425bbe5},2`, bağlı mı
  `{83da6326-97a6-4088-9453-a1923f573b29},15`. 2.4 GHz alıcılı fare / kulaklık pili ve şarj hızı, hoparlör gücü (W)
  Windows'a bildirilmez — arayüz bunu söyler, üretici yazılımını (kurulu mu) gösterir. Bu makinede "atx" fare
  alıcısı MADLIONS (VID 373B) "NK mouse NANO dongle" olarak görünür.
- **USB girişleri** (`collect/ports.py`): kök hub IOCTL'leri — NODE_INFO port sayısı bayt 6; PORT_CONNECTOR_PROPERTIES
  bayt 8:12 (bit0 kullanıcıya açık, bit3 Type-C), 14:16 eş port; CONNECTION_INFORMATION_EX_V2 bayt 8:12 protokol.
  USB 2 portu + eş SuperSpeed portları bir grup = bir fiziksel giriş. SMBIOS tip 8 varsa girişler oradan (kart adı:
  J_TYPEC2 "TBT Type C" …), C grupları usb_c/thunderbolt'a, A grupları usb_a'ya sırayla eşlenir. Eşi olmayan
  "kullanıcıya açık" portlar (dahili kamera / BT) SMBIOS varken atılır. DP/HDMI/Thunderbolt sürümü GPU/CPU'dan **tahmin**.
- **Core Audio ctypes ile** (`collect/audio.py`, comtypes yok): vtable sırası IMMDeviceEnumerator 3 Enum / 4 Default /
  5 GetDevice; IMMDevice 3 Activate / 4 OpenPropertyStore / 5 GetId; IAudioEndpointVolume 7 SetMasterScalar,
  8 GetLevel dB, 9 GetScalar, 14 SetMute, 15 GetMute, 20 GetVolumeRange. HyperX gibi kulaklıklar uç noktayı Stereo
  bildirir, bağdaştırıcı adı "Virtual Surround" → "sanal 7.1". Mikrofon "hassasiyeti" = kazanç dB aralığı.
  Testte ses düzeyi / sessiz ASLA değiştirilmez.
- **Wi-Fi** (`collect/wifi.py`, wlanapi): sorgu 7 (bağlantı) uzaklıkları 520 SSID uzunluğu, 560 BSSID, 568 PHY,
  576 kalite, 580/584 hız kb/s; 0x10000102 RSSI dBm; 8 kanal. `netsh wlan show interfaces` ile aynı çıkar.
- **Ses / kamera denemesi** (`widgets/avtest.py`): QtMultimedia yalnızca kullanılınca; QAudioDevice id'si uç nokta
  kimliğiyle aynı (yoksa açıklama = uç nokta adı). Kamera yalnızca "Başlat"la açılır, sekme gizlenince
  `DeskPage.on_hidden` → `_stop_live` kapatır. Hiçbir ses / görüntü diske yazılmaz.
- Ayrıntı panelini temizlerken `it.widget()`'ı bir değişkende tut: `setParent(None)` sonrası ikinci `it.widget()`
  None döner. Desk sayfası betiği scratchpad klasöründen (cwd) çalıştırılınca Python yerel olarak çöktü (0xC0000409);
  ekran görüntüsü betiklerini repo kökünden çalıştır.
- **bediz** (`collect/bediz.py`): dosyalar `%LOCALAPPDATA%\bediz\Widgets\State` (belgedeki "Bambu Bar" klasörü de
  denenir), `default.json` atlanır, url alanı `bediz://`. Smoke test geçici LOCALAPPDATA'ya sahte A1 / P1S yazar;
  Cihazlar sayfası daha önce yüklenmiş olabileceği için testte `dkp.load()` ile tazelenir. Elle eklenenler
  `desk_items` tercihinde (`id`, `kind`, `name`, `model`), gizlenenler `desk_hidden` ({id: ad}).
- **Tablo çizimi hızı** (`widgets/table.py`): stil sayfalı QTreeView hücresi (QStyleSheetStyle) ~80 µs, kaydırmada her
  karede ~230 hücre → Programlar 25–35 ms/kare takılıyordu. `DataTable.drawRow` satırı tek Python çağrısında doğrudan
  satır sözlüğünden çizer (Qt data() turu yok), renkler kare başına bir kez, metin genişliği önbellekte → ~10 ms.
  Kalan süre Qt'nin metin çizimi; Windows arka deposu kaydırmada pikselleri kaydırmıyor (tüm görünüm yeniden çizilir).
  `qcolor()` düzenli ifade çalıştırır: çizim yolunda `_cached()` kullan.
- **Sistem sekmesi kayması:** açılışta WMI tazelemesi her kartı yeniden kurup sütunları baştan dağıtıyordu (kartlar
  sütun değiştiriyordu). Kart aynı veride kendini kurmaz; `relayout(force)` yalnızca sütun sayısı / görünen kartlar
  değişince ya da önbelleksiz ilk tazelemede dağıtır.
- Ölçüm: ekransız platformda pencere çizimi gerçekçi; ekran dışına taşınan gerçek pencere hiç çizilmez. Kullanıcının
  ekranında pencere açma (kullanıcı isteği) — ölçüm betikleri `QT_QPA_PLATFORM=offscreen` ile.
- Locale JSON'larını sed ile düzenlerken metne çift tırnak koyma (kaçışsız `"` dosyayı bozar, tüm anahtarlar ham görünür).
- **Clevo fan yazma** (`vendors/clevo.py`, kodlar cc30-nova + clevo-control-center-linux protocol.md'den; 2026-11-24
  kullanıcı onayıyla doğrulandı: otomatik + %30 → görev oranı ~10 sn'de %57 → %77 rampa, otomatiğe dönünce ~20 sn'de
  %57; en yüksek → 1 sn'de görev %100, CPU ~5800 / GPU ~4450 dev/dk, otomatiğe dönünce 1–2 sn'de inişe geçer;
  FnKey `clevocc30^113` olayına günlükte tepki yazmıyor, yazma doğrudan DCHU'dan): `SetDCHU_Data(121, alt<<24 | değer)` — alt 1 = mod (0 otomatik, 1 en yüksek; 5 Max-Q / 6 özel eğri
  yazılmaz), alt 14 = otomatik eğriye eklenen ofset 0..255; ardından Control Center kaydı `WriteAppSettings(4,5)` mod /
  `(4,7)` ofset % ve OutLog `clevocc30^113^<mod>`. Yetenek `GetDCHU_Data_Integer(16) & 0x80` (bu makinede 0x93).
  buffer 13 [0x10..] = BIOS'un otomatik eğrisi (°C, görev 0..255) × 4 nokta. SetDCHU_Data / WriteAppSettings her biri
  tek, beyaz listeli yoldan (`_dchu_set` yalnızca 103 / 121; `_app_write` yalnızca (4,5)/(4,7)); smoke test bunu ve
  sahte yollarla sırayı denetler. Arayüz her değişiklikte tam çağrı listesini onay penceresinin ayrıntısında gösterir.
- **Fan güvenlik ağı** (`vendors/fanguard.py`): otomatik dışı kip yalnızca `guard().apply()` ile; önce tercihe
  `fan_override` yazılır. Güç artışındayken CPU/GPU ≥ 90 °C 3 okuma → otomatik + bildirim (en yüksek kipte düşürmez).
  `aboutToQuit` → otomatik; çökmeden sonra `app.main` açılışta `restore_stale()`. Kipler fanı otomatiğin altına indiremez.
- **Varsayılan tarayıcı:** bağlantılar `actions.open_url` ile (AssocQueryStringW → kullanıcının UserChoice'u, exe
  doğrudan başlatılır; ms-settings: vb. Windows'a). HKCR\https\shell\open bu makinede hâlâ Edge'i gösteriyor;
  Bing araması yerine Google. `pages/desk.py`'nin kendi `open_url`'ü henüz QDesktopServices kullanıyor.
- **Sürücü bağlantıları** (`collect/drivers.links`, `brands.driver_url`): önce VEN/VID → marka (ad yalnızca yedek,
  "Microsoft" genel sürücüleri eşlenmez), sınıfa özel sayfa (`BY_CLASS`, ör. Samsung SSD), ürün araması yalnızca
  adresi doğrulanmış sitelerde (`SEARCH`: Logitech) ve genel Windows adlarıyla değil; sonra bilgisayar üreticisi
  (Model "ABRA A5 V17.2" → `monster` → support.monsternotebook.com/tr/drivers/; Clevo'nun sürücü sayfası yok), sonra
  Microsoft Update Kataloğu.
- **Performans sekmesi** eklentileri: Özet (darboğaz ipuçları `collect/hints.py` + en çok kullanan süreçler
  `monitor.TopSampler`, ntproc ile ~5 ms), Sıcaklık / Fanlar / Güç kutucukları (`sensor_service.pick`, geçmiş
  `sensor_service.history`; Performans `want("perf")` ile abone olur, ekran kartı sensörleri `perf_sensors_gpu`
  açılmadıkça okunmaz), çekirdek başına saat (PDH `Processor Information(*)\% Processor Performance × Processor
  Frequency`), 1 saatlik geçmiş (grafik piksel başına en yüksek değere seyreltir). Görünüm menüsünde hepsi kapatılabilir.
  Söken kod `w.hide()` + `deleteLater()` yapar: olay döngüsü dışındaki ekran görüntüsü betiklerinde eski parçalar kalıyordu.
- **Uygulama güncellemeleri (2026-11-28 kararı):** güncelleme merkezi **tamga** olarak kalır (aile uygulamalarını o
  günceller). mergen'de: Programlar › Güncellemeler = `winget upgrade` listesi (`collect/updates.py`), kurulum görünür
  konsolda winget ile; tamga kuruluysa "tamga'da aç" düğmesi. Kendi sürümü yalnızca elle: "•••" › Güncellemeleri denetle
  (`updates.latest_self()`, GitHub releases; yeni sürüm varsa "tamga'da güncelle" / sürüm sayfası). Arka planda denetim yok.
- **Bash heredoc'ları ters bölüyü yutar** (tırnaklı `<<'EOF'` dahil): `"\\n"` gerçek satır sonuna, `"\\1"` chr(1)'e,
  `r"C:\Windows\Fonts"` `C:WindowsFonts`'a döner. Yama betiklerini Write aracıyla dosyaya yaz ya da `chr(92)` kullan;
  yamadan sonra `pyflakes` + değişen satırı grep'le.
- **Sağlık sayfası** (`pages/health.py`, `collect/health.py`): olaylar EvtQuery ile (System + isteğe bağlı Application,
  365 gün, ~0,3 sn), `classify()` saf işlev (BugCheck tablosu, disk düzey 4 "sağlıklı" olayları atılır), döküm başlığı
  `PAGEDU64` 0x38'den. Pil / disk / SMART geçmişi `health-history.json` (günde bir, açılıştan 90 sn sonra; sensörler
  saatte bir not düşer), eğilim uyarıları `trends()`. Kararlılık endeksi Win32_ReliabilityStabilityMetrics.
- **Temizlik sayfası** (`pages/cleanup.py`, `collect/cleanup.py`): geçici dosyalarda yalnızca 24 saatten eski olanlar;
  silme = kullanıcı kapsamında doğrudan, artık klasörler Geri Dönüşüm Kutusu'na (SHFileOperation FOF_ALLOWUNDO), yönetici
  kategorileri ve eski sürücü paketleri (`pnputil /delete-driver`, ad `oemNN.inf` regex'iyle doğrulanır) tek UAC'lı
  EncodedCommand betiği. Artık klasör tahmini: Uninstall adları + yayımcı + ad parçaları (`tokens`) + tüm Uninstall
  yolları + Başlat menüsü kısayol hedefleri + çalışan süreç / servis exe'leri; kaldırıcısı olan klasör aday değil.
- **İmza** (`collect/signature.py`): WinVerifyTrust gömülü + katalog (CryptCATAdmin), `WTD_CACHE_ONLY_URL_RETRIEVAL`
  → ağa çıkmaz; sonuç önbellekte. Başlangıç sekmesinde "Microsoft'u gizle" (varsayılan açık) ve "derin tarama"
  (Winlogon, AppInit, IFEO, Active Setup, BHO, yazdırma izleyicileri, LSA, sürücüler, Windows servisleri — salt okunur).
- **Süreç ayrıntıları** (`pages/procdetail.py`): QTabWidget uygulamanın stiliyle beyaz panel çiziyordu → çip + yığın
  `Tabs`. Modül imzaları arka planda tek tek; pencere kapanınca köprü silinmiş olabilir (emit try/except).
- **Tepsi** (`tray.py`): tepsi simgesinde sıcaklık / yük yazısı (`tray_temp`) ve ekran üstü mini pencere (`overlay`),
  ikisi de varsayılan kapalı; tepsi açıkken kapatma = tepsiye gizle (`tray_close`). Bildirimler tek tepsi simgesinden
  (`tray.notify_icon()`), yoksa geçici simge.
- **DDC/CI** (`collect/ddc.py`): dxva2, yalnızca VCP 0x10 parlaklık / 0x12 karşıtlık yazılır; Güç sekmesinde harici
  ekran başına kaydırıcı, bırakınca yazar (onaysız, Windows'unki gibi). 15 sn'de bir okunur (`dev_ddc`).
- **Kurallar** (`rules.py`, `widgets/rules_ui.py`): ana anahtar `rules_on` varsayılan kapalı; kayıtta tam eylem listesi
  onaylatılır; `condition()` saf (sıcaklıkta gecikme + histerezis — `state["active"]`'i motor tutar). Geri dönüş
  yalnızca değer hâlâ kuralın koyduğuysa. Yazmalar tek iş parçacığında sırayla; fan koruması QTimer'lı olduğundan
  `fan_max` arayüz iş parçacığına `QTimer.singleShot(0, …)` ile geçer.
- **Yazılım fan eğrisi** (`vendors/fancurve.py`, `widgets/fancurve_edit.py`; Güç › Fan modu › "Fan eğrisi (mergen)"):
  Clevo özel eğri kipi 6 belgesiz → **hiç yazılmaz**. Bunun yerine 3 sn'de bir EC sıcaklığı okunur, ofset =
  eğri(T) − otomatik(T) (fan başına en büyüğü, 5'e yukarı, 0..100) doğrulanmış `SetDCHU_Data(121, alt 14)` ile
  `fanguard.apply(0, ofset)` üzerinden yazılır → fan otomatiğin altına inemez, 90 °C ağı / kapanışta otomatik geçerli.
  Artış hemen, azalış 20 sn sonra (`Hysteresis`). Varsayılan eğri = otomatik eğri + %15 (`boosted`). Tercih
  `fan_curve` {on, points}; açıksa uygulama açılışından 8 sn sonra sürer, kapanışta `pause()` (tercih açık kalır).
  Güç sayfası kurulurken denetleyici nesnesi oluşur ama başlamaz (smoke bunu denetler).
- **mergen-helper 0.2 tipli yazma komutları:** `service` (start/stop/restart; ad regex'li; güvenlik servisleri —
  WinDefend, mpssvc, EventLog, BFE… — kanaldan durdurulamaz), `startup_approved` (yalnızca HKLM StartupApproved\Run /
  Run32 / StartupFolder), `task_enable` (schtasks /Change). Yalnızca yardımcı yönetici olarak çalışırken; yanıt
  `{"type":"result","id","ok","error"}`. Python: `helper_client.command(req)` yardımcı yönetici değilse / komutu
  bilmiyorsa None → `actions.helper_or_elevated(req, fallback)` eski tek seferlik UAC yoluna düşer. Program Files'taki
  eski 0.1 yardımcı komutları bilmez → görev yeniden oluşturulana kadar UAC yolu sürer. Denendi: yükseltilmemiş
  yardımcı "not elevated" ile reddediyor; yükseltilmiş yol (gerçek servis / kayıt yazma) henüz denenmedi.
  `dotnet build` çıktısı framework'e bağımlı (.NET runtime yok → açılmaz); denemek için self-contained publish.
- **OneDrive** (`winutil/onedrive.py`, Windows ayarları › OneDrive): tara (dosyalar açılmaz; OFFLINE / RECALL_ON_OPEN /
  RECALL_ON_DATA_ACCESS = yalnızca bulutta → DUR, listele) → hedefte farklı içerikli dosya varsa DUR → kopyala (copy2) →
  ayrı turda her dosyayı boyut + mtime ile doğrula → User Shell Folders (REG_EXPAND_SZ `%USERPROFILE%\X`) + Shell Folders
  (+ GUID eş adları), eski değerler `onedrive-undo.json` → kaynak varsayılan OneDrive'da KALIR (silmek buluttan da
  siler; isteğe bağlı Geri Dönüşüm Kutusu). OneDrive çalışıyorsa taşıma kapalı. Riskler (git depoları, çalışan
  exe'ler, `.claude\projects` bellek klasörleri) onayda listelenir, risk varsa "TAŞI" yazdırılır. Kaldırma yalnızca
  `removal_check()` boşsa, WinUtil RemoveOnedrive betiği engine.plan + execute ile (Ayarlar listesinde hâlâ engelli).
  Test: `Ctx(base="Software\mergen-test\Explorer", profile=<geçici>, roots=[...])`.
- **Teşhis sekmesi** (`pages/doctor.py`, anahtar `doctor`, Sistem'in altında; alt sekmeler checkup / security / hogs /
  upgrade / install). Saf toplayıcılar: `collect/doctor.py` (check-up: `check_*` işlevleri bulgu listesi döndürür
  {id, sev crit/warn/info/ok, area, title, detail, page, tab, cli}; puan 100 − 25·kritik − 8·uyarı − 2·bilgi; tam tur
  ~17 sn, en yavaşı winget + temizlik taraması; sonuç `cache/checkup.json`, açılışta önce önbellek gösterilir),
  `collect/security.py`, `collect/upgrade.py`, `collect/bundles.py`. Metinler toplayıcıda `_L(tr, en)` ile (CLI / MCP
  aynı metni kullanır).
- **Şüpheli süreç sezgileri** (`security.evaluate`, saf): madenci adı (5), komut satırında havuz / algoritma (6), havuz
  portu (3), Windows adı yanlış klasörde (6; `SYSTEM_EXES` izinli klasörler — `WmiPrvSE` `System32\wbem`'de), benzer ad
  (4, imzalıysa sayılmaz), Temp / İndirilenler / Public / AppData kökü (2–3), dosya diskte yok (3), imza geçersiz (2),
  imzasız (1), gizli PowerShell / mshta / regsvr32 (5), penceresiz + imzasız + GPU ≥ %40 (3) / CPU ≥ %25 (2). İmzalı
  programın yalnızca konum belirtisi 0 sayılır. ≥6 şüpheli, ≥3 dikkat; varsayılan liste ≥2 (imzasız tek başına
  gösterilmez). Sanal süreçler (Registry, MemCompression) mutlak yol olmadığı için imza denetlenmez. Bu makinede tek
  bulgu `C:\SolidWorks_Flexnet_Server\sw_d.exe` (imza geçersiz).
- **Kaynak tüketenler** (`security.hogs(secs)`): iki `ntproc.snapshot()` arası CPU / G/Ç farkı + ayrı bir PDH sorgusuyla
  "GPU Engine" (iki toplama). Pencere bilgisi `procs.window_pids()`. Görev Yöneticisi'nin örnekleyicisi kullanılmaz
  (CLI / MCP pencere olmadan çalışmalı).
- **Defender** (`security.defender()`): `root\Microsoft\Windows\Defender` MSFT_MpComputerStatus (yönetici istemez),
  SecurityCenter2 AntiVirusProduct (productState bit 12–15 = açık), `root\StandardCimv2` MSFT_NetFirewallProfile, UAC
  `EnableLUA`. Tarama `MpCmdRun.exe` (Platform klasöründeki en yeni sürüm) `-Scan -ScanType 1/2/3`; arayüzde görünür
  konsolda, CLI'da hızlı / dosya taraması beklenir (çıkış 2 = tehdit), tam tarama konsolda başlar.
- **Yükseltme danışmanı** (`upgrade.storage_advice` / `memory_advice` saf, `collect_inputs()` WMI): boş M.2 yuvası →
  "M.2 2280 NVMe PCIe {nesil}.0 x4, {boyut}" (boyut = kullanılanın 2 katı, en az 1 TB, 1/2/4/8 basamak); nesil tahminse
  ve yuva PCH'deyse not düşülür; dizüstünde soğutucusuz / tek taraflı uyarısı; boş yuva yoksa klonla-değiştir; HDD
  varsa ilk öneri SSD; Thunderbolt varsa TB / USB4 NVMe kutusu. Bellek: boş yuva → aynı tür / hız / boyutta modül
  (tek modülse çift kanal açıklaması), yuvalar doluysa {yuva} × {boyut} kit (BIOS en yüksek kapasitesine kadar),
  LPDDR = lehimli. `MaxCapacityEx` KB cinsinden (bu makinede 32 GB; i5-11400H 64 GB destekler — metin bunu söyler).
- **Hızlı kurulum** (`collect/bundles.py`): 8 paket; her kimlik WinUtil `applications.json`'da da var (smoke denetler —
  yeni kimlik eklerken önce orada ara). Kurulum görünür konsolda `cmd /c winget install … & pause` (Programlar ›
  Güncellemeler gibi); kurulu olanlar `winget export` ile işaretlenir. Grup kutusu (AutoTristate) için kurulu satırlar
  da kutulu ama devre dışı — kutusuz çocuk olunca grup kutusu kayboluyordu; `_ids()` kurulu satırı atlar.
  `winutil.actions.winget_path()` artık `updates.winget_exe()` (önce PATH) — LOCALAPPDATA değişince winget bulunuyordu.
- **CLI / MCP IT komutları** (`mergen/cli_doctor.py`, cli.py sonunda HANDLERS / COMMANDS'a eklenir): checkup, security,
  suspicious, hogs, defender-scan, upgrade-advice, bundles, install, updates [apply], cleanup [run], health. MCP: checkup,
  security_status, suspicious_processes, resource_hogs, upgrade_advice, list_bundles, install_programs, program_updates,
  apply_updates, defender_scan, cleanup_scan, cleanup_run, health_summary (toplam 38 araç). `cleanup run` yalnızca
  yönetici istemeyen ve kullanımda olmayan kategoriler (+ Geri Dönüşüm Kutusu). **`-m mergen.cli` tuzağı:** modül
  `__main__` olarak yüklenir, cli_doctor `mergen.cli`yi ayrıca yükler → iki `_Fail` sınıfı, onay kodu 3 yerine 1
  dönüyordu; `__main__` bloğu paketteki `mergen.cli.main()`'i çağırır.
- **İnternet sekmesi** (`pages/network.py`, anahtar `network`, Teşhis'in altında; alt sekmeler netstatus / netinfo /
  netrouter / netnear / netdev / nethist). Toplayıcılar: `collect/netprobe.py` (ping, ARP, DNS, SSDP, UPnP — yalnızca
  Get*), `wlan.py` (yayın duyurusu çözme), `netinfo.py` (kartlar, router'lar, geçmiş), `netdiag.py` (`verdict()` saf),
  `netview.py` (satır metinleri). Modem / router parolası istenmez; DSL hat sinyali bu yüzden okunmaz.
- **Ağ testinde yanlış alarm:** testler eşzamanlı çalışınca tek paket kaybı "DNS bozuk" / "%5 kayıp" diye görünüyordu →
  ping ve DNS ayrı, sakin aşamada; DNS 3 deneme, ping ısınma paketi, kayıp eşiği %10. NlaSvc Windows 11'de boşta durur,
  arıza sayılmaz.
- Deco'nun Wi-Fi sürümü kendi yayınından ya da `netinfo.MODELS` tablosundan gelir (kaynağı satırda yazar). MiniUPnPd'nin
  bildirdiği hat hızı (8388608 / 4194304, "Cable") varsayılan değerdir, gösterilmez.
- Kopma geçmişi olay günlüğünden (WLAN-AutoConfig); kullanıcının kendi ağ değiştirmesi `chosen()` ile sayılmaz.
  `net_watch` (kopma kaydı) varsayılan kapalı. IP / MAC / ağ adı `net_show_personal` açılmadan gizli.
- Dışarı istek atan işler (hız ölçümü, dış IP, ağ taraması) onaylı. Sol sekme çubuğu 13 sekmeyle taştığı için kaydırılır
  (`nav_scroll`).
- **Çözüm sekmesi** (`pages/fix.py`, anahtar `fix`, Teşhis'in altında). Toplayıcılar `collect/troubleshoot.py`, `protect.py`
  (gather_X okur, check_X saf), `changes.py`, `conns.py`, `locks.py`, `errcodes.py`, `hwtest.py`. Bulgudaki `action`
  adının `pages/fix.py` URI / GO / TOOL tablosunda karşılığı olmalı (smoke denetler). Kritik / uyarı bulguları check-up'a da girer.
- Yönetici istemeyen yollar: BitLocker durumu `Shell.Application` `System.Volume.BitLockerProtection` (1 açık, 2 kapalı);
  yönetici grubu SID `S-1-5-32-544` ile (ad dile göre değişir); geri yükleme açık mı `RPSessionInterval`. Açılış süresi
  günlüğü (Diagnostics-Performance), geri yükleme noktası listesi, `powercfg /requests` yönetici ister → kullanılmaz.
- `changes.json` günde bir (açılıştan 90 sn sonra) program / sürücü / servis / başlangıç listesini saklar. Aynı adlı aygıtların
  sürümleri birleştirilir, çıkarılan aygıt ve okunamayan liste değişiklik sayılmaz; `CDPUserSvc_xxxxx` gibi adlar atlanır.
  WUA geçmiş tarihleri UTC'dir. Mağaza güncellemeleri (`9…-` ile başlar) güncelleme hatası sayılmaz.
- Disk denemesi önbelleksiz + DELETE_ON_CLOSE; işlemci denemesi `hashlib` iş parçacıkları (GIL'i bırakır), 5 sn 97 °C ya da 1 sn 100 °C üstünde durur.
- Klasör kilidi araması büyük klasörde ~10 sn sürer (arka planda, en çok 4000 dosya).
- **Köşeler / ölçüler** (`theme.py` `H_CTRL` 32, `H_BIG` 36, `R_CTRL` 16, `R_BIG` 18, `R_CARD` 12, `R_SMALL` 6,
  `R_BADGE` 9): düğme / çip / arama / giriş / açılır liste tam yuvarlak, kart / menü / döşeme 12, onay kutusu / ipucu 6.
  **Qt, köşe yarıçapı yüksekliğin yarısını aşarsa hiç yuvarlamaz (kare çizer)** → çip ve giriş sabit yükseklikli, genel
  QPushButton dolgu ile ~31 px ve köşe `R_CTRL - 1`. Genel QPushButton'a `min-height` verme: uygulama stil sayfasındaki
  min-height `setFixedSize`'lı küçük düğmeleri (renk örneği, marka rozeti) büyütür. Kod içinde köşe yazma, sabitleri
  kullan. Onay tiki ve açılır liste oku `theme.glyph_image()` ile önbellekte PNG (stil sayfası yalnızca dosya yolu alır).
- **Sistem sekmesi** (`pages/system.py`, `collect/sysummary.py`): üstte Özet kutucukları (saf `summary(data, t, live)`;
  çalışma süresi ve sistem sürücüsü boş alanı `live_values()` ile o an), üreticinin destek sayfası `brands.detect`
  ile; altında bölüm kutucukları, tıklanınca kart o sıranın altında açılır (`system_expanded`). Düzen 2026-12-06'da
  (bu oturum dışında) çerçevesiz "Özet / Ayrıntılar" başlıklarına geçti — Genel bakış aynı `SummaryCard`'ı kullanır.
- **Gezinme** (`nav.py` saf, `window.py`): solda 5 grup (`GROUPS`: Genel bakış · Donanım · İzleme · Sorun çözme ·
  Bakım), grubun sayfaları içerik üstündeki alt çizgili `SubNav` satırında (tek sayfalı grupta gizli). `w.nav[sayfa]`
  sekme satırı düğmesi, `w.group_nav[grup]` soldaki düğme; grup son açılan sayfasına döner (`last_sub_<grup>`).
  Sayfa açmanın tek yolu `w.open_page(sayfa, sekme)` (bulgular, Genel bakış, palet). Yeni sayfa eklerken `GROUPS`'a
  da koy (smoke her sayfanın tek grupta olduğunu denetler). Açılış sayfası `home`.
- **Basit / Uzman** (`ui_mode`, varsayılan Uzman; Genel bakış'taki çipler ve "•••" › Görünüm): Basit `SIMPLE_HIDDEN`
  sayfalarını (Aygıtlar, Sensörler, Görevler, Sağlık, Windows ayarları) gezinmeden çıkarır; paletten açılan gizli
  sayfa o an sekme satırında görünür.
- **Komut paleti** (`widgets/palette.py`, Ctrl+K, "•••" menüsünde de): girdiler `nav.entries()` (sayfa + `Page.tab_items()`
  — TABS'lı sayfalarda kendiliğinden; Windows ayarları `TAB_PREFIX = "tw_sub_"`) + `window.palette_items()` eylemleri.
  `nav.search` her sözcüğü başlık / alt satır / `KEYWORDS`'te arar (Türkçe İ/ı katlaması); `KEYWORDS` anahtarları
  "sayfa" ya da "sayfa/sekme" ve gerçek bir sekmeyi göstermeli (smoke denetler). Palet içeriğe göre boylanır.
- **Genel bakış** (`pages/home.py`): kendisi ölçmez — `cache/checkup.json` (puan + ilk 5 kritik / uyarı bulgu, "Git")
  ve `cache/system.json` (Özet) okur; "Check-up yap" Teşhis'e gider ve check-up'ı yeniler. Hızlı işlemler `QUICK`
  tablosu (sayfa, sekme).
- PowerShell 5.1'de `Get-Content` / `Set-Content` ile kaynak dosyası düzenleme: UTF-8'i ANSI okuyup BOM'la yazar,
  Türkçe karakterler bozulur. Yamaları Python'la (`encoding="utf-8", newline=""`) yap.
- **Konsol çekmecesi** (`widgets/console.py`, Ctrl+` ya da Ctrl+J, "•••" ve palette de): içerik ile çekmece arasında
  `QSplitter` (`w.split`), çekmece ilk açılışta kurulur (`w.console`), yüksekliği `console_height`, geçmiş
  `console_history`. Komutlar `cli.run()` ile arka plan iş parçacığında; akış komutları satırlarını `cli.emit()` ile
  verir (iş parçacığına özel `cli._local.stream` / `cancel`; CLI'da stdout). `open <sayfa>` pencerenin kendisinde açar.
  Görünürlük için `isHidden()` kullan (pencere gizliyken `isVisible()` hep False). Stil sayfasının genel
  font-family'si `setFont`'u ezer → eş aralıklı yazı tipi `#ConsoleOut` / `#ConsoleIn` / `#MonoBox` kuralında.
- **CLI karşılıkları** (`nav.CLI`, `nav.cli_for(sayfa, sekme)`): konsol başlığındaki "mergen …" düğmesi ve
  "Bu sayfanın CLI karşılığını kopyala" (palet). Komut adları `cli.COMMANDS`'ta olmalı (smoke denetler).
- **Yeni komutlar** (`mergen/cli_it.py`): `inventory` (`collect/inventory.py`; `strip()` kişisel alanları — bilgisayar /
  kullanıcı adı, seri, UUID, MAC, IP, ürün anahtarı — None yapar; `--out x.csv --append` çok makineyi tek CSV'de
  toplar, başlık yalnızca boş dosyada), `support-bundle` (yalnızca bir zip yazar, varsayılan İndirilenler; check-up
  önbellekten, yoksa hızlı tur; metinlerde kullanıcı / bilgisayar adı ve profil yolu `<…>` ile maskelenir), `watch`
  (JSON satırları; `run()` None dönerse metin boş), `mcp-setup`.
- **MCP** (`mcp.py`): `prompts` yeteneği (`PROMPTS`: checkup, slow_pc, no_internet, something_broken, inventory_report;
  metinleri yalnızca var olan araç adlarını anar — smoke denetler); yeni araçlar inventory, support_bundle
  (`WRITES_FILE`: salt okunur değil, yıkıcı da değil). Repo `.mcp.json`'da yol `/` ile (ters bölü JSON'da geçersizdi).
- **Claude'a MCP olarak ekle** (`mcp_setup.py`, `widgets/mcp_dialog.py`, CLI `mcp-setup desktop|code|all --yes`):
  Claude Desktop `%APPDATA%\Claude\claude_desktop_config.json` (Store sürümü paket klasöründe) yalnızca
  `mcpServers.mergen` değişir, önce `.bak-mergen`, bozuk JSON'a dokunulmaz; Claude Code'a `claude mcp add --scope user`
  (mergen `~/.claude.json`'a yazmaz, yalnızca okur; `claude` PATH'te yoksa komut gösterilir). Komut: kurulu sürümde
  `mergen-cli.exe --mcp`, kaynakta bu Python + `-m mergen.mcp` + `PYTHONPATH`. Testler sahte `APPDATA` ile; bu
  makinede gerçek Claude yapılandırmasına henüz yazılmadı.
- **mergen-cli.exe / PATH** (`packaging/cli_main.py`, spec'te ikinci Analysis + `console=True` EXE, aynı COLLECT):
  build.ps1 onu `mergen.com` olarak da kopyalar → PATHEXT'te .COM önce geldiği için terminalde `mergen` konsol
  sürümünü, kısayollar / App Paths pencereli `mergen.exe`'yi açar (devenv.com gibi). Kurulum "Komut satırına ekle"
  görevi (varsayılan seçili) `{app}`'i HKCU `Path`'e ekler (`ChangesEnvironment=yes`), kaldırmada çıkarır.
  Donmuş konsol exe'sinde `open` yanındaki `mergen.exe`'yi başlatır. **Henüz derlenmedi** — ilk derlemede `mergen.com
  version` build.ps1'de denetlenir.
- **İnternet testleri** (`collect/nettests.py`, İnternet › Testler `TestsTab`, anahtar `nettest`): hız (netdiag.speed_test +
  yük notu A+…F, neye yeter, son 30 ölçüm `cache/net-speed.json`), kararlılık (30 sn router + 1.1.1.1 + 8.8.8.8 eşzamanlı
  ping; kayıp router'da başlıyorsa Wi-Fi, sonra başlıyorsa operatör), DNS hızı (şu anki + WinUtil dns.json adlarıyla
  genel DNS'ler; öneri düğmesi Windows ayarları › DNS'te yalnızca **seçer**, uygulamaz — `DnsTab.preselect`), site
  erişimi (16 servis: DNS → 1.1.1.1'den yedek çözüm → TCP 443 → doğrulanan TLS HEAD; `site_state` engel türünü ayırır),
  rota + MTU, IPv6. Saf yorumcular `*_verdict` + ortak `view()` / `text()` (arayüz, CLI, MCP aynı metin). Son sonuçlar
  `cache/nettests.json`. Testler yalnızca düğmeyle; hız onaylı; "Tümünü çalıştır" tek onay, hız en sona. CLI
  `net test <tür|all> --yes`, MCP `network_test`. Durum sekmesindeki "Hız testi" Testler sekmesine yönlendirir. Smoke
  test sahte sonuçla çizer, ağa çıkmaz. CGNAT yorumu kesin değil ("olabilir"; dış adres Modem / router sekmesinde).
- Ekran görüntüsü betiklerinde `QT_QPA_FONTDIR=C:/Windows/Fonts` ver; offscreen'de yoksa tüm yazılar kutu çıkar.
- **Ağ / IP güvenliği** (`collect/netsec.py`, İnternet › Güvenlik `NetSecTab`, anahtar `netsec`): `gather()` ~4 sn, yalnızca
  yerel ağ (SSDP / UPnP, router 23/80/443) + şu anki DNS'e 3 soru; `verdict()` saf → Çözüm sekmesiyle aynı konu biçimi
  (troubleshoot.topic / finding). UPnP kapı listesi `netprobe.upnp_mappings` (GetGenericPortMappingEntry, yalnızca okuma,
  sıra sonunda 500/713). Bu bilgisayara açılan riskli kapı (RDP, SMB, VNC…) kritik. Önündeki modem (özel DNS adresleri)
  de SSDP ile sorulur ama başka alt ağdan genelde cevap vermez → çift NAT notu "modem yönlendirmedikçe" diye temkinli.
  DNS ele geçirme: one.one.one.one / dns.google bilinen adrese mi çıkıyor + rastgele .com NXDOMAIN mi. Kara liste
  (`blacklist()`) yalnızca onaylı: dış IP cloudflare.com'dan, tersine çevrilip Spamhaus zen / SpamCop / DroneBL'e DNS
  sorgusu; Spamhaus 127.255.255.x = genel DNS'ten reddedildi (bilinmiyor), PBL (.10/.11) ev IP'sinde normal. Denerken
  gerçek IP yerine `blacklist('127.0.0.2')` (her listede kayıtlı deneme adresi). Dış IP ekranda / CLI'da maskeli
  (`mask_ip`, `--personal` açar). Check-up (tam) `check_netsec` ile kritik / uyarıları alır (güvenlik duvarı hariç —
  check_security'de var). CLI `net security [--blacklist --yes]`, MCP `network_security` (salt okunur işaretli). Bu
  makinede: Deco'da WPS açık (Deco'da kapatılamıyor olabilir), UPnP açık / kapı yok, çift NAT, AnyDesk dinliyor.
- **Güvenlik sayfası** (`pages/security.py`, anahtar `security`, Sorun çözme'de Teşhis'in yanında; 2026-12-07): Karne (`harden`,
  yeni) + taşınan Koruma (`security`, eskiden Teşhis), Ağ (`netsec`, eskiden İnternet), Hesaplar ve erişim (`fxaccess`, eskiden
  Çözüm). Sekme sınıfları eski modüllerinde durur, yalnızca TABS listeleri değişti. Eski adresler `nav.MOVED` ile
  `open_page`'de yönlenir (önbellekteki check-up bulguları eski sayfa / sekmeyi taşıyabilir).
- **Güvenlik karnesi** (`collect/harden.py`): `gather()` ~0,7 sn, yönetici istemez (Win32_DeviceGuard, MSFT_MpPreference /
  MpComputerStatus, kayıt, NetUserModalsGet, `powercfg /q` son iki onaltılık = AC / DC). `evaluate()` saf → madde
  {id, group, weight crit/warn/info, sev, title, state, why, fix, action}; puan = açık ayarların ağırlığı / toplam (3/2/1).
  Defender maddeleri yalnızca AMRunningMode Normal / EDR iken. Yönetici değilken MpPreference'ta ASR kimlikleri None
  gelir (PowerShell'in `@($null).Count` = 1'i yanıltır) ve dışlamalar okunamaz. Win11 22H2+ (22621) engel listesi
  değer yoksa açık sayılır.
- **Karne düzeltmeleri** `FIXES` (WinUtil biçiminde kayıt girdileri + PowerShell): `engine.Tweak("__hd_<id>")` kurulup
  engine.plan / execute; eski değerler tweaks-undo.json'a aynı anahtarla (WinUtil geri alma listesi `__` önekini
  göstermez), Defender betiklerinin geri alması o anki gerçek değerden kurulup kayda `undo_ps` olarak yazılır. HVCI,
  LSA koruması, bulut koruması, kurcalama, fidye yazılımı koruması, SmartScreen, kilit → yalnızca Windows sayfası
  (`windowsdefender://…`, uyumsuz sürücü / izin listesi denetimini Windows yapsın). ASR yalnızca Microsoft'un 3 "standart
  koruma" kuralını ekler, geri alma yalnızca eklediklerini siler. Check-up karneyi tek özet bulgu olarak alır (her kapalı
  ayar ayrı uyarı olsaydı puan çökerdi) + kritik maddeler. CLI `harden [fix|undo <id> --yes]`, MCP `security_scorecard`
  (salt okunur) / `security_fix` (confirm). Bu makinede 58/100: UAC hiç sormuyor (ConsentPromptBehaviorAdmin 0), HVCI /
  LSA / bulut koruması kapalı, PUA izleme kipinde; hiçbir düzeltme gerçek sistemde uygulanmadı (yalnızca sahte kök).
- **Arayüz düzeni (2026-12-22, 5.1; kamug gibi):** başlık çubuğunda logo + çerçeveli "Hızlı ara" + simgeler + ortada düz
  başlık; solda yüzen yan panel; sekme satırının sağında sayfa araması (`w.search`, başlıkta değil); altta durum çubuğu
  (`statusbar.py`: sayfanın açıklaması + işlemci / bellek). Sayfa içinde başlık / açıklama yok: `Page.heading()` /
  `info()` sınıf yöntemleri başlığa ve durum çubuğuna gider.
- **Cam** (`glass.py`): yalnızca üstte yüzen parçalarda — `GlassMenu` (tüm menüler; `QMenu` yazma), komut paleti
  (`GlassFrame`), ekran üstü mini pencere. Sayfa içi parçalar düzdür; `GlassSwitch` seçicisi de düz dolgu (kabartma yok).
- **Düz satırlar** (`widgets/rows.py` `SettingRow`; Windows Ayarları düzeni, kullanıcı isteği): simge · ad + durum noktası /
  alt metin · sağda denetim · açılır gövde. Cihazlar, Güç, Kurallar bunu; Sistem aynı görünümdeki `Tile` + bitişik `Card`'ı
  kullanır. Donanım sayfalarında kabartma, gölge, çizim, 3B yok.
- **Cihazlar** (`pages/desk.py`): `row_specs()` saf (bölüm, tür, kimlik, veri, simge, ad, alt metin, durum); `rows` anahtarı
  `(tür, kimlik)`, girişte kimlik = sıra no. Aynı anda tek satır açık, gövdesi `dlay`. 15 sn'lik tazeleme satırları yerinde
  günceller, açık gövdeyi kurmaz; sayfa gizlenince canlı parçalı (ses / kamera / Wi-Fi) satır kapanır. Yukarıdaki silüet /
  çizgi / sağ panel notları tarihseldir.
