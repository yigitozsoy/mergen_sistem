"""Sekme 7 — Windows ayarları (Chris Titus Tech WinUtil'den uyarlandı, MIT; veri mergen/winutil/data).

Alt sekmeler: Ayarlar (Önerilen / Gelişmiş / Performans), Tercihler (anlık anahtarlar), Uygulamalar (winget),
Yerleşik uygulamalar (Store debloat), Güncellemeler, Özellikler ve düzeltmeler, DNS.

Hiçbir şey varsayılan seçili gelmez. Her işlem önce tam değişiklik listesini gösterip onay ister; kayıt / servis
değişikliklerinin gerçek eski değerleri uygulamadan önce kaydedilir (Geri al). Yönetici isteyenler tek UAC'lı
yükseltilmiş PowerShell'de çalışır, çıktı alttaki günlükte canlı görünür."""
import os
import threading

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QStackedWidget,
                             QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from ..config import log_error, prefs
from .. import actions as uiact
from ..i18n import t
from ..widgets import Chip
from .base import Page

IdRole = Qt.ItemDataRole.UserRole + 1


def _pill(text, slot=None, tip=None):
    b = QPushButton(text)
    b.setObjectName("Pill")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(lambda _c=False: slot())
    return b


def _secondary(text, wrap=True):
    lbl = QLabel(text)
    lbl.setObjectName("Secondary")
    lbl.setWordWrap(wrap)
    return lbl


def _head(text):
    lbl = QLabel(text)
    lbl.setObjectName("CardTitle")
    return lbl


def _tree(headers, widths):
    tr = QTreeWidget()
    tr.setObjectName("DataView")
    tr.setHeaderLabels(headers)
    tr.setRootIsDecorated(True)
    tr.setUniformRowHeights(True)
    tr.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tr.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    for i, w in enumerate(widths):
        tr.setColumnWidth(i, w)
    return tr


def _state_text(st):
    if st is True:
        return t("tw_applied")
    if st is False:
        return t("tw_not_applied")
    return "—" if st is None else str(st)


def _checked(tree):
    out = []

    def walk(it):
        for i in range(it.childCount()):
            c = it.child(i)
            if c.childCount():
                walk(c)
            elif c.checkState(0) == Qt.CheckState.Checked and c.data(0, IdRole):
                out.append(c.data(0, IdRole))
    walk(tree.invisibleRootItem())
    return out


def _leaves(tree):
    out = []

    def walk(it):
        for i in range(it.childCount()):
            c = it.child(i)
            if c.childCount():
                walk(c)
            elif c.data(0, IdRole):
                out.append(c)
    walk(tree.invisibleRootItem())
    return out


class _Bridge(QObject):
    line = pyqtSignal(str)
    done = pyqtSignal(object, object)


# ================================================================================================ önizleme
class PreviewDialog(QDialog):
    """Ne değişecek: tam liste + (isteğe bağlı) sistem geri yükleme noktası."""

    def __init__(self, parent, title, intro, lines, restore=True, ok_text=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 460)
        v = QVBoxLayout(self)
        lbl = QLabel(intro)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        box = QPlainTextEdit("\n".join(lines) or t("tw_nothing"))
        box.setReadOnly(True)
        box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        f = box.font()
        f.setFamily("Consolas")
        box.setFont(f)
        v.addWidget(box, 1)
        self.rp = QCheckBox(t("tw_restore_point"))
        self.rp.setChecked(not prefs.get("tw_restore_done", False))
        self.rp.setVisible(restore)
        v.addWidget(self.rp)
        legend = _secondary(t("tw_legend"))
        v.addWidget(legend)
        bb = QDialogButtonBox()
        bb.addButton(ok_text or t("tw_apply"), QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(t("cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def restore_point(self):
        return self.rp.isVisible() and self.rp.isChecked()


def step_lines(steps):
    tag = {"reg": "kayıt", "svc": "servis", "script": "betik", "explorer": "explorer", "raw": "betik"}
    out = []
    for s in steps:
        if getattr(s, "skip", None):
            out.append(f"  [atlanır] {s.describe()}")
            continue
        out.append(f"  [{tag.get(s.kind, s.kind)}{' *' if s.admin else ''}] {s.describe()}")
        if s.kind in ("script", "raw") and len(s.text.strip().splitlines()) > 1:
            out += ["        " + ln for ln in s.text.strip().splitlines()]
    return out


# ================================================================================================ alt sekmeler
class SubTab(QWidget):
    key = ""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.loaded = False
        self._bridge = _Bridge()
        self._bridge.done.connect(self._loaded)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(8)
        self.build()

    def build(self):
        pass

    def ensure_loaded(self):
        if not self.loaded:
            self.load()

    def load(self):
        """collect() arka planda; sonuç fill()'e."""
        self.loaded = True

        def run():
            from ..collect import wmi
            try:
                with wmi.com_thread():
                    data = self.collect()
                self._bridge.done.emit(data, None)
            except Exception as e:
                log_error(f"tweaks/{self.key}: {e!r}")
                self._bridge.done.emit(None, str(e))
        threading.Thread(target=run, name="mergen-tw-" + self.key, daemon=True).start()

    def _loaded(self, data, err):
        if err:
            self.page.log(t("load_failed", msg=err))
            return
        self.fill(data)

    def collect(self):
        return None

    def fill(self, data):
        pass

    def set_filter(self, text):
        tree = getattr(self, "tree", None)
        if tree is None:
            return
        q = text.strip().casefold()
        for it in _leaves(tree):
            hay = " ".join(it.text(i) for i in range(tree.columnCount())) + " " + str(it.data(0, IdRole))
            it.setHidden(bool(q) and q not in hay.casefold())


# ------------------------------------------------------------------------------------------------ ayarlar
class TweaksTab(SubTab):
    key = "tweaks"
    GROUPS = ("essential", "advanced", "performance", "other")

    def build(self):
        bar = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.addItem(t("tw_preset_pick"), None)
        self.preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.preset.setMinimumWidth(190)
        bar.addWidget(self.preset)
        bar.addWidget(_pill(t("tw_clear"), self.clear))
        bar.addStretch(1)
        self.status = _secondary("", wrap=False)
        bar.addWidget(self.status)
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("tw_undo_selected"), self.undo))
        self.btn_apply = _pill(t("tw_apply_selected"), self.apply)
        bar.addWidget(self.btn_apply)
        self.v.addLayout(bar)
        self.tree = _tree([t("col_name"), t("col_state"), t("col_desc")], [330, 130, 400])
        self.tree.itemChanged.connect(lambda *_: self._count())
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.details(it))
        self.tree.customContextMenuRequested.connect(self._menu)
        self.v.addWidget(self.tree, 1)
        self.preset.activated.connect(self._preset)

    def collect(self):
        from ..winutil import engine
        rows = []
        recs = engine.undo_records()
        for tw in engine.tweaks():
            if tw.kind in ("toggle", "combo") or tw.action or tw.group == "preferences":
                continue
            try:
                st = engine.state(tw)
            except Exception:
                st = None
            rows.append((tw, st, tw.id in recs))
        return rows, {k: v for k, v in engine.presets().items() if k != "AppxDefault"}

    def fill(self, data):
        rows, presets = data
        if self.preset.count() == 1:
            for k in presets:
                self.preset.addItem(t("tw_preset", name=k), presets[k])
        self.tree.blockSignals(True)
        self.tree.clear()
        groups = {}
        for g in self.GROUPS:
            gi = QTreeWidgetItem([t("tw_group_" + g)])
            f = gi.font(0)
            f.setBold(True)
            gi.setFont(0, f)
            gi.setFlags(Qt.ItemFlag.ItemIsEnabled)
            groups[g] = gi
        for tw, st, saved in rows:
            it = QTreeWidgetItem([tw.name, _state_text(st) + (" · " + t("tw_saved") if saved else ""),
                                  tw.desc.replace("\n", " ")])
            it.setData(0, IdRole, tw.id)
            it.setToolTip(2, tw.desc)
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
            if tw.blocked:
                flags &= ~Qt.ItemFlag.ItemIsUserCheckable
                it.setText(1, t("tw_blocked"))
                it.setToolTip(0, t(tw.blocked))
            it.setFlags(flags)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            groups.get(tw.group, groups["other"]).addChild(it)
        for g, gi in groups.items():
            if gi.childCount():
                self.tree.addTopLevelItem(gi)
                gi.setExpanded(g != "advanced")
        self.tree.blockSignals(False)
        self.set_filter(self.page.filter_text)
        self._count()

    def _count(self):
        n = len(_checked(self.tree))
        self.status.setText(t("tw_n_selected", n=n) if n else "")

    def clear(self):
        for it in _leaves(self.tree):
            it.setCheckState(0, Qt.CheckState.Unchecked)
        self.preset.setCurrentIndex(0)

    def _preset(self, idx):
        ids = set(self.preset.itemData(idx) or [])
        if not ids:
            return
        for it in _leaves(self.tree):
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                it.setCheckState(0, Qt.CheckState.Checked if it.data(0, IdRole) in ids else Qt.CheckState.Unchecked)
        adv = [i for i in range(self.tree.topLevelItemCount())]
        for i in adv:
            gi = self.tree.topLevelItem(i)
            if any(gi.child(j).checkState(0) == Qt.CheckState.Checked for j in range(gi.childCount())):
                gi.setExpanded(True)

    def apply(self):
        from ..winutil import engine
        ids = _checked(self.tree)
        if not ids:
            self.page.log(t("tw_pick_first"))
            return
        try:
            steps = [s for i in ids for s in engine.plan(i)]
        except Exception as e:
            self.page.log(str(e))
            return
        names = [engine.tweak(i).name for i in ids]
        self.page.run_steps(t("tw_apply_title"), t("tw_apply_intro", names=", ".join(names)), steps,
                            lambda rp: engine.apply(ids, restore_point=rp), after=self.load,
                            rp_text="mergen: " + ", ".join(names))

    def undo(self):
        from ..winutil import engine
        ids = _checked(self.tree)
        if not ids:
            it = self.tree.currentItem()
            ids = [it.data(0, IdRole)] if it and it.data(0, IdRole) else []
        if not ids:
            self.page.log(t("tw_pick_first"))
            return
        steps = [s for i in ids for s in engine.plan(i, undo=True)]
        self.page.run_steps(t("tw_undo_title"), t("tw_undo_intro"), steps, lambda rp: engine.undo(ids),
                            after=self.load, restore=False, ok_text=t("tw_undo"))

    def details(self, it):
        tid = it.data(0, IdRole)
        if not tid:
            return
        from ..winutil import cli as wcli
        try:
            text = wcli.run(["show", tid], False)
        except Exception as e:
            text = str(e)
        PreviewDialog(self, it.text(0), "", text.split("\n"), restore=False, ok_text=t("close")).exec()

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it or not it.data(0, IdRole):
            return
        m = QMenu(self)
        m.addAction(t("tw_details")).triggered.connect(lambda: self.details(it))
        m.exec(self.tree.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------------------------------------ tercihler
class PrefsTab(SubTab):
    key = "prefs"

    def build(self):
        self.v.addWidget(_secondary(t("tw_prefs_hint")))
        self.tree = _tree([t("col_name"), t("col_state"), t("col_desc")], [330, 170, 420])
        self.tree.setRootIsDecorated(False)
        self.tree.itemChanged.connect(self._changed)
        self.v.addWidget(self.tree, 1)
        self._busy = False

    def collect(self):
        from ..winutil import engine
        out = []
        for tw in engine.tweaks():
            if tw.kind not in ("toggle", "combo") or tw.action:
                continue
            try:
                st = engine.state(tw)
            except Exception:
                st = None
            out.append((tw, st))
        return out

    def fill(self, rows):
        self._busy = True
        self.tree.clear()
        for tw, st in rows:
            it = QTreeWidgetItem([tw.name, "", tw.desc.replace("\n", " ")])
            it.setData(0, IdRole, tw.id)
            it.setToolTip(2, tw.desc)
            self.tree.addTopLevelItem(it)
            if tw.kind == "toggle":
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(1, Qt.CheckState.Checked if st else Qt.CheckState.Unchecked)
                it.setText(1, t("on") if st else t("off"))
            else:
                cb = QComboBox()
                cb.setFixedHeight(22)
                cb.addItems(tw.combo_items)
                cb.setCurrentIndex(tw.combo_items.index(st) if st in tw.combo_items else -1)
                cb.activated.connect(lambda _i, tid=tw.id, c=cb: self._combo(tid, c.currentText()))
                self.tree.setItemWidget(it, 1, cb)
        self._busy = False
        self.set_filter(self.page.filter_text)

    def _changed(self, it, col):
        if self._busy or col != 1:
            return
        from ..winutil import engine
        tid = it.data(0, IdRole)
        on = it.checkState(1) == Qt.CheckState.Checked
        self._busy = True
        it.setCheckState(1, Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)   # onaydan sonra yenilenir
        self._busy = False
        tw = engine.tweak(tid)
        steps = engine.plan(tw, undo=not on)
        fn = (lambda rp: engine.apply([tid], restore_point=rp)) if on else (lambda rp: engine.undo([tid]))
        self.page.run_steps(tw.name, t("tw_toggle_intro", name=tw.name, state=t("on") if on else t("off")), steps,
                            fn, after=self.load, restore=False)

    def _combo(self, tid, option):
        from ..winutil import engine
        tw = engine.tweak(tid)
        try:
            steps = engine.plan(tw, option=option)
        except ValueError as e:
            self.page.log(str(e))
            return
        self.page.run_steps(tw.name, t("tw_toggle_intro", name=tw.name, state=option), steps,
                            lambda rp: engine.apply([tid], {tid: option}), after=self.load, restore=False)


# ------------------------------------------------------------------------------------------------ sağ tık menüsü
class ContextTab(SubTab):
    key = "context"

    def build(self):
        bar = QHBoxLayout()
        self.cb_classic = QCheckBox(t("ctx_classic"))
        self.cb_classic.setToolTip(t("ctx_classic_tip"))
        self.cb_classic.clicked.connect(self._classic)
        bar.addWidget(self.cb_classic)
        bar.addStretch(1)
        self.status = _secondary("", wrap=False)
        bar.addWidget(self.status)
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("ctx_restart_explorer"), self._restart))
        self.btn_apply = _pill(t("ctx_apply"), self.apply)
        bar.addWidget(self.btn_apply)
        self.v.addLayout(bar)
        self.v.addWidget(_secondary(t("ctx_hint")))
        self.tree = _tree([t("col_name"), t("col_state"), t("ctx_col_command")], [340, 110, 480])
        self.tree.itemChanged.connect(self._changed)
        self.v.addWidget(self.tree, 1)
        self.items = {}
        self._busy = False

    def collect(self):
        from ..winutil import contextmenu
        return contextmenu.scan(), contextmenu.classic_menu()

    def fill(self, data):
        items, classic = data
        self.cb_classic.setChecked(classic)
        self._busy = True
        self.tree.clear()
        self.items = {}
        groups = {}
        for it in items:
            gi = groups.get(it["loc_key"])
            if gi is None:
                gi = groups[it["loc_key"]] = QTreeWidgetItem([t(it["loc_key"])])
                gi.setFlags(Qt.ItemFlag.ItemIsEnabled)
                f = gi.font(0)
                f.setBold(True)
                gi.setFont(0, f)
                self.tree.addTopLevelItem(gi)
                gi.setExpanded(True)
            row = QTreeWidgetItem([it["label"] or it["name"], "", it.get("command") or ""])
            row.setData(0, IdRole, it["id"])
            row.setToolTip(0, f"{it['name']}  ({it.get('path') or it.get('clsid') or ''})")
            row.setToolTip(2, it.get("command") or "")
            row.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(1, Qt.CheckState.Checked if it["enabled"] else Qt.CheckState.Unchecked)
            row.setText(1, t("ctx_shown") if it["enabled"] else t("ctx_hidden"))
            gi.addChild(row)
            self.items[it["id"]] = it
        self._busy = False
        self.set_filter(self.page.filter_text)
        self._count()

    def _pending(self):
        out = []
        for row in _leaves(self.tree):
            it = self.items.get(row.data(0, IdRole))
            on = row.checkState(1) == Qt.CheckState.Checked
            if it and on != it["enabled"]:
                out.append((it, on))
        return out

    def _count(self):
        n = len(self._pending())
        self.btn_apply.setEnabled(bool(n))
        self.status.setText(t("ctx_n_pending", n=n) if n else "")

    def _changed(self, row, col):
        if self._busy or col != 1:
            return
        it = self.items.get(row.data(0, IdRole))
        if not it:
            return
        on = row.checkState(1) == Qt.CheckState.Checked
        f = row.font(0)
        f.setItalic(on != it["enabled"])
        self._busy = True
        row.setFont(0, f)
        row.setText(1, t("ctx_shown") if on else t("ctx_hidden"))
        self._busy = False
        self._count()

    def apply(self):
        from ..winutil import contextmenu
        pend = self._pending()
        if not pend:
            return
        steps = [s for it, on in pend for s in contextmenu.steps_for(it, on)]

        def done_restart():
            self.load()
            if actions_confirm(self, t("ctx_restart_explorer"), t("ctx_restart_q")):
                contextmenu.restart_explorer()
        self.page.run_steps(t("page_tweaks") + " — " + t("tw_sub_context"), t("ctx_apply_intro"), steps,
                            lambda rp: contextmenu.set_enabled(pend), after=done_restart, restore=False)

    def _classic(self, on):
        from ..winutil import contextmenu
        self.cb_classic.setChecked(not on)
        reg = r"HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32"
        text = t("ctx_classic_on") if on else t("ctx_classic_off")
        if not actions_confirm(self, t("ctx_classic"), text + "\n\n" + reg):
            return
        try:
            contextmenu.set_classic_menu(on)
        except OSError as e:
            self.page.log(str(e))
            return
        self.cb_classic.setChecked(contextmenu.classic_menu())
        self.page.log(t("ctx_classic") + ": " + (t("on") if on else t("off")))
        if actions_confirm(self, t("ctx_restart_explorer"), t("ctx_restart_q")):
            contextmenu.restart_explorer()

    def _restart(self):
        from ..winutil import contextmenu
        if actions_confirm(self, t("ctx_restart_explorer"), t("ctx_restart_q")):
            contextmenu.restart_explorer()


def _open_url(url):
    from .. import actions
    return actions.open_url(url)


def actions_confirm(parent, title, text):
    from .. import actions
    return actions.confirm(parent, title, text, t("ok"), destructive=False)


# ------------------------------------------------------------------------------------------------ winget
class AppsTab(SubTab):
    key = "apps"

    def build(self):
        bar = QHBoxLayout()
        self.status = _secondary(t("tw_winget_loading"), wrap=False)
        bar.addWidget(self.status, 1)
        bar.addWidget(_pill(t("tw_clear"), lambda: [i.setCheckState(0, Qt.CheckState.Unchecked)
                                                     for i in _leaves(self.tree)]))
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("tw_uninstall"), lambda: self.run("uninstall")))
        bar.addWidget(_pill(t("tw_upgrade"), lambda: self.run("upgrade")))
        bar.addWidget(_pill(t("tw_install"), lambda: self.run("install")))
        self.v.addLayout(bar)
        self.tree = _tree([t("col_name"), t("col_state"), t("col_desc")], [280, 110, 460])
        self.tree.itemChanged.connect(lambda *_: self._count())
        self.tree.customContextMenuRequested.connect(self._menu)
        self.v.addWidget(self.tree, 1)

    def collect(self):
        from ..winutil import actions
        return actions.apps(), actions.winget_installed()

    def fill(self, data):
        apps, installed = data
        self.tree.blockSignals(True)
        self.tree.clear()
        self.n_installed = 0
        cats = {}
        for a in sorted(apps, key=lambda a: (a["category"] or "", a["name"].casefold())):
            if not a["winget"]:
                continue
            gi = cats.get(a["category"])
            if gi is None:
                gi = cats[a["category"]] = QTreeWidgetItem([a["category"] or "—"])
                gi.setFlags(Qt.ItemFlag.ItemIsEnabled)
                f = gi.font(0)
                f.setBold(True)
                gi.setFont(0, f)
                self.tree.addTopLevelItem(gi)
            have = installed is not None and a["winget"].lower() in installed
            self.n_installed += have
            gi.setData(1, IdRole, (gi.data(1, IdRole) or 0) + have)
            it = QTreeWidgetItem([a["name"], t("tw_installed") if have else "", a["desc"] or ""])
            it.setData(0, IdRole, a["winget"])
            it.setData(1, IdRole, a["link"])
            it.setToolTip(0, a["winget"])
            it.setToolTip(2, a["desc"] or "")
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            gi.addChild(it)
        for gi in cats.values():
            n = gi.data(1, IdRole) or 0
            gi.setText(1, t("tw_n_installed", n=n) if n else "")
        self.tree.blockSignals(False)
        self.no_winget = installed is None
        self.set_filter(self.page.filter_text)
        self._count()

    def _count(self):
        if getattr(self, "no_winget", False):
            self.status.setText(t("tw_no_winget"))
            return
        n = len(_checked(self.tree))
        self.status.setText(t("tw_n_selected", n=n) if n else
                            t("tw_winget_hint", n=len(_leaves(self.tree)), k=self.n_installed))

    def run(self, op):
        from ..winutil import actions
        ids = _checked(self.tree)
        if not ids:
            self.page.log(t("tw_pick_first"))
            return
        if getattr(self, "no_winget", False):
            _open_url(actions.LINKS["winget"])
            return
        lines = [" ".join(actions.winget_cmd(op, i)[1:]) for i in ids]
        dlg = PreviewDialog(self, t("tw_" + op), t("tw_winget_intro"), lines, restore=False, ok_text=t("tw_" + op))
        if not dlg.exec():
            return
        self.page.run_func(lambda emit: actions.run_winget(op, ids, emit), after=self.load,
                           title=t("tw_" + op))

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it or not it.data(0, IdRole):
            return
        m = QMenu(self)
        link = it.data(1, IdRole)
        a = m.addAction(t("tw_homepage"))
        a.setEnabled(bool(link))
        a.triggered.connect(lambda: _open_url(link))
        m.exec(self.tree.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------------------------------------ yerleşik uygulamalar
class AppxTab(SubTab):
    key = "appx"

    def build(self):
        bar = QHBoxLayout()
        bar.addWidget(_secondary(t("tw_appx_hint")), 1)
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("tw_remove_selected"), self.remove))
        self.v.addLayout(bar)
        self.tree = _tree([t("col_name"), t("col_state"), t("tw_col_package")], [300, 120, 380])
        self.tree.setRootIsDecorated(False)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.v.addWidget(self.tree, 1)

    def collect(self):
        from ..winutil import actions
        return actions.appx_list()

    def fill(self, rows):
        self.tree.clear()
        for r in sorted(rows, key=lambda r: (not r["installed"], r["name"].casefold())):
            it = QTreeWidgetItem([r["name"], t("tw_installed") if r["installed"] else t("tw_not_installed"),
                                  r["package"]])
            it.setData(0, IdRole, r["package"])
            it.setData(1, IdRole, r["store_id"])
            it.setToolTip(0, r["desc"] or "")
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if r["installed"]:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
            it.setFlags(flags)
            if r["installed"]:
                it.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(it)
        self.set_filter(self.page.filter_text)

    def remove(self):
        from ..winutil import actions
        ids = _checked(self.tree)
        if not ids:
            self.page.log(t("tw_pick_first"))
            return
        dlg = PreviewDialog(self, t("tw_remove_selected"), t("tw_appx_intro"),
                            [f"  Get-AppxPackage -Name '{p}' | Remove-AppxPackage" for p in ids], restore=False,
                            ok_text=t("tw_remove"))
        if not dlg.exec():
            return

        def job(emit):
            res = actions.remove_appx(ids)
            for p, ok, out in res:
                emit(("✓ " if ok else "✗ ") + p + ("" if ok else "  " + out[-300:]))
            return res
        self.page.run_func(job, after=self.load, title=t("tw_remove_selected"))

    def _menu(self, pos):
        from ..winutil import actions
        it = self.tree.itemAt(pos)
        if not it:
            return
        url = actions.store_url(it.data(1, IdRole))
        m = QMenu(self)
        a = m.addAction(t("tw_open_store"))
        a.setEnabled(bool(url))
        a.triggered.connect(lambda: _open_url(url))
        m.exec(self.tree.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------------------------------------ güncellemeler
class UpdatesTab(SubTab):
    key = "updates"
    MODES = (("default", "updates_default"), ("security", "updates_security"), ("disabled", "updates_disable"))

    def build(self):
        self.current = _head("")
        self.v.addWidget(self.current)
        self.v.addSpacing(6)
        self.buttons = {}
        for mode, aid in self.MODES:
            row = QHBoxLayout()
            b = _pill(t("tw_upd_" + mode), lambda a=aid, m=mode: self.set_mode(a, m))
            b.setMinimumWidth(200)
            row.addWidget(b)
            row.addWidget(_secondary(t("tw_upd_" + mode + "_desc")), 1)
            self.buttons[mode] = b
            self.v.addLayout(row)
        self.v.addStretch(1)

    def collect(self):
        from ..winutil import actions
        return actions.update_mode()

    def fill(self, mode):
        self.current.setText(t("tw_upd_now", mode=t("tw_upd_" + mode)))
        for m, b in self.buttons.items():
            b.setEnabled(m != mode)

    def set_mode(self, aid, mode):
        from ..winutil import actions
        steps = actions.action_steps(aid)
        intro = t("tw_upd_intro", mode=t("tw_upd_" + mode)) + ("\n\n" + t("tw_upd_disable_warn")
                                                                if mode == "disabled" else "")
        self.page.run_steps(t("tw_upd_" + mode), intro, steps, lambda rp: actions.run_action(aid, rp),
                            after=self.load, rp_text="mergen: Windows Update " + mode)


# ------------------------------------------------------------------------------------------------ özellikler / düzeltmeler
class FixesTab(SubTab):
    key = "fixes"
    FIXES = ("fix_repair", "fix_update", "fix_network", "fix_ntp", "ultperf_add", "ultperf_remove", "ssh_server")

    def build(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(8)
        # özellikler
        head = QHBoxLayout()
        head.addWidget(_head(t("tw_features")), 1)
        head.addWidget(_pill(t("tw_enable_selected"), lambda: self.features(False)))
        head.addWidget(_pill(t("tw_disable_selected"), lambda: self.features(True)))
        v.addLayout(head)
        self.tree = _tree([t("col_name"), t("col_state"), t("col_desc")], [330, 130, 420])
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumHeight(260)
        v.addWidget(self.tree)
        # düzeltmeler
        v.addSpacing(6)
        v.addWidget(_head(t("tw_fixes")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        for i, aid in enumerate(self.FIXES):
            grid.addWidget(_pill(t("tw_act_" + aid), lambda a=aid: self.action(a)), i, 0)
            grid.addWidget(_secondary(t("tw_act_" + aid + "_desc")), i, 1)
        grid.setColumnStretch(1, 1)
        v.addLayout(grid)
        # eski paneller
        v.addSpacing(6)
        v.addWidget(_head(t("tw_panels")))
        from ..winutil import actions
        pg = QGridLayout()
        for i, (pid, d) in enumerate(actions.panels()):
            pg.addWidget(_pill(d.get("Content") or pid, lambda p=pid: actions.open_panel(p)), i // 4, i % 4)
        v.addLayout(pg)
        # bağlantılar
        v.addSpacing(6)
        v.addWidget(_head(t("tw_links")))
        v.addWidget(_secondary(t("tw_links_hint")))
        lg = QHBoxLayout()
        for k, url in actions.LINKS.items():
            lg.addWidget(_pill(t("tw_link_" + k), lambda u=url: _open_url(u)))
        lg.addStretch(1)
        v.addLayout(lg)
        v.addStretch(1)
        scroll.setWidget(inner)
        self.v.addWidget(scroll, 1)

    def collect(self):
        from ..winutil import engine
        feats = [(k, d) for k, d in engine.features() if d.get("category") == "Features" and d.get("Type") != "Button"]
        names = [n for _, d in feats for n in d.get("feature") or []]
        return feats, engine.feature_states(names) if names else {}

    def fill(self, data):
        feats, states = data
        self.tree.clear()
        for k, d in feats:
            names = d.get("feature") or []
            st = [states.get(n) for n in names]
            if not names:
                text = "—"
            elif all(s == "Enabled" for s in st):
                text = t("on")
            elif any(s == "Enabled" for s in st):
                text = t("tw_partial")
            elif all(s is None for s in st):
                text = t("tw_not_available")
            else:
                text = t("off")
            it = QTreeWidgetItem([d.get("Content") or k, text, (d.get("Description") or "").replace("\n", " ")])
            it.setData(0, IdRole, k)
            it.setToolTip(2, d.get("Description") or "")
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(it)
        self.set_filter(self.page.filter_text)

    def features(self, disable):
        from ..winutil import engine
        ids = _checked(self.tree)
        if not ids:
            self.page.log(t("tw_pick_first"))
            return
        steps = [s for i in ids for s in engine.feature_steps(i, disable=disable)]
        self.page.run_steps(t("tw_features"), t("tw_features_intro"), steps,
                            lambda rp: engine.execute(steps, rp), after=self.load, rp_text="mergen: features")

    def action(self, aid):
        from ..winutil import actions
        steps = actions.action_steps(aid)
        self.page.run_steps(t("tw_act_" + aid), t("tw_act_" + aid + "_desc"), steps,
                            lambda rp: actions.run_action(aid, rp), rp_text="mergen: " + aid,
                            restore=aid not in ("fix_ntp",))


# ------------------------------------------------------------------------------------------------ DNS
class DnsTab(SubTab):
    key = "dns"

    def build(self):
        bar = QHBoxLayout()
        bar.addWidget(QLabel(t("tw_dns_provider")))
        self.provider = QComboBox()
        self.provider.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.provider.setMinimumWidth(260)
        bar.addWidget(self.provider)
        bar.addStretch(1)
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("tw_dns_undo"), self.undo))
        bar.addWidget(_pill(t("tw_apply"), self.apply))
        self.v.addLayout(bar)
        self.v.addWidget(_secondary(t("tw_dns_hint")))
        self.tree = _tree([t("tw_col_adapter"), t("tw_col_dns"), t("col_desc")], [220, 320, 300])
        self.tree.setRootIsDecorated(False)
        self.v.addWidget(self.tree, 1)

    def collect(self):
        from ..winutil import actions
        return actions.adapters(), actions.dns_providers()

    def fill(self, data):
        ads, provs = data
        if not self.provider.count():
            self.provider.addItem(t("tw_dns_dhcp"), "DHCP")
            for k, d in provs.items():
                self.provider.addItem(f"{k.replace('_', ' ')}  ({d.get('Primary')})", k)
        self.preselect(getattr(self, "_want", None))
        self.tree.clear()
        for a in ads:
            it = QTreeWidgetItem([a["name"], ", ".join(a["dns"]) or "—",
                                  (t("tw_dns_static") if a["static"] else "DHCP") + " · " + (a["device"] or "")])
            it.setData(0, IdRole, a)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked)
            self.tree.addTopLevelItem(it)

    def preselect(self, name):
        """İnternet › Testler'in önerdiği sağlayıcıyı seçili getirir (uygulamaz; Uygula + onay yine kullanıcıda)."""
        self._want = name
        if name and hasattr(self, "provider"):
            i = self.provider.findData(name)
            if i >= 0:
                self.provider.setCurrentIndex(i)
                self._want = None

    def apply(self):
        from ..winutil import actions
        ads = [it.data(0, IdRole) for it in _leaves(self.tree) if it.checkState(0) == Qt.CheckState.Checked]
        if not ads:
            self.page.log(t("tw_pick_first"))
            return
        prov = self.provider.currentData()
        steps = actions.dns_steps(prov, ads)
        self.page.run_steps("DNS", t("tw_dns_intro", p=self.provider.currentText()), steps,
                            lambda rp: actions.set_dns(prov, ads), after=self.load, restore=False)

    def undo(self):
        from ..winutil import actions, engine
        if not engine.undo_records().get("__dns__"):
            self.page.log(t("tw_dns_nothing"))
            return
        self.page.run_steps("DNS", t("tw_dns_undo_intro"), [], lambda rp: actions.undo_dns(), after=self.load,
                            restore=False, ok_text=t("tw_undo"), empty_ok=True)


# ------------------------------------------------------------------------------------------------ OneDrive
class OneDriveTab(SubTab):
    """1) Klasörleri OneDrive'dan geri al (kopyala → doğrula → kayıt defteri), 2) OneDrive'ı kaldır (denetimden sonra).
    Motor: `winutil/onedrive.py`. Hiçbir şey varsayılan seçili değil; her adım ayrı onaylı."""
    key = "onedrive"
    CONFIRM_WORD = "TAŞI"

    def build(self):
        self.status = _head("")
        self.v.addWidget(self.status)
        self.v.addWidget(_secondary(t("od_intro")))
        bar = QHBoxLayout()
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("od_check"), self.check))
        self.btn_move = _pill(t("od_move"), self.move)
        self.btn_move.setEnabled(False)
        bar.addWidget(self.btn_move)
        self.btn_undo = _pill(t("od_undo"), self.undo)
        bar.addWidget(self.btn_undo)
        bar.addStretch(1)
        self.v.addLayout(bar)
        self.cb_remove = QCheckBox(t("od_remove_source"))
        self.cb_remove.setChecked(False)
        self.v.addWidget(self.cb_remove)
        self.tree = _tree([t("od_col_folder"), t("od_col_now"), t("od_col_target"), t("od_col_state")],
                          [160, 340, 260, 300])
        self.tree.setRootIsDecorated(False)
        self.tree.itemChanged.connect(lambda *_: self._invalidate())
        self.v.addWidget(self.tree, 1)
        self.report = _secondary("")
        self.report.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.v.addWidget(self.report)
        self.v.addSpacing(8)
        self.v.addWidget(_head(t("od_uninstall_title")))
        self.v.addWidget(_secondary(t("od_uninstall_desc")))
        row = QHBoxLayout()
        row.addWidget(_pill(t("od_uninstall"), self.uninstall))
        row.addStretch(1)
        self.v.addLayout(row)
        self._plan = None

    def ctx(self):
        from ..winutil import onedrive
        return onedrive.Ctx()

    def collect(self):
        from ..winutil import onedrive
        ctx = self.ctx()
        return {"roots": ctx.display_roots, "folders": onedrive.folders(ctx), "running": onedrive.onedrive_running(),
                "undo": onedrive.has_undo(ctx)}

    def fill(self, d):
        self._plan = None
        roots = d["roots"]
        self.status.setText(t("od_roots", v=", ".join(roots)) if roots else t("od_no_roots"))
        if d["running"]:
            self.status.setText(self.status.text() + " · " + t("od_running"))
        self._running = d["running"]
        self.btn_undo.setEnabled(d["undo"])
        self.tree.blockSignals(True)
        self.tree.clear()
        for f in d["folders"]:
            it = QTreeWidgetItem([t("od_f_" + f["key"]), f["path"], f["target"],
                                  t("od_in_onedrive") if f["in_onedrive"] else t("od_local")])
            it.setData(0, IdRole, f)
            if f["in_onedrive"]:
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Unchecked)
            else:
                it.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self.report.setText("")
        self.btn_move.setEnabled(False)

    def _selected(self):
        return {it.data(0, IdRole)["key"] for it in _leaves(self.tree) if it.checkState(0) == Qt.CheckState.Checked}

    def _invalidate(self):
        self._plan = None
        self.btn_move.setEnabled(False)

    # ---- 1. denetim (arka planda: tarama + risk)
    def check(self):
        keys = self._selected()
        if not keys:
            self.page.log(t("tw_pick_first"))
            return
        self.report.setText(t("od_checking"))

        def fn(emit):
            from ..winutil import onedrive
            ctx = self.ctx()
            items = onedrive.plan(ctx, keys)
            risk = {}
            for it in items:
                r = onedrive.risks(ctx, it["src"])
                for k, v in r.items():
                    risk.setdefault(k, []).extend(os.path.join(it["key"], x) if k == "repos" else x for x in v)
            self._check_result = (items, risk)
            return []
        self.page.run_func(fn, after=self._checked, title=t("od_check"))

    def _checked(self):
        items, risk = getattr(self, "_check_result", ([], {}))
        lines, ok = [], bool(items)
        for it in items:
            state = t("od_ready", n=it["files"], mb=f"{it['bytes'] / 1048576:.0f}", skip=it["skip"])
            if it["blocked"]:
                ok = False
                state = "; ".join(t("od_block_" + b, n=it.get("online_count", 0), c=len(it["conflicts"]))
                                  for b in it["blocked"])
            lines.append(f"{t('od_f_' + it['key'])}: {state}")
            for x in (it.get("online") or [])[:20]:
                lines.append("    ☁ " + x)
            for x in it["conflicts"][:20]:
                lines.append("    ≠ " + x)
            for tw in _leaves(self.tree):
                if tw.data(0, IdRole)["key"] == it["key"]:
                    tw.setText(3, state)
        if self._running:
            ok = False
            lines.append(t("od_close_first"))
        self._risk = risk
        if any(risk.values()):
            lines.append(t("od_risks", repos=len(risk.get("repos", [])), procs=len(risk.get("procs", [])),
                           claude=len(risk.get("claude", []))))
        self.report.setText("\n".join(lines))
        self._plan = items if ok else None
        self.btn_move.setEnabled(ok)

    # ---- 1. taşı
    def move(self):
        if not self._plan:
            return
        remove = self.cb_remove.isChecked()
        names = ", ".join(t("od_f_" + it["key"]) for it in self._plan)
        details = []
        for it in self._plan:
            details.append(f"{it['src']}  →  {it['dst']}  ({it['files']} dosya)")
            details.append(f"  HKCU\\…\\Explorer\\User Shell Folders : {it['value']} = {it['dst_raw']}")
            details.append(f"  HKCU\\…\\Explorer\\Shell Folders : {it['value']} = {it['dst']}")
        risk = getattr(self, "_risk", {}) or {}
        for k in ("repos", "procs", "claude"):
            for x in risk.get(k, [])[:50]:
                details.append(f"[{k}] {x}")
        text = t("od_move_confirm", names=names) + "\n\n" + (t("od_remove_warn") if remove else t("od_keep_source"))
        if any(risk.values()):
            text += "\n\n" + t("od_risk_warn")
        if not uiact.confirm(self, t("od_move"), text, t("od_move"), destructive=True, details="\n".join(details)):
            return
        if any(risk.values()) or remove:
            from PyQt6.QtWidgets import QInputDialog
            word, ok = QInputDialog.getText(self, t("od_move"), t("od_type_word", w=self.CONFIRM_WORD))
            if not ok or word.strip().upper() != self.CONFIRM_WORD:
                return
        plan = self._plan
        self._invalidate()

        def fn(emit):
            from ..winutil import onedrive
            ctx = self.ctx()
            results = []
            for it in plan:
                emit(t("od_moving", name=t("od_f_" + it["key"]), n=it["files"]))
                r = onedrive.move(ctx, it, remove_source=remove,
                                  progress=lambda n, tot: emit(f"  {n}/{tot}") if n and n % 1000 == 0 else None)
                results.append({"ok": r["ok"], "what": f"{t('od_f_' + it['key'])} → {it['dst']}",
                                "error": None if r["ok"] else f"{r['stage']}: {', '.join(r['bad'][:5])}"})
                if not r["ok"]:
                    break
            if any(x["ok"] for x in results):
                emit(t("od_relog"))
            return {"results": results, "ok": all(x["ok"] for x in results)}
        self.page.run_func(fn, after=self.load, title=t("od_move"))

    def undo(self):
        from ..winutil import onedrive
        if not uiact.confirm(self, t("od_undo"), t("od_undo_confirm"), t("tw_undo"), destructive=False):
            return
        try:
            n = onedrive.undo_registry(self.ctx())
            self.page.log(t("od_undone", n=n))
        except OSError as e:
            self.page.log("✗ " + str(e))
        self.load()

    # ---- 2. kaldır
    def uninstall(self):
        def fn(emit):
            from ..winutil import onedrive
            self._removal = onedrive.removal_check(self.ctx())
            return []
        self.page.run_func(fn, after=self._uninstall_checked, title=t("od_uninstall"))

    def _uninstall_checked(self):
        from ..winutil import engine
        b = getattr(self, "_removal", None) or {}
        if b:
            lines = []
            if b.get("folders_in_onedrive"):
                lines.append(t("od_rm_folders", v=", ".join(t("od_f_" + k) for k in b["folders_in_onedrive"])))
            if b.get("online_count"):
                lines.append(t("od_rm_online", n=b["online_count"]))
                lines += ["    ☁ " + x for x in b["online_only"][:30]]
            self.report.setText("\n".join(lines))
            self.page.log(t("od_rm_blocked"))
            return
        tw = engine.tweak("WPFTweaksRemoveOneDrive")
        steps = engine.plan(tw)
        self.page.run_steps(t("od_uninstall"), t("od_uninstall_intro"), steps,
                            lambda rp: engine.execute(steps, rp), after=self.load, rp_text="mergen: OneDrive")


# ================================================================================================ sayfa
class TweaksPage(Page):
    key = "tweaks"
    icon = "tune"
    TABS = [TweaksTab, PrefsTab, ContextTab, AppsTab, AppxTab, UpdatesTab, FixesTab, DnsTab, OneDriveTab]
    TAB_PREFIX = "tw_sub_"

    def build(self):
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chips = {}
        self.stack = QStackedWidget()
        self.tabs = {}
        for cls in self.TABS:
            c = Chip(t("tw_sub_" + cls.key))
            c.clicked.connect(lambda _c=False, k=cls.key: self.show_tab(k))
            chips.addWidget(c)
            self.chips[cls.key] = c
        chips.addStretch(1)
        self.root.addLayout(chips)
        self.root.addSpacing(8)
        self.root.addWidget(self.stack, 1)
        # günlük (bir işlem çalışınca görünür)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(170)
        self.log_box.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        f = self.log_box.font()
        f.setFamily("Consolas")
        self.log_box.setFont(f)
        logbar = QHBoxLayout()
        self.log_title = _secondary(t("tw_log"), wrap=False)
        logbar.addWidget(self.log_title, 1)
        self.btn_log_hide = _pill(t("tw_hide"), lambda: self._log_visible(False))
        logbar.addWidget(self.btn_log_hide)
        self.log_wrap = QWidget()
        lw = QVBoxLayout(self.log_wrap)
        lw.setContentsMargins(0, 6, 0, 0)
        lw.addLayout(logbar)
        lw.addWidget(self.log_box)
        self.root.addWidget(self.log_wrap)
        self.log_wrap.hide()
        self.root.addWidget(_secondary(t("tw_attribution")))
        self._bridge = _Bridge()
        self._bridge.line.connect(self.log)
        self._bridge.done.connect(self._job_done)
        self._tail = QTimer(self)
        self._tail.setInterval(700)
        self._tail.timeout.connect(self._tail_log)
        self._tail_pos = 0
        self.busy = False
        self._after = None
        self.current = None
        self.show_tab(prefs.get("tweaks_tab") or "tweaks")

    # sekmeler
    def tab(self, key):
        w = self.tabs.get(key)
        if w is None:
            cls = next(c for c in self.TABS if c.key == key)
            w = cls(self)
            self.tabs[key] = w
            self.stack.addWidget(w)
        return w

    def show_tab(self, key):
        if key not in self.chips:
            key = "tweaks"
        self.current = key
        prefs.set("tweaks_tab", key)
        for k, c in self.chips.items():
            c.setChecked(k == key)
        w = self.tab(key)
        self.stack.setCurrentWidget(w)
        if self.isVisible():
            w.ensure_loaded()

    def on_shown(self):
        self.tab(self.current).ensure_loaded()

    def set_filter(self, text):
        super().set_filter(text)
        for w in self.tabs.values():
            w.set_filter(text)

    # günlük
    def _log_visible(self, on):
        self.log_wrap.setVisible(on)

    def log(self, text):
        self._log_visible(True)
        self.log_box.appendPlainText(text)

    def _tail_log(self):
        from ..winutil import engine
        p = engine.log_path()
        try:
            with open(p, "rb") as f:
                f.seek(self._tail_pos)
                data = f.read()
        except OSError:
            return
        if not data:
            return
        self._tail_pos += len(data)
        text = data.decode("utf-16") if b"\x00" in data[:40] else data.decode("utf-8", "replace")
        for ln in text.lstrip("﻿").splitlines():
            if ln.strip() and not ln.startswith("**"):
                self.log_box.appendPlainText(ln.rstrip())

    # çalıştırma
    def run_steps(self, title, intro, steps, fn, after=None, restore=True, ok_text=None, rp_text=None,
                  empty_ok=False):
        """Önizle → onay → fn(restore_point) arka planda. fn engine.execute biçiminde sonuç döndürür."""
        if self.busy:
            self.log(t("tw_busy"))
            return
        if not steps and not empty_ok:
            self.log(t("tw_nothing"))
            return
        lines = step_lines(steps) if steps else [t("tw_saved_values")]
        dlg = PreviewDialog(self, title, intro, lines, restore=restore, ok_text=ok_text)
        if not dlg.exec():
            return
        rp = (rp_text or "mergen") if dlg.restore_point() else None
        if rp:
            prefs.set("tw_restore_done", True)
        self.run_func(lambda emit: fn(rp), after=after, title=title, tail=True)

    def run_func(self, fn, after=None, title="", tail=False):
        if self.busy:
            self.log(t("tw_busy"))
            return
        self.busy = True
        self._after = after
        self.log(f"── {title}")
        if tail:
            from ..winutil import engine
            try:
                os.remove(engine.log_path())
            except OSError:
                pass
            self._tail_pos = 0
            self._tail.start()

        def run():
            try:
                res = fn(self._bridge.line.emit)
                self._bridge.done.emit(res, None)
            except Exception as e:
                log_error(f"tweaks: {e!r}")
                self._bridge.done.emit(None, repr(e))
        threading.Thread(target=run, name="mergen-tw-run", daemon=True).start()

    def _job_done(self, res, err):
        self._tail_log()
        self._tail.stop()
        self.busy = False
        if err:
            self.log("✗ " + err)
        elif isinstance(res, dict) and "results" in res:
            for r in res["results"]:
                if r.get("kind") != "elevate" or not r.get("ok"):
                    self.log(("✓ " if r.get("ok") else "✗ ") + (r.get("what") or "")
                             + ("" if r.get("ok") else f"  ({r.get('error')})"))
            if res.get("code") == "cancelled":
                self.log(t("uac_cancelled"))
            self.log(t("tw_done") if res.get("ok") else t("tw_failed"))
        elif isinstance(res, list):
            fails = [x for x in res if isinstance(x, tuple) and len(x) >= 2 and x[1] not in (True, 0)]
            self.log(t("tw_done") if not fails else t("tw_failed"))
        else:
            self.log(t("tw_done"))
        if self._after:
            self._after()
