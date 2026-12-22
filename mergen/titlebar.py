"""Üst çubuk (kamug ile aynı düzen): solda logo ve komutlar, ortada sayfa adı, sağda pencere düğmeleri."""
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from .i18n import t
from .theme import current_name, theme, tinted_logo
from .widgets import IconButton


class TitleBar(QWidget):
    console_clicked = pyqtSignal()
    palette_clicked = pyqtSignal()
    theme_clicked = pyqtSignal()
    prefs_clicked = pyqtSignal()
    minimize = pyqtSignal()
    maximize = pyqtSignal()
    close = pyqtSignal()

    HEIGHT = 48

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(self.HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(2)

        self.logo = QLabel(self)
        self.logo.setContentsMargins(8, 0, 6, 0)
        self.logo.setToolTip("mergen")
        theme.bind(self.logo, lambda w: w.setPixmap(tinted_logo(20, w.devicePixelRatioF())))
        lay.addWidget(self.logo)

        self.btn_palette = QPushButton(" " + t("quick_find"), self)
        self.btn_palette.setObjectName("CommandBtn")
        self.btn_palette.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_palette.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_palette.setToolTip(t("palette_tip"))
        theme.icon(self.btn_palette, "search", "text", 16)
        self.btn_palette.clicked.connect(self.palette_clicked.emit)
        lay.addWidget(self.btn_palette)
        lay.addSpacing(2)
        self.btn_console = self._cmd("terminal", t("console_open"), self.console_clicked)
        self.btn_theme = self._cmd("moon", "", self.theme_clicked)
        self.btn_prefs = self._cmd("more_horiz", t("preferences"), self.prefs_clicked)
        for w in (self.btn_console, self.btn_theme, self.btn_prefs):
            lay.addWidget(w)
        lay.addStretch(1)

        # sayfa adı pencerenin tam ortasında (yerleşimin dışında; bkz. _place_title)
        self.page_title = QLabel(self)
        self.page_title.setObjectName("TitleText")
        self.page_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_min = self._win_btn("win_min", "WinBtn", self.minimize, t("minimize"))
        self.btn_max = self._win_btn("win_max", "WinBtn", self.maximize, t("maximize"))
        self.btn_close = self._win_btn("close", "WinClose", self.close, t("close"))
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignVCenter)
        self.update_theme_icon()
        theme.changed.connect(lambda _: self.update_theme_icon())

    def _cmd(self, icon_name, tip, sig):
        b = IconButton(icon_name, tip, 34, 18, parent=self)
        b.setFixedSize(34, 30)
        b.clicked.connect(lambda _c=False: sig.emit())
        return b

    def set_page_title(self, text):
        self.page_title.setText(text)
        self._place_title()

    def _place_title(self):
        w = self.page_title
        w.adjustSize()
        left, right = self.btn_prefs.geometry().right() + 12, self.btn_min.x() - 12
        x = max(left, (self.width() - w.width()) // 2)
        w.setGeometry(x, 0, max(0, min(w.width(), right - x)), self.HEIGHT)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout().activate()
        self._place_title()

    def is_drag_area(self, widget):
        """Pencereyi sürüklemek / Windows Snap için başlık çubuğunun boş alanı mı?"""
        return widget is self or widget is None or widget in (self.logo, self.page_title)

    def _win_btn(self, icon_name, obj, sig, tip):
        b = QToolButton(self)
        b.setObjectName(obj)
        b.setFixedSize(46, self.HEIGHT)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setToolTip(tip)
        theme.icon(b, icon_name, "text", 16)
        b.clicked.connect(sig.emit)
        return b

    def update_theme_icon(self):
        dark = current_name() == "dark"
        self.btn_theme.set_icon_name("sun" if dark else "moon")
        self.btn_theme.setToolTip(t("light_mode") if dark else t("dark_mode"))

    def set_maximized(self, on):
        theme.icon(self.btn_max, "win_restore" if on else "win_max", "text", 16)
        self.btn_max.setToolTip(t("restore") if on else t("maximize"))

    # Sürükleme / Snap normalde Windows'ta: MainWindow.nativeEvent bu alan için HTCAPTION döndürür.
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            h = self.window().windowHandle()
            if h:
                h.startSystemMove()
                return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.maximize.emit()
            return
        super().mouseDoubleClickEvent(e)
