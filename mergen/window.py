"""Ana pencere: çerçevesiz (Windows Snap korunur), üst çubuk, solda yüzen grup paneli (nav.GROUPS), sağda
grubun sayfa seçicisi + arama + sayfalar, altta durum satırı. Ctrl+K komut paleti her sayfa / alt sekme / eylemde arar."""
import ctypes
from ctypes import wintypes

from PyQt6.QtCore import QByteArray, QEvent, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QActionGroup, QCursor, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSplitter,
                             QScrollArea, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import __version__, nav as navmodel
from .config import asset, log_error, prefs
from .i18n import LANGS, t
from .pages import PAGES
from .theme import ACCENTS, VARIANTS, current_name, current_variant, theme, variant_label
from .glass import GlassMenu, GlassSwitch
from .statusbar import StatusBar
from .titlebar import TitleBar

user32 = ctypes.windll.user32
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
user32.GetWindowLongW.restype = ctypes.c_long
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
GWL_STYLE = -16
WS_THICKFRAME, WS_CAPTION, WS_MAXIMIZEBOX, WS_MINIMIZEBOX, WS_SYSMENU = 0x40000, 0xC00000, 0x10000, 0x20000, 0x80000
WM_NCCALCSIZE, WM_NCHITTEST = 0x0083, 0x0084


class NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [("rgrc", wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


class NavButton(QToolButton):
    """Soldaki dar sekme çubuğunun düğmesi: üstte simge, altta ad (YouTube'un dar menüsü gibi)."""

    def __init__(self, icon_name, text, parent=None):
        super().__init__(parent)
        self.setObjectName("NavBtn")
        self.setCheckable(True)
        self.setText(text)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setFixedSize(70, 54)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        theme.icon(self, icon_name, "text", 20)


class _UpdBridge(QObject):
    done = pyqtSignal(object)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window |
                            Qt.WindowType.WindowMinMaxButtonsHint)
        self.setWindowTitle("mergen")
        self.setWindowIcon(QIcon(asset("logo.ico")))
        self.setMinimumSize(820, 520)

        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        self.titlebar = TitleBar(self)
        self.titlebar.minimize.connect(self.showMinimized)
        self.titlebar.maximize.connect(self.toggle_maximized)
        self.titlebar.close.connect(self.close)
        self.titlebar.theme_clicked.connect(self.toggle_theme)
        self.titlebar.palette_clicked.connect(self.open_palette)
        self.titlebar.prefs_clicked.connect(self.show_prefs_menu)
        self.titlebar.console_clicked.connect(self.toggle_console)
        v.addWidget(self.titlebar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        v.addLayout(body, 1)

        # kamug'un klasör paneli gibi kenardan boşluklu, yüzen yuvarlak panel
        self.rail = QFrame()
        self.rail.setObjectName("SideBar")
        self.rail.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.rail.setFixedWidth(84)
        rl = QVBoxLayout(self.rail)
        rl.setContentsMargins(1, 1, 1, 1)
        side = self.side = GlassSwitch(track=False)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(6, 7, 6, 7)
        sl.setSpacing(4)
        # Küçük ekranda sekmeler kaydırılır; yoksa çubuğun boyu pencereyi ekrandan taşırıyordu
        nav = QScrollArea()
        nav.setObjectName("SideScroll")
        nav.setFrameShape(QFrame.Shape.NoFrame)
        nav.setWidgetResizable(True)
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav.setWidget(side)
        self.nav_scroll = nav
        rl.addWidget(nav)
        rw = QVBoxLayout()
        rw.setContentsMargins(12, 6, 6, 4)
        rw.addWidget(self.rail)
        body.addLayout(rw)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        body.addLayout(right, 1)
        # araç satırı: solda grubun sayfaları (kayan cam seçici), sağda bu sayfada arama
        self.toolbar = QWidget()
        tl = QHBoxLayout(self.toolbar)
        tl.setContentsMargins(14, 6, 20, 4)
        tl.setSpacing(12)
        self.subnav = GlassSwitch()
        sn = QHBoxLayout(self.subnav)
        sn.setContentsMargins(3, 3, 3, 3)
        sn.setSpacing(2)
        tl.addWidget(self.subnav)
        tl.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("SearchBox")
        self.search.setFixedHeight(32)
        self.search.setMinimumWidth(130)
        self.search.setMaximumWidth(260)
        self.search.setClearButtonEnabled(True)
        self.search.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.search.textChanged.connect(self._on_search)
        tl.addWidget(self.search, 2)
        right.addWidget(self.toolbar)
        self.stack = QStackedWidget()
        # içerik + (açılınca) alttaki konsol çekmecesi; çekmece ilk açılışta kurulur
        self.split = QSplitter(Qt.Orientation.Vertical)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(6)
        self.split.addWidget(self.stack)
        right.addWidget(self.split, 1)
        self.status = StatusBar()
        v.addWidget(self.status)
        self.console = None

        # Sayfalar ilk açıldıklarında kurulur (açılış hızlı kalsın)
        self.page_classes = [cls for cls in PAGES if self._available(cls)]
        self.pages = {}
        self.filters = {}
        self.nav = {}               # sayfa → sekme satırındaki düğme
        self.group_nav = {}         # grup → soldaki düğme
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.subgroup = QButtonGroup(self)
        self.subgroup.setExclusive(True)
        avail = {c.key for c in self.page_classes}
        for g, icon, pages in navmodel.GROUPS:
            if not any(p in avail for p in pages):
                continue
            b = NavButton(icon, t("group_" + g))
            b.clicked.connect(lambda _c=False, k=g: self.show_group(k))
            self.group.addButton(b)
            sl.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
            self.group_nav[g] = b
            for key in pages:
                if key not in avail:
                    continue
                sb = QPushButton(t("page_" + key))
                sb.setObjectName("SubNav")
                sb.setCheckable(True)
                sb.setCursor(Qt.CursorShape.PointingHandCursor)
                sb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                sb.clicked.connect(lambda _c=False, k=key: self.show_page(k))
                self.subgroup.addButton(sb)
                sn.addWidget(sb)
                self.nav[key] = sb
        sl.addStretch(1)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        for ks in ("Ctrl+`", "Ctrl+J"):          # Türkçe klavyede ` zor: Ctrl+J de açar (VS Code gibi)
            QShortcut(QKeySequence(ks), self, activated=self.toggle_console)

        self.current = None
        self._restore_geometry()
        theme.changed.connect(lambda _: self._apply_corners())
        start = prefs.get("last_page", "home")
        self.show_page(start if start in self.nav else self.page_classes[0].key)

    @staticmethod
    def _available(cls):
        try:
            return cls.available()
        except Exception as e:
            log_error(f"{cls.__name__}.available: {e!r}")
            return False

    # ------------------------------------------------------------------ sayfalar
    def page(self, key):
        p = self.pages.get(key)
        if p is None:
            cls = next(c for c in self.page_classes if c.key == key)
            p = cls()
            self.pages[key] = p
            self.stack.addWidget(p)
        return p

    def show_group(self, g):
        vis = navmodel.visible_pages(g, set(self.nav))
        if not vis:
            return
        last = prefs.get("last_sub_" + g)
        self.show_page(last if last in vis else vis[0])

    def _sync_subnav(self):
        g = navmodel.GROUP_OF.get(self.current)
        vis = navmodel.visible_pages(g, set(self.nav)) if g else []
        if self.current not in vis:
            vis = vis + [self.current]                      # Basit görünümde paletten açılan gizli sayfa
        for key, b in self.nav.items():
            b.setVisible(key in vis)
            b.setChecked(key == self.current)
        self.subnav.setVisible(len(vis) > 1)
        self.toolbar.setVisible(self.current != "home")     # ana sayfada süzülecek liste yok
        same = g == getattr(self, "_nav_group", None)
        self._nav_group = g
        self.subnav.set_current(self.nav.get(self.current), animate=same)
        if g in self.group_nav:
            self.group_nav[g].setChecked(True)
            self.side.set_current(self.group_nav[g])

    def open_page(self, key, tab=None):
        """Sayfayı (ve varsa alt sekmesini) aç — bulgular, ana sayfa ve palet bunu kullanır."""
        key, tab = navmodel.MOVED.get((key, tab), (key, tab))
        self.show_page(key)
        p = self.pages.get(key)
        if tab and p is not None and hasattr(p, "show_tab"):
            p.show_tab(tab)

    def set_ui_mode(self, m):
        prefs.set("ui_mode", m if m in ("simple", "it", "expert") else "expert")
        self._sync_subnav()

    def palette_items(self):
        items = navmodel.entries(self.page_classes)
        simple = navmodel.mode() == "simple"

        def act(key, icon, title, fn, words=""):
            items.append({"kind": "action", "key": key, "icon": icon, "title": title, "sub": t("palette_action"),
                          "words": words, "fn": fn})

        def export():
            self.open_page("system")
            self.pages["system"].show_export_menu()

        act("checkup", "shield", t("home_run_checkup"), lambda: self.open_page("doctor", "checkup"), "check-up kontrol")
        act("export", "copy", t("palette_export"), export, "rapor dışa aktar txt html json report")
        act("theme", "sun", t("palette_theme"), self.toggle_theme, "tema koyu açık dark light")
        act("mode", "tune", t("palette_mode_expert" if simple else "palette_mode_simple"),
            lambda: self.set_ui_mode("expert" if simple else "simple"), "basit uzman görünüm simple expert")
        act("console", "terminal", t("console_open"), self.toggle_console, "konsol terminal cli komut satırı console")
        if navmodel.cli_for(self.current, self._current_tab()):
            act("copy_cli", "copy", t("console_copy_cli"), self.copy_cli, "cli komut kopyala command copy")
        act("mcp", "bolt", t("mcp_menu"), self.show_mcp_setup, "claude mcp yapay zeka ai asistan ekle")
        act("updates", "download", t("check_updates"), self.check_updates, "sürüm güncelle version")
        act("about", "info", t("about"), self.show_about, "hakkında lisans about")
        return items

    def _current_tab(self):
        p = self.pages.get(self.current)
        tab = getattr(p, "current", None) if p is not None and getattr(p, "TABS", None) else None
        return tab if isinstance(tab, str) else None

    def toggle_console(self):
        """Ctrl+` / Ctrl+J: alttaki konsol çekmecesini açar / kapatır."""
        if self.console is None:
            from .widgets.console import ConsoleDrawer
            self.console = ConsoleDrawer(self)
            self.console.hide()
            self.split.addWidget(self.console)
            h = max(160, self.split.height())
            ch = int(prefs.get("console_height") or 260)
            self.split.setSizes([max(100, h - ch), ch])
            self.split.splitterMoved.connect(
                lambda *_: not self.console.isHidden() and prefs.set("console_height", self.split.sizes()[1]))
        show = self.console.isHidden()
        self.console.setVisible(show)
        if not show:
            p = self.pages.get(self.current)
            if p is not None:
                p.setFocus()
        return self.console

    def copy_cli(self):
        from PyQt6.QtGui import QGuiApplication
        cmd = navmodel.cli_for(self.current, self._current_tab())
        if cmd:
            QGuiApplication.clipboard().setText(cmd)
        return cmd

    def show_mcp_setup(self):
        from .widgets.mcp_dialog import McpDialog
        self._mcp = McpDialog(self)
        self._mcp.open()
        return self._mcp

    def open_palette(self):
        from .widgets.palette import CommandPalette

        def run(it):
            if it["kind"] == "action":
                it["fn"]()
            else:
                self.open_page(it["key"], it.get("tab"))
        self._palette = CommandPalette(self, self.palette_items(), run)
        self._palette.place()
        self._palette.show()
        self._palette.edit.setFocus()
        return self._palette

    def show_page(self, key):
        if key not in self.nav:
            return
        if self.current == key:
            self._sync_subnav()
            return
        old = self.pages.get(self.current)
        if old is not None:
            old.on_hidden()
        p = self.page(key)
        self.current = key
        self._sync_subnav()
        g = navmodel.GROUP_OF.get(key)
        if g:
            prefs.set("last_sub_" + g, key)
            self.nav_scroll.ensureWidgetVisible(self.group_nav[g], 0, 8)
        self.stack.setCurrentWidget(p)
        self.titlebar.set_page_title(p.heading())
        self.status.set_info(p.info())
        self.search.setPlaceholderText(t("search_placeholder", page=p.label()))
        self.search.blockSignals(True)
        self.search.setText(self.filters.get(key, ""))
        self.search.blockSignals(False)
        p.on_shown()
        prefs.set("last_page", key)

    def _on_search(self, text):
        if self.current is None:
            return
        self.filters[self.current] = text
        self.page(self.current).set_filter(text)

    # ------------------------------------------------------------------ tema / tercihler
    def toggle_theme(self):
        theme.apply("light" if current_name() == "dark" else "dark")

    def build_prefs_menu(self):
        m = GlassMenu(self)
        tm = m.addMenu(t("theme"))
        g = QActionGroup(tm)
        cur = current_variant()
        for vid in VARIANTS:
            a = tm.addAction(variant_label(vid))
            a.setCheckable(True)
            a.setChecked(vid == cur)
            a.setActionGroup(g)
            a.triggered.connect(lambda _c=False, x=vid: theme.apply(x))
        am = m.addMenu(t("accent"))
        g2 = QActionGroup(am)
        cur_acc = prefs.get("accent", "gray")
        for key in ACCENTS:
            a = am.addAction(t("accent_" + key))
            a.setCheckable(True)
            a.setChecked(key == cur_acc)
            a.setActionGroup(g2)
            a.triggered.connect(lambda _c=False, x=key: theme.set_accent(x))
        lm = m.addMenu(t("language"))
        g3 = QActionGroup(lm)
        names = {"tr": "Türkçe", "en": "English"}
        for code in LANGS:
            a = lm.addAction(names[code])
            a.setCheckable(True)
            a.setChecked(prefs.get("language", "tr") == code)
            a.setActionGroup(g3)
            a.triggered.connect(lambda _c=False, x=code: self.set_language(x))
        vm = m.addMenu(t("ui_mode"))
        g4 = QActionGroup(vm)
        for md in ("simple", "it", "expert"):
            a = vm.addAction(t("ui_mode_" + md))
            a.setCheckable(True)
            a.setChecked(navmodel.mode() == md)
            a.setActionGroup(g4)
            a.triggered.connect(lambda _c=False, x=md: self.set_ui_mode(x))
        m.addAction(t("mcp_menu")).triggered.connect(self.show_mcp_setup)
        m.addSeparator()
        from . import tray
        ctl = tray.controller()
        if ctl is not None:
            for key, on, fn in (("tray_temp", ctl.tray_on(), ctl.set_tray), ("tray_overlay", ctl.overlay_on(),
                                                                             ctl.set_overlay)):
                a = m.addAction(t(key))
                a.setCheckable(True)
                a.setChecked(on)
                a.setEnabled(not (key == "tray_temp" and ctl.force_tray))
                a.toggled.connect(fn)
            m.addSeparator()
        m.addAction(t("check_updates")).triggered.connect(self.check_updates)
        m.addAction(t("about")).triggered.connect(self.show_about)
        return m

    def show_prefs_menu(self):
        m = self.build_prefs_menu()
        b = self.titlebar.btn_prefs
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def set_language(self, code):
        if prefs.get("language", "tr") == code:
            return
        prefs.set("language", code)
        QMessageBox.information(self, "mergen", t("lang_restart"))

    def check_updates(self):
        """mergen'in yeni sürümü var mı (GitHub Releases, kimliksiz, yalnızca istenince). Ailenin otomatik
        güncelleme denetimi tamga'da; tamga kuruluysa güncelleme oradan yapılır."""
        import threading
        from .collect import updates
        if getattr(self, "_upd_bridge", None) is None:
            self._upd_bridge = _UpdBridge()
            self._upd_bridge.done.connect(self._updates_checked)
        threading.Thread(target=lambda: self._upd_bridge.done.emit(updates.latest_self()), daemon=True,
                         name="mergen-update").start()

    def _updates_checked(self, info):
        from . import actions
        from .collect import updates
        if info.get("error"):
            QMessageBox.information(self, "mergen", t("upd_self_err_" + info["error"]))
            return
        if not updates.newer(info.get("version"), __version__):
            QMessageBox.information(self, "mergen", t("upd_self_none", v=__version__))
            return
        box = QMessageBox(QMessageBox.Icon.Information, "mergen",
                          t("upd_self_new", v=info["version"], cur=__version__), parent=self)
        b_tamga = box.addButton(t("upd_self_tamga"), QMessageBox.ButtonRole.AcceptRole) \
            if updates.tamga_exe() else None
        b_page = box.addButton(t("upd_self_page"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(t("cancel"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if b_tamga is not None and box.clickedButton() is b_tamga:
            updates.open_tamga()
        elif box.clickedButton() is b_page:
            actions.open_url(info["page"])

    def show_about(self):
        QMessageBox.about(self, t("about"), t("about_text", v=__version__))

    # ------------------------------------------------------------------ pencere
    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _restore_geometry(self):
        g = prefs.get("window_geometry")
        ok = False
        if g:
            try:
                ok = self.restoreGeometry(QByteArray.fromHex(g.encode()))
            except Exception:
                ok = False
        if not ok:
            self.resize(QSize(1180, 760))

    def on_hide_to_tray(self):
        """Tepsiye iniyor: kapanıştaki gibi sayfa canlı güncellemeyi bırakır, konum kaydedilir."""
        if self.current in self.pages:
            self.pages[self.current].on_hidden()
        self._in_tray = True
        prefs.update({"window_geometry": bytes(self.saveGeometry().toHex()).decode(),
                      "window_maximized": self.isMaximized()})

    def closeEvent(self, e):
        if self.current in self.pages:
            self.pages[self.current].on_hidden()
        prefs.update({"window_geometry": bytes(self.saveGeometry().toHex()).decode(),
                      "window_maximized": self.isMaximized()})
        super().closeEvent(e)

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange:
            self.titlebar.set_maximized(self.isMaximized())
            QTimer.singleShot(0, self._apply_native_frame)
        super().changeEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_in_tray", False):
            self._in_tray = False
            if self.current in self.pages:
                self.pages[self.current].on_shown()
        self._apply_native_frame()
        self._apply_corners()

    def _apply_native_frame(self):
        """Çerçevesiz pencereye Windows'un yeniden boyutlandırma / Snap / animasyon stillerini geri verir;
        görünür çerçeve WM_NCCALCSIZE ile gizlenir (kamug ile aynı yöntem)."""
        try:
            hwnd = int(self.winId())
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            want = style | WS_THICKFRAME | WS_CAPTION | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_SYSMENU
            if want != style:
                user32.SetWindowLongW(hwnd, GWL_STYLE, want)
                user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020)
        except Exception:
            pass

    def _apply_corners(self):
        """Windows 11'de yuvarlak köşe ve koyu/açık çerçeve (Windows 10'da sessizce yok sayılır)."""
        try:
            hwnd = int(self.winId())
            dwm = ctypes.windll.dwmapi
            pref = ctypes.c_int(2)   # DWMWCP_ROUND
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            dark = ctypes.c_int(1 if current_name() == "dark" else 0)
            dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        except Exception:
            pass

    def nativeEvent(self, event_type, message):
        try:
            msg = wintypes.MSG.from_address(int(message))
        except Exception:
            return False, 0
        if msg.message == WM_NCCALCSIZE and msg.wParam:
            if user32.IsZoomed(msg.hWnd):
                # Büyütülmüş pencere ekran dışına taşmasın: istemci alanını çalışma alanına eşitle
                params = NCCALCSIZE_PARAMS.from_address(msg.lParam)
                mon = user32.MonitorFromWindow(msg.hWnd, 2)
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                    params.rgrc[0] = mi.rcWork
            return True, 0
        if msg.message == WM_NCHITTEST:
            gp = QCursor.pos()
            if not self.isMaximized():
                g = self.frameGeometry()
                m = 6
                left, right = gp.x() <= g.left() + m, gp.x() >= g.right() - m
                top, bottom = gp.y() <= g.top() + m, gp.y() >= g.bottom() - m
                code = {(True, False, True, False): 13, (False, True, True, False): 14,
                        (True, False, False, True): 16, (False, True, False, True): 17}.get((left, right, top, bottom))
                if code is None:
                    code = 10 if left else 11 if right else 12 if top else 15 if bottom else None
                if code is not None:
                    return True, code
            tb = self.titlebar
            local = tb.mapFromGlobal(gp)
            if tb.rect().contains(local) and tb.is_drag_area(tb.childAt(local)):
                return True, 2  # HTCAPTION
        return False, 0
