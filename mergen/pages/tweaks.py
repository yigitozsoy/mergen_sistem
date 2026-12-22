"""Sekme 7 — Windows ayarları (Chris Titus Tech WinUtil'den uyarlandı, MIT; veri mergen/winutil/data).

Alt sekmeler: Ayarlar (Önerilen / Gelişmiş / Performans), Tercihler (anlık anahtarlar), Uygulamalar (winget),
Yerleşik uygulamalar (Store debloat), Güncellemeler, Özellikler ve düzeltmeler, DNS.

Hiçbir şey varsayılan seçili gelmez. Her işlem önce tam değişiklik listesini gösterip onay ister; kayıt / servis
değişikliklerinin gerçek eski değerleri uygulamadan önce kaydedilir (Geri al). Yönetici isteyenler tek UAC'lı
yükseltilmiş PowerShell'de çalışır, çıktı alttaki günlükte canlı görünür."""
import os
import threading

from PyQt6.QtCore import QFileInfo, QObject, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
                             QFileIconProvider, QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QScrollArea, QSplitter, QStackedWidget, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from ..glass import GlassMenu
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

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        self.tree = _tree([t("col_name"), t("col_state")], [360, 140])
        self.tree.setIconSize(QSize(20, 20))
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.currentItemChanged.connect(self._selected)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self.details(it))
        self.tree.customContextMenuRequested.connect(self._menu)
        split.addWidget(self.tree)

        # Sağda logo + açıklama + ne değişecek önizleme kartı
        card = QFrame()
        card.setObjectName("Card")
        card.setMinimumWidth(330)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(14, 14, 14, 14)
        cv.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.pv_logo = QLabel()
        self.pv_logo.setFixedSize(44, 44)
        self.pv_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.pv_logo)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_col.addStretch(1)
        self.pv_title = _head(t("tw_pick_hint"))
        self.pv_title.setWordWrap(True)
        self.pv_badge = _secondary("")
        title_col.addWidget(self.pv_title)
        title_col.addWidget(self.pv_badge)
        title_col.addStretch(1)
        top.addLayout(title_col, 1)
        cv.addLayout(top)

        self.pv_desc = QLabel(t("tw_pick_desc"))
        self.pv_desc.setWordWrap(True)
        cv.addWidget(self.pv_desc)

        self.pv_changes_lbl = _secondary(t("tw_changes_head"))
        cv.addWidget(self.pv_changes_lbl)
        self.pv_steps = QPlainTextEdit()
        self.pv_steps.setReadOnly(True)
        self.pv_steps.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        f_mono = self.pv_steps.font()
        f_mono.setFamily("Consolas")
        f_mono.setPointSizeF(8.5)
        self.pv_steps.setFont(f_mono)
        cv.addWidget(self.pv_steps, 1)

        act = QHBoxLayout()
        self.pv_sel_btn = _pill(t("tw_select_btn"), self._toggle_select)
        self.pv_sel_btn.setVisible(False)
        self.pv_det_btn = _pill(t("tw_details"), self._show_cur_details)
        self.pv_det_btn.setVisible(False)
        act.addWidget(self.pv_sel_btn)
        act.addWidget(self.pv_det_btn)
        act.addStretch(1)
        cv.addLayout(act)

        split.addWidget(card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([540, 370])
        self.v.addWidget(split, 1)

        self.preset.activated.connect(self._preset)
        self._rows = {}
        self._cur_id = None

    def collect(self):
        from ..winutil import engine, extra
        from ..i18n import lang as cur_lang
        lg = cur_lang()
        rows = []
        recs = engine.undo_records()
        for tw in engine.tweaks():
            if tw.kind in ("toggle", "combo") or tw.action or tw.group == "preferences":
                continue
            try:
                st = engine.state(tw)
            except Exception:
                st = None
            brand, risk, name, desc = extra.tweak_meta(tw, lg)
            rows.append((tw, st, tw.id in recs, brand, risk, name, desc))
        return rows, {k: v for k, v in engine.presets().items() if k != "AppxDefault"}

    def fill(self, data):
        from ..widgets.brand_icons import brand_icon
        rows, presets = data
        if self.preset.count() == 1:
            for k in presets:
                self.preset.addItem(t("tw_preset", name=k), presets[k])
        self.tree.blockSignals(True)
        self.tree.clear()
        self._rows = {}
        groups = {}
        for g in self.GROUPS:
            gi = QTreeWidgetItem([t("tw_group_" + g)])
            f = gi.font(0)
            f.setBold(True)
            gi.setFont(0, f)
            gi.setFlags(Qt.ItemFlag.ItemIsEnabled)
            groups[g] = gi
        first_leaf = None
        for tw, st, saved, brand, risk, name, desc in rows:
            it = QTreeWidgetItem([name, _state_text(st) + (" · " + t("tw_saved") if saved else "")])
            it.setData(0, IdRole, tw.id)
            it.setIcon(0, brand_icon(brand, 20))
            it.setToolTip(0, desc)
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
            if tw.blocked:
                flags &= ~Qt.ItemFlag.ItemIsUserCheckable
                it.setText(1, t("tw_blocked"))
                it.setToolTip(0, t(tw.blocked))
            it.setFlags(flags)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            groups.get(tw.group, groups["other"]).addChild(it)
            self._rows[tw.id] = (tw, st, saved, brand, risk, name, desc, it)
            if first_leaf is None:
                first_leaf = it
        for g, gi in groups.items():
            if gi.childCount():
                self.tree.addTopLevelItem(gi)
                gi.setExpanded(g != "advanced")
        self.tree.blockSignals(False)
        self.set_filter(self.page.filter_text)
        self._count()
        target_it = (self._rows.get(self._cur_id)[7] if self._cur_id in self._rows else None) or first_leaf
        if target_it is not None:
            self.tree.setCurrentItem(target_it)
            self._show_preview(target_it.data(0, IdRole))

    def _on_item_changed(self, it, _col=0):
        self._count()
        if it and it.data(0, IdRole) == self._cur_id:
            self._update_sel_btn()

    def _selected(self, cur, _prev=None):
        tid = cur.data(0, IdRole) if cur else None
        if tid:
            self._show_preview(tid)

    def _show_preview(self, tid):
        from ..widgets.brand_icons import brand_pixmap
        from ..winutil import engine
        info = self._rows.get(tid)
        if not info:
            return
        tw, st, saved, brand, risk, name, desc, it = info
        self._cur_id = tid
        self.pv_logo.setPixmap(brand_pixmap(brand, 44))
        self.pv_title.setText(name)
        risk_lbl = t("tw_risk_" + risk)
        st_lbl = t("tw_blocked") if tw.blocked else (_state_text(st) + (" · " + t("tw_saved") if saved else ""))
        self.pv_badge.setText(f"{risk_lbl} · {st_lbl}")
        self.pv_desc.setText(t(tw.blocked) if tw.blocked else desc)
        try:
            lines = step_lines(engine.plan(tw))
        except Exception as e:
            lines = [str(e)]
        self.pv_steps.setPlainText("\n".join(lines) if lines else t("tw_no_changes"))
        self.pv_det_btn.setVisible(True)
        self._update_sel_btn()

    def _update_sel_btn(self):
        info = self._rows.get(self._cur_id)
        if not info:
            self.pv_sel_btn.setVisible(False)
            return
        tw, *_rest, it = info
        can = bool(it.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        self.pv_sel_btn.setVisible(can)
        if can:
            chk = it.checkState(0) == Qt.CheckState.Checked
            self.pv_sel_btn.setText(t("tw_deselect_btn") if chk else t("tw_select_btn"))

    def _toggle_select(self):
        info = self._rows.get(self._cur_id)
        if not info:
            return
        it = info[7]
        if it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            chk = it.checkState(0) == Qt.CheckState.Checked
            it.setCheckState(0, Qt.CheckState.Unchecked if chk else Qt.CheckState.Checked)

    def _show_cur_details(self):
        info = self._rows.get(self._cur_id)
        if info:
            self.details(info[7])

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
        m = GlassMenu(self)
        m.addAction(t("tw_details")).triggered.connect(lambda: self.details(it))
        m.exec(self.tree.viewport().mapToGlobal(pos))


# ------------------------------------------------------------------------------------------------ tercihler (WinUtil + gizli özellikler)
class PrefsTab(SubTab):
    key = "prefs"

    def build(self):
        from ..widgets.tweak_preview import VisualPreview

        bar = QHBoxLayout()
        bar.addWidget(_secondary(t("tw_prefs_hint"), wrap=False), 1)
        bar.addWidget(_pill(t("tw_fast_profile"), self._fast_profile, tip=t("tw_fast_profile_tip")))
        bar.addWidget(_pill(t("tw_god_mode"), self._god_mode, tip=t("tw_god_mode_tip")))
        bar.addWidget(_pill(t("refresh"), self.load))
        self.v.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        self.tree = _tree([t("col_name"), t("col_state")], [340, 120])
        self.tree.setIconSize(QSize(20, 20))
        self.tree.itemChanged.connect(self._changed)
        self.tree.currentItemChanged.connect(self._selected)
        split.addWidget(self.tree)

        # Sağda görselli açıklama kartı
        card = QFrame()
        card.setObjectName("Card")
        card.setMinimumWidth(330)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(14, 14, 14, 14)
        cv.setSpacing(10)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(10)
        self.pv_logo = QLabel()
        self.pv_logo.setFixedSize(28, 28)
        self.pv_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr_row.addWidget(self.pv_logo)
        self.pv_title = _head(t("tw_pick_hint"))
        self.pv_title.setWordWrap(True)
        hdr_row.addWidget(self.pv_title, 1)
        cv.addLayout(hdr_row)

        self.pv_visual = VisualPreview()
        cv.addWidget(self.pv_visual)

        self.pv_desc = QLabel(t("tw_pick_desc"))
        self.pv_desc.setWordWrap(True)
        cv.addWidget(self.pv_desc)

        self.pv_meta = _secondary("")
        cv.addWidget(self.pv_meta)

        self.pv_reg = _secondary("")
        f_mono = self.pv_reg.font()
        f_mono.setFamily("Consolas")
        f_mono.setPointSizeF(8.5)
        self.pv_reg.setFont(f_mono)
        cv.addWidget(self.pv_reg)

        cv.addStretch(1)

        act = QHBoxLayout()
        self.pv_state_lbl = _secondary("", wrap=False)
        act.addWidget(self.pv_state_lbl, 1)
        self.pv_toggle_btn = _pill(t("tw_apply"), self._toggle_current)
        self.pv_toggle_btn.setVisible(False)
        act.addWidget(self.pv_toggle_btn)
        cv.addLayout(act)

        split.addWidget(card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([540, 370])
        self.v.addWidget(split, 1)

        self._busy = False
        self._rows = {}
        self._cur_id = None

    def collect(self):
        from ..winutil import engine, extra
        from ..i18n import lang as cur_lang
        lg = cur_lang()
        out = []
        for tw in engine.tweaks():
            if tw.kind not in ("toggle", "combo") or tw.action:
                continue
            try:
                st = engine.state(tw)
            except Exception:
                st = None
            grp, vis, name, desc = extra.pref_meta(tw, lg)
            out.append((tw, st, grp, vis, name, desc))
        return out

    def fill(self, rows):
        from ..winutil import extra
        self._busy = True
        self.tree.clear()
        self._rows = {}
        groups = {}
        by_group = {g: [] for g in extra.PREF_GROUPS}
        for row in rows:
            by_group.setdefault(row[2], []).append(row)

        first_leaf = None
        for g in list(extra.PREF_GROUPS) + [k for k in by_group if k not in extra.PREF_GROUPS]:
            items = by_group.get(g) or []
            if not items:
                continue
            gi = groups[g] = QTreeWidgetItem([t("tw_pgrp_" + g)])
            gi.setFlags(Qt.ItemFlag.ItemIsEnabled)
            f = gi.font(0)
            f.setBold(True)
            gi.setFont(0, f)
            self.tree.addTopLevelItem(gi)
            gi.setExpanded(True)
            for tw, st, grp, vis, name, desc in items:
                from ..widgets.brand_icons import brand_icon
                it = QTreeWidgetItem([name, ""])
                it.setData(0, IdRole, tw.id)
                it.setIcon(0, brand_icon(extra.pref_brand(tw.id), 20))
                it.setToolTip(0, desc)
                gi.addChild(it)
                self._rows[tw.id] = (tw, st, grp, vis, name, desc, it)
                if first_leaf is None:
                    first_leaf = it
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
        target_it = (self._rows.get(self._cur_id)[6] if self._cur_id in self._rows else None) or first_leaf
        if target_it is not None:
            self.tree.setCurrentItem(target_it)
            self._show_preview(target_it.data(0, IdRole))

    def _selected(self, cur, _prev=None):
        tid = cur.data(0, IdRole) if cur else None
        if tid:
            self._show_preview(tid)

    def _show_preview(self, tid):
        from ..widgets.brand_icons import brand_pixmap
        from ..winutil import engine, extra
        info = self._rows.get(tid)
        if not info:
            return
        tw, st, _grp, vis, name, desc, _it = info
        self._cur_id = tid
        self.pv_logo.setPixmap(brand_pixmap(extra.pref_brand(tid), 28))
        self.pv_title.setText(name)
        self.pv_visual.set_visual(vis, st if tw.kind == "toggle" else None)
        self.pv_desc.setText(desc)

        notes = []
        if any(engine.needs_admin_reg(r["Path"]) for r in tw.registry):
            notes.append(t("tw_note_admin"))
        if any("restart" in s.lower() for s in tw.invoke):
            notes.append(t("tw_note_explorer_restart"))
        elif tw.invoke:
            notes.append(t("tw_note_explorer_refresh"))
        self.pv_meta.setText(" · ".join(notes))

        reg_lines = [engine.display_path(r["Path"]) + "\\" + r["Name"] for r in (tw.registry + tw.combo_registry)[:2]]
        self.pv_reg.setText("\n".join(reg_lines))

        if tw.kind == "toggle":
            self.pv_state_lbl.setText(t("col_state") + ": " + (t("on") if st else t("off")))
            self.pv_toggle_btn.setText(t("tw_turn_off") if st else t("tw_turn_on"))
            self.pv_toggle_btn.setVisible(True)
        else:
            self.pv_state_lbl.setText(t("col_state") + ": " + str(st or "—"))
            self.pv_toggle_btn.setVisible(False)

    def _toggle_current(self):
        if not self._cur_id or self._cur_id not in self._rows:
            return
        tw, st, *_ = self._rows[self._cur_id]
        if tw.kind != "toggle":
            return
        self._apply_toggle(tw.id, not bool(st))

    def _apply_toggle(self, tid, on):
        from ..winutil import engine
        tw = engine.tweak(tid)
        info = self._rows.get(tid)
        title = info[4] if info else tw.name
        steps = engine.plan(tw, undo=not on)
        fn = (lambda rp: engine.apply([tid], restore_point=rp)) if on else (lambda rp: engine.undo([tid]))
        self.page.run_steps(title, t("tw_toggle_intro", name=title, state=t("on") if on else t("off")), steps,
                            fn, after=self.load, restore=False)

    def _changed(self, it, col):
        if self._busy or col != 1:
            return
        tid = it.data(0, IdRole)
        if not tid:
            return
        on = it.checkState(1) == Qt.CheckState.Checked
        self._busy = True
        it.setCheckState(1, Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)   # onaydan sonra yenilenir
        self._busy = False
        self._show_preview(tid)
        self._apply_toggle(tid, on)

    def _combo(self, tid, option):
        from ..winutil import engine
        tw = engine.tweak(tid)
        try:
            steps = engine.plan(tw, option=option)
        except ValueError as e:
            self.page.log(str(e))
            return
        info = self._rows.get(tid)
        title = info[4] if info else tw.name
        self.page.run_steps(title, t("tw_toggle_intro", name=title, state=option), steps,
                            lambda rp: engine.apply([tid], {tid: option}), after=self.load, restore=False)

    def _fast_profile(self):
        from ..winutil import engine, extra
        ids = extra.FAST_PROFILE_IDS
        steps = [s for tid in ids for s in engine.plan(tid)]
        self.page.run_steps(t("tw_fast_profile"), t("tw_fast_profile_intro"), steps,
                            lambda rp: engine.apply(ids, restore_point=rp), after=self.load, restore=False)

    def _god_mode(self):
        from ..winutil import icons as ic
        try:
            ic.open_god_mode()
            self.page.log(t("tw_god_mode_opened"))
        except OSError as e:
            self.page.log("✗ " + str(e))


# ------------------------------------------------------------------------------------------------ hızlı simge değiştirici
class _IconDropZone(QFrame):
    """Kısayol (.lnk), klasör ya da simge/resim dosyasını sürükle-bırak kabul eden kart."""
    dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        urls = ev.mimeData().urls()
        if urls:
            p = urls[0].toLocalFile()
            if p:
                self.dropped.emit(p)


class IconsTab(SubTab):
    key = "icons"

    def build(self):
        self.folder = None
        self.items = {}
        self.cur_item = None
        self._provider = QFileIconProvider()

        bar = QHBoxLayout()
        self.lbl_folder = _secondary("", wrap=False)
        bar.addWidget(self.lbl_folder, 1)
        bar.addWidget(_pill(t("ic_pick_folder"), self._pick_folder))
        bar.addWidget(_pill(t("refresh"), self.load))
        bar.addWidget(_pill(t("ic_cache_soft"), lambda: self._rebuild_cache(False), tip=t("ic_cache_soft_tip")))
        bar.addWidget(_pill(t("ic_cache_hard"), lambda: self._rebuild_cache(True), tip=t("ic_cache_hard_tip")))
        self.v.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        self.tree = _tree([t("col_name"), t("ic_col_kind"), t("ic_col_icon")], [240, 85, 220])
        self.tree.setRootIsDecorated(False)
        self.tree.setIconSize(QSize(22, 22))
        self.tree.currentItemChanged.connect(self._selected)
        split.addWidget(self.tree)

        card = _IconDropZone()
        card.setObjectName("Card")
        card.setMinimumWidth(320)
        card.dropped.connect(self._on_drop)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(16, 16, 16, 16)
        cv.setSpacing(10)

        head_row = QHBoxLayout()
        self.pv_icon = QLabel()
        self.pv_icon.setFixedSize(64, 64)
        self.pv_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head_row.addWidget(self.pv_icon)
        meta_col = QVBoxLayout()
        self.pv_name = _head(t("ic_pick_item"))
        self.pv_name.setWordWrap(True)
        self.pv_kind = _secondary("")
        meta_col.addWidget(self.pv_name)
        meta_col.addWidget(self.pv_kind)
        meta_col.addStretch(1)
        head_row.addLayout(meta_col, 1)
        cv.addLayout(head_row)

        self.pv_target = _secondary("")
        cv.addWidget(self.pv_target)

        self.pv_hint = _secondary(t("ic_drop_hint"))
        cv.addWidget(self.pv_hint)

        cv.addStretch(1)

        btns = QHBoxLayout()
        self.btn_choose = _pill(t("ic_change_btn"), self._choose_icon)
        self.btn_choose.setEnabled(False)
        self.btn_restore = _pill(t("ic_restore_btn"), self._restore_icon)
        self.btn_restore.setEnabled(False)
        btns.addWidget(self.btn_choose)
        btns.addWidget(self.btn_restore)
        btns.addStretch(1)
        cv.addLayout(btns)

        split.addWidget(card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([540, 360])
        self.v.addWidget(split, 1)

    def collect(self):
        from ..winutil import icons as ic
        folder = self.folder or ic.user_desktop()
        return folder, ic.scan_desktop(folder)

    def fill(self, data):
        folder, rows = data
        self.folder = folder
        self.lbl_folder.setText(t("ic_folder_lbl", path=folder))
        self.tree.clear()
        self.items = {}
        first = None
        for it in rows:
            kind_lbl = t("ic_kind_lnk") if it["kind"] == "lnk" else t("ic_kind_dir")
            ico_short = os.path.basename(it["icon_path"]) if it["icon_path"] else "—"
            row = QTreeWidgetItem([it["name"], kind_lbl, ico_short])
            row.setData(0, IdRole, it["path"])
            row.setIcon(0, self._provider.icon(QFileInfo(it["path"])))
            row.setToolTip(2, it["icon_path"] or "")
            self.tree.addTopLevelItem(row)
            self.items[it["path"]] = it
            if first is None:
                first = row
        self.set_filter(self.page.filter_text)
        keep = self.cur_item["path"] if self.cur_item else None
        if keep and keep in self.items:
            for r in _leaves(self.tree):
                if r.data(0, IdRole) == keep:
                    self.tree.setCurrentItem(r)
                    self._show_item(self.items[keep])
                    return
        if first is not None:
            self.tree.setCurrentItem(first)
            self._show_item(self.items[first.data(0, IdRole)])

    def _selected(self, cur, _prev=None):
        if not cur:
            return
        it = self.items.get(cur.data(0, IdRole))
        if it:
            self._show_item(it)

    def _show_item(self, it):
        from ..winutil import icons as ic
        self.cur_item = it
        self.pv_name.setText(it["name"])
        kind_lbl = t("ic_kind_lnk") if it["kind"] == "lnk" else t("ic_kind_dir")
        self.pv_kind.setText(kind_lbl + (" · " + os.path.basename(it["icon_path"]) if it["icon_path"] else ""))
        self.pv_target.setText(it["path"])
        ico = self._provider.icon(QFileInfo(it["path"]))
        self.pv_icon.setPixmap(ico.pixmap(QSize(56, 56)))
        self.btn_choose.setEnabled(bool(it.get("writable", True)))
        self.btn_restore.setEnabled(ic.has_undo(it["path"]))

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, t("ic_pick_folder"), self.folder or "")
        if d:
            self.folder = d
            self.load()

    def _choose_icon(self):
        if not self.cur_item:
            return
        filt = t("ic_file_filter")
        src, _ = QFileDialog.getOpenFileName(self, t("ic_change_btn"), "", filt)
        if src:
            self._apply_icon(self.cur_item["path"], src)

    def _on_drop(self, path):
        from ..winutil import icons as ic
        ext = os.path.splitext(path)[1].lower()
        # Eğer bırakılan şey bir resim/ico ise ve seçili öğe varsa doğrudan uygula
        if os.path.isfile(path) and ext in (ic.IMAGE_EXTS | ic.ICON_EXTS):
            if self.cur_item:
                self._apply_icon(self.cur_item["path"], path)
            return
        # Değilse hedef kısayol/klasör olarak aç
        info = ic.inspect_item(path)
        if info:
            self.items[info["path"]] = info
            self._show_item(info)

    def _apply_icon(self, item_path, icon_source):
        from ..winutil import icons as ic
        try:
            used = ic.set_item_icon(item_path, icon_source)
            self.page.log(t("ic_applied", name=os.path.basename(item_path), ico=os.path.basename(used)))
            self.load()
        except Exception as e:
            self.page.log("✗ " + str(e))

    def _restore_icon(self):
        if not self.cur_item:
            return
        from ..winutil import icons as ic
        try:
            ic.restore_item_icon(self.cur_item["path"])
            self.page.log(t("ic_restored", name=self.cur_item["name"]))
            self.load()
        except Exception as e:
            self.page.log("✗ " + str(e))

    def _rebuild_cache(self, hard):
        from ..winutil import icons as ic
        if hard and not actions_confirm(self, t("ic_cache_hard"), t("ic_cache_hard_q")):
            return
        try:
            res = ic.rebuild_icon_cache(hard=hard)
            self.page.log(t("ic_cache_done", n=res.get("removed", 0)))
        except Exception as e:
            self.page.log("✗ " + str(e))


# ------------------------------------------------------------------------------------------------ sağ tık menüsü
class ContextTab(SubTab):
    key = "context"

    def build(self):
        from ..widgets.tweak_preview import ContextMenuPreview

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

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        self.tree = _tree([t("col_name"), t("col_state"), t("ctx_col_command")], [260, 100, 260])
        self.tree.itemChanged.connect(self._changed)
        self.tree.currentItemChanged.connect(lambda *_: self._refresh_preview())
        split.addWidget(self.tree)

        card = QFrame()
        card.setObjectName("Card")
        card.setMinimumWidth(310)
        cv = QVBoxLayout(card)
        cv.setContentsMargins(14, 14, 14, 14)
        cv.setSpacing(8)
        cv.addWidget(_head(t("ctx_preview_title")))
        self.preview = ContextMenuPreview()
        cv.addWidget(self.preview, 1)
        self.pv_note = _secondary(t("ctx_preview_hint"))
        cv.addWidget(self.pv_note)
        split.addWidget(card)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([560, 340])
        self.v.addWidget(split, 1)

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
                gi.setData(0, IdRole, "grp:" + it["loc_key"])
                gi.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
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
        self._refresh_preview()

    def _refresh_preview(self):
        cur = self.tree.currentItem()
        sel_id = None
        loc_key = None
        if cur:
            val = cur.data(0, IdRole)
            if isinstance(val, str) and val.startswith("grp:"):
                loc_key = val[4:]
            elif val in self.items:
                sel_id = val
                loc_key = self.items[val]["loc_key"]
        if not loc_key and self.items:
            loc_key = next(iter(self.items.values()))["loc_key"]

        # Seçili konumdaki tüm öğelerin ANLIK tik durumunu topla
        preview_items = []
        for row in _leaves(self.tree):
            it = self.items.get(row.data(0, IdRole))
            if not it or it["loc_key"] != loc_key:
                continue
            on = row.checkState(1) == Qt.CheckState.Checked
            preview_items.append({
                "id": it["id"],
                "label": it["label"] or it["name"],
                "enabled": on,
                "changed": on != it["enabled"],
            })
        loc_lbl = t(loc_key) if loc_key else ""
        self.preview.set_menu(loc_lbl, preview_items, classic=self.cb_classic.isChecked(), selected_id=sel_id)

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
        self._refresh_preview()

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
        self._refresh_preview()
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
        m = GlassMenu(self)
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
        self.tree.setIconSize(QSize(20, 20))
        self.tree.setRootIsDecorated(False)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.v.addWidget(self.tree, 1)

    def collect(self):
        from ..winutil import actions
        return actions.appx_list()

    def fill(self, rows):
        from ..widgets.brand_icons import appx_brand, brand_icon
        self.tree.clear()
        for r in sorted(rows, key=lambda r: (not r["installed"], r["name"].casefold())):
            it = QTreeWidgetItem([r["name"], t("tw_installed") if r["installed"] else t("tw_not_installed"),
                                  r["package"]])
            it.setData(0, IdRole, r["package"])
            it.setData(1, IdRole, r["store_id"])
            it.setIcon(0, brand_icon(appx_brand(r["package"] + " " + r["name"]), 20))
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
        m = GlassMenu(self)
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
    TABS = [TweaksTab, PrefsTab, IconsTab, ContextTab, AppsTab, AppxTab, UpdatesTab, FixesTab, DnsTab, OneDriveTab]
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
