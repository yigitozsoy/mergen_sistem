"""'•••' › Claude'a MCP olarak ekle: ne yazılacağını gösterir, kullanıcı hedefleri seçip "Ekle"ye basınca uygular.

Claude Desktop yapılandırmasına `.bak-mergen` yedeğiyle yazılır; Claude Code'a `claude mcp add --scope user` ile
eklenir (Claude Code kendi dosyasını yazar). İşlem arka planda; bitince sonuç aynı pencerede."""
import threading

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from .. import mcp_setup as ms
from ..i18n import t

NAMES = {"desktop": "Claude Desktop", "code": "Claude Code"}


class _Bridge(QObject):
    done = pyqtSignal(list)


class McpDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("mcp_title"))
        self.setMinimumWidth(620)
        st = ms.status()
        self.entry = st["entry"]
        v = QVBoxLayout(self)
        v.setSpacing(10)
        intro = QLabel(t("mcp_intro"))
        intro.setWordWrap(True)
        v.addWidget(intro)
        cmd = QPlainTextEdit(st["command"] + ("\n" + "\n".join(f"{k}={val}" for k, val in self.entry.get("env", {}).items())
                                              if self.entry.get("env") else ""))
        cmd.setReadOnly(True)
        cmd.setObjectName("MonoBox")
        cmd.setFixedHeight(76)
        v.addWidget(cmd)
        self.boxes = {}
        for x in st["targets"]:
            state = x["state"]
            cb = QCheckBox(f"{NAMES[x['target']]} — {t('mcp_state_' + state)}")
            cb.setEnabled(state in ("absent", "different"))
            cb.setChecked(state in ("absent", "different"))
            cb.setToolTip(x.get("path") or "")
            v.addWidget(cb)
            self.boxes[x["target"]] = cb
            if x["target"] == "code" and state == "no_cli":
                hint = QLabel(t("mcp_code_manual"))
                hint.setObjectName("Secondary")
                hint.setWordWrap(True)
                v.addWidget(hint)
                man = QPlainTextEdit(" ".join(_quote(a) for a in ms.code_add_argv(self.entry)))
                man.setReadOnly(True)
                man.setObjectName("MonoBox")
                man.setFixedHeight(76)
                v.addWidget(man)
        note = QLabel(t("mcp_note"))
        note.setObjectName("Secondary")
        note.setWordWrap(True)
        v.addWidget(note)
        self.result = QLabel("")
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result.hide()
        v.addWidget(self.result)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel = QPushButton(t("cancel"))
        self.cancel.clicked.connect(self.reject)
        row.addWidget(self.cancel)
        self.ok = QPushButton(t("mcp_add"))
        self.ok.setObjectName("Primary")
        self.ok.clicked.connect(self.apply)
        row.addWidget(self.ok)
        v.addLayout(row)
        self.ok.setEnabled(any(b.isEnabled() for b in self.boxes.values()))
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)

    def chosen(self):
        return [k for k, b in self.boxes.items() if b.isEnabled() and b.isChecked()]

    def apply(self):
        want = self.chosen()
        if not want:
            return
        self.ok.setEnabled(False)
        entry, bridge = self.entry, self.bridge

        def work():
            out = []
            for k in want:
                try:
                    if k == "desktop":
                        ms.desktop_apply(entry)
                    else:
                        ms.code_apply(entry)
                    out.append((k, None))
                except Exception as e:  # noqa: BLE001
                    out.append((k, str(e)))
            try:
                bridge.done.emit(out)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True, name="mergen-mcp-setup").start()

    def _done(self, res):
        lines = [f"{NAMES[k]}: " + (t("mcp_added") if err is None else t("mcp_failed", e=err)) for k, err in res]
        if any(err is None for _k, err in res):
            lines.append(t("mcp_restart"))
        self.result.setText("\n".join(lines))
        self.result.show()
        self.cancel.setText(t("close"))
        for k, err in res:
            if err is None:
                self.boxes[k].setChecked(False)
                self.boxes[k].setEnabled(False)
        self.ok.setEnabled(any(b.isEnabled() for b in self.boxes.values()))


def _quote(a):
    return f'"{a}"' if " " in a else a
