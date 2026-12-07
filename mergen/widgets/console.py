"""Uygulama içi konsol çekmecesi (Ctrl+`): mergen komutları pencereden ayrılmadan — `cli.run()` ile birebir aynı.

- Komutlar arka plan iş parçacığında çalışır; `watch` gibi akan komutların satırları canlı gelir, "Durdur" keser.
- Tab: komut / alt komut / seçenek tamamlar (birden çok aday varsa listeler); ↑↓ geçmiş (`console_history`).
- Başlıktaki "mergen …" düğmesi açık sayfanın komut satırı karşılığı (nav.CLI): tıklayınca girişe yazar, yanındaki
  simge panoya kopyalar.
- Sistemi değiştiren komutlar burada da --yes olmadan yalnızca ne yapacağını söyler; `open <sayfa>` pencereyi değiştirir."""
import html
import re
import shlex
import threading

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout

from ..config import prefs
from ..i18n import t
from ..theme import color
from . import Chip, IconButton, IconLabel

LOCAL = ("clear", "cls", "exit", "close")


def mono_font():
    f = QFont()
    f.setFamilies(["Cascadia Mono", "Consolas", "Courier New"])
    f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPointSizeF(9.5)
    return f


def split(text):
    """Windows yollarını bozmadan böl: tırnaklar gruplar, ters bölü korunur."""
    try:
        parts = shlex.split(text, posix=False)
    except ValueError:
        parts = text.split()
    out = [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]
    if out and out[0].lower() in ("mergen", "mergen-cli", "mergen.exe", "mergen-cli.exe"):
        out = out[1:]
    return out


def words_for(commands):
    """{komut: [alt sözcük / seçenek]} — kullanım metninden (saf)."""
    out = {}
    for cmd, (usage, _tr, _en) in commands.items():
        rest = usage[len(cmd):]
        subs = [w for w in re.findall(r"(?<![\w<-])([a-z][a-z_-]+)(?![\w>])", rest) if w not in ("yes",)]
        flags = re.findall(r"--[a-z][a-z-]*", rest)
        out[cmd] = list(dict.fromkeys(subs + flags))
    return out


def complete(text, commands):
    """→ (yeni metin, adaylar) — son sözcüğü tamamlar (saf)."""
    toks = text.split(" ")
    last = toks[-1]
    if len(toks) == 1:
        pool = list(commands) + list(LOCAL[:1])
    else:
        pool = words_for(commands).get(toks[0].lower(), [])
    cands = [w for w in pool if w.startswith(last.lower())]
    if not cands:
        return text, []
    if len(cands) == 1:
        toks[-1] = cands[0]
        return " ".join(toks) + " ", cands
    pre = cands[0]
    for c in cands[1:]:
        while not c.startswith(pre):
            pre = pre[:-1]
    toks[-1] = pre if len(pre) > len(last) else last
    return " ".join(toks), cands


class _Bridge(QObject):
    line = pyqtSignal(str)
    done = pyqtSignal(int, str)


class ConsoleDrawer(QFrame):
    def __init__(self, window, parent=None):
        super().__init__(parent)
        self.win = window
        self.setObjectName("ConsoleDrawer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.busy = False
        self._cancel = None
        self.history = list(prefs.get("console_history") or [])[-100:]
        self.hpos = len(self.history)
        self.bridge = _Bridge()
        self.bridge.line.connect(self._line)
        self.bridge.done.connect(self._done)

        v = QVBoxLayout(self)
        v.setContentsMargins(16, 8, 12, 10)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(IconLabel("terminal", 18, "text2"))
        title = QLabel(t("console"))
        title.setObjectName("SectionHead")
        head.addWidget(title)
        head.addSpacing(8)
        self.page_cmd = QPushButton()
        self.page_cmd.setObjectName("LinkBtn")
        self.page_cmd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.page_cmd.setToolTip(t("console_page_tip"))
        self.page_cmd.clicked.connect(self._use_page_cmd)
        head.addWidget(self.page_cmd)
        self.copy_btn = IconButton("copy", t("console_copy_cli"), 28, 16, "text2")
        self.copy_btn.clicked.connect(self.copy_page_cmd)
        head.addWidget(self.copy_btn)
        head.addStretch(1)
        self.stop_btn = Chip(t("console_stop"), checkable=False)
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.hide()
        head.addWidget(self.stop_btn)
        clear = IconButton("delete", t("console_clear"), 30, 18, "text2")
        clear.clicked.connect(self.clear)
        head.addWidget(clear)
        close = IconButton("close", t("console_close"), 30, 18, "text2")
        close.clicked.connect(self.win.toggle_console)
        head.addWidget(close)
        v.addLayout(head)

        self.out = QPlainTextEdit()
        self.out.setObjectName("ConsoleOut")
        self.out.setReadOnly(True)
        self.out.setFont(mono_font())
        self.out.setMaximumBlockCount(5000)
        self.out.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        v.addWidget(self.out, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        prompt = QLabel("mergen ›")
        prompt.setObjectName("ConsolePrompt")
        prompt.setFont(mono_font())
        row.addWidget(prompt)
        self.edit = QLineEdit()
        self.edit.setObjectName("ConsoleIn")
        self.edit.setFont(mono_font())
        self.edit.setPlaceholderText(t("console_hint"))
        self.edit.returnPressed.connect(self.submit)
        self.edit.installEventFilter(self)
        row.addWidget(self.edit, 1)
        v.addLayout(row)

        self._tick = QTimer(self, interval=1000, timeout=self.refresh_page_cmd)
        self.refresh_page_cmd()
        self._line(t("console_welcome"), muted=True)

    # ---------------------------------------------------------------- sayfanın komutu
    def current_cmd(self):
        from .. import nav
        key = self.win.current
        p = self.win.pages.get(key)
        tab = getattr(p, "current", None) if p is not None and getattr(p, "TABS", None) else None
        return nav.cli_for(key, tab if isinstance(tab, str) else None)

    def refresh_page_cmd(self):
        cmd = self.current_cmd()
        self.page_cmd.setVisible(bool(cmd))
        self.copy_btn.setVisible(bool(cmd))
        if cmd and self.page_cmd.text() != cmd:
            self.page_cmd.setText(cmd)

    def _use_page_cmd(self):
        cmd = self.current_cmd()
        if cmd:
            self.edit.setText(cmd[len("mergen "):])
            self.edit.setFocus()
            i = self.edit.text().find("<")
            if i >= 0:
                self.edit.setSelection(i, self.edit.text().find(">", i) + 1 - i)

    def copy_page_cmd(self):
        cmd = self.current_cmd()
        if cmd:
            QGuiApplication.clipboard().setText(cmd)
            self._line(t("console_copied", cmd=cmd), muted=True)
        return cmd

    # ---------------------------------------------------------------- görünürlük
    def showEvent(self, e):
        super().showEvent(e)
        self.refresh_page_cmd()
        self._tick.start()
        QTimer.singleShot(0, self.edit.setFocus)

    def hideEvent(self, e):
        self._tick.stop()
        super().hideEvent(e)

    # ---------------------------------------------------------------- çıktı
    def _line(self, text, muted=False):
        if muted:
            self.out.appendHtml(f"<span style='color:{color('text2')}'>{html.escape(text).replace(chr(10), '<br>')}</span>")
        else:
            self.out.appendPlainText(text)
        sb = self.out.verticalScrollBar()
        sb.setValue(sb.maximum())

    def clear(self):
        self.out.clear()

    # ---------------------------------------------------------------- giriş
    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k == Qt.Key.Key_Tab:
                from .. import cli
                new, cands = complete(self.edit.text(), cli.COMMANDS)
                self.edit.setText(new)
                if len(cands) > 1:
                    self._line("  ".join(cands), muted=True)
                return True
            if k in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.history:
                self.hpos = max(0, min(len(self.history), self.hpos + (-1 if k == Qt.Key.Key_Up else 1)))
                self.edit.setText(self.history[self.hpos] if self.hpos < len(self.history) else "")
                return True
            if k == Qt.Key.Key_Escape:
                if self.busy:
                    self.stop()
                else:
                    self.win.toggle_console()
                return True
            if k == Qt.Key.Key_C and e.modifiers() & Qt.KeyboardModifier.ControlModifier and self.busy \
                    and not self.edit.hasSelectedText():
                self.stop()
                return True
        return super().eventFilter(obj, e)

    def submit(self):
        text = self.edit.text().strip()
        if not text:
            return
        if self.busy:
            self._line(t("console_busy"), muted=True)
            return
        self.edit.clear()
        if not self.history or self.history[-1] != text:
            self.history.append(text)
            prefs.set("console_history", self.history[-100:])
        self.hpos = len(self.history)
        self.run(text)

    def run(self, text):
        """Komutu çalıştırır (test ve palet de kullanır). → başladıysa True."""
        argv = split(text)
        self._line("› mergen " + " ".join(argv), muted=True)
        if not argv:
            return False
        head = argv[0].lower()
        if head in ("clear", "cls"):
            self.clear()
            return False
        if head in ("exit", "close"):
            self.win.toggle_console()
            return False
        if head == "open" and len(argv) > 1:          # pencerenin kendisi: yeni süreç açmadan sekmeye geç
            if argv[1] in self.win.nav:
                self.win.open_page(argv[1], argv[2] if len(argv) > 2 else None)
                return False
        self.busy = True
        self.stop_btn.show()
        self._cancel = threading.Event()
        cancel = self._cancel
        bridge = self.bridge

        def work():
            from .. import cli
            cli._local.stream = bridge.line.emit
            cli._local.cancel = cancel
            try:
                code, out = cli.run(argv)
            except BaseException as e:  # noqa: BLE001
                code, out = 1, f"{type(e).__name__}: {e}"
            finally:
                cli._local.stream = None
                cli._local.cancel = None
            try:
                bridge.done.emit(code, out or "")
            except RuntimeError:        # pencere kapandı
                pass
        threading.Thread(target=work, daemon=True, name="mergen-console").start()
        return True

    def stop(self):
        if self._cancel is not None:
            self._cancel.set()
            self._line(t("console_stopping"), muted=True)

    def _done(self, code, out):
        if out:
            self._line(out)
        if code == 3:
            self._line(t("console_needs_yes"), muted=True)
        elif code not in (0,):
            self._line(t("console_exit", code=code), muted=True)
        self.busy = False
        self._cancel = None
        self.stop_btn.hide()
