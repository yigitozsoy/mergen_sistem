"""Güç sekmesindeki "Kurallar" kartı ve kural düzenleme penceresi (motor: `mergen/rules.py`)."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                             QLineEdit, QMenu, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from .. import actions, rules
from ..collect import power
from ..i18n import t


class RuleDialog(QDialog):
    def __init__(self, parent, rule, vendor=None):
        super().__init__(parent)
        self.rule = dict(rule)
        self.vendor = vendor
        self.setWindowTitle(t("rule_edit"))
        self.setMinimumWidth(520)
        f = QFormLayout(self)
        self.name = QLineEdit(self.rule.get("name") or "")
        self.name.setPlaceholderText(t("rule_name_hint"))
        f.addRow(t("rule_name"), self.name)

        w = self.rule.get("when") or {}
        self.cond = QComboBox()
        for c in rules.COND_TYPES:
            self.cond.addItem(t("rule_cond_" + c), c)
        self.cond.setCurrentIndex(max(0, self.cond.findData(w.get("type", "ac"))))
        f.addRow(t("rule_when"), self.cond)
        self.app = QLineEdit(w.get("value") if w.get("type") == "app" else "")
        self.app.setPlaceholderText("game.exe, obs64.exe")
        self.lbl_app = QLabel(t("rule_app"))
        f.addRow(self.lbl_app, self.app)
        tw = QWidget()
        th = QHBoxLayout(tw)
        th.setContentsMargins(0, 0, 0, 0)
        self.t_hi, self.t_secs, self.t_lo = QSpinBox(), QSpinBox(), QSpinBox()
        for sb, lo, hi, val, suf in ((self.t_hi, 50, 100, 85, " °C"), (self.t_secs, 5, 600, 30, t("rule_secs")),
                                     (self.t_lo, 40, 95, 75, " °C")):
            sb.setRange(lo, hi)
            sb.setValue(int(w.get({id(self.t_hi): "value", id(self.t_secs): "secs", id(self.t_lo): "below"}[id(sb)])
                            or val) if w.get("type") == "temp" else val)
            sb.setSuffix(suf)
        th.addWidget(QLabel(t("rule_temp_above")))
        th.addWidget(self.t_hi)
        th.addWidget(self.t_secs)
        th.addWidget(QLabel(t("rule_temp_until")))
        th.addWidget(self.t_lo)
        th.addStretch(1)
        self.lbl_temp = QLabel(t("rule_temp"))
        f.addRow(self.lbl_temp, tw)

        acts = {a["type"]: a for a in self.rule.get("do") or []}
        self.cb = {}
        plans = power.plans()
        self.c_plan = QComboBox()
        for guid, name in plans:
            self.c_plan.addItem(name, guid)
        self._row(f, "plan", self.c_plan, acts)
        self.c_ov = QComboBox()
        for guid, key in power.OVERLAYS:
            self.c_ov.addItem(t("ov_" + key), guid)
        self._row(f, "overlay", self.c_ov, acts)
        self.c_vp = None
        if vendor is not None and vendor.capabilities().get("power_modes"):
            from ..vendors.clevo import POWER_MODES, SETTABLE_POWER_MODES
            self.c_vp = QComboBox()
            for m in SETTABLE_POWER_MODES:
                self.c_vp.addItem(t("pm_" + POWER_MODES[m]), m)
            self._row(f, "vendor_power", self.c_vp, acts)
            if vendor.capabilities().get("settable_fan_modes"):
                self._row(f, "fan_max", None, acts)
        self.notify_text = QLineEdit((acts.get("notify") or {}).get("text") or "")
        self.notify_text.setPlaceholderText(t("rule_notify_hint"))
        self._row(f, "notify", self.notify_text, acts)
        self.revert = QCheckBox(t("rule_revert"))
        self.revert.setChecked(bool(self.rule.get("revert", True)))
        f.addRow("", self.revert)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Save).setText(t("save"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(t("cancel"))
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.cond.currentIndexChanged.connect(self._sync)
        self._sync()

    def _row(self, f, key, widget, acts):
        cb = QCheckBox(t("rule_act_" + key))
        cb.setChecked(key in acts)
        self.cb[key] = cb
        if widget is not None:
            val = (acts.get(key) or {}).get("value")
            if isinstance(widget, QComboBox) and val is not None:
                i = widget.findData(val)
                if i >= 0:
                    widget.setCurrentIndex(i)
            widget.setEnabled(cb.isChecked())
            cb.toggled.connect(widget.setEnabled)
        f.addRow(cb, widget or QLabel(t("rule_fan_max_note")))

    def _sync(self):
        c = self.cond.currentData()
        for wd in (self.lbl_app, self.app):
            wd.setVisible(c == "app")
        for wd in (self.lbl_temp, self.t_hi.parentWidget()):
            wd.setVisible(c == "temp")

    def result_rule(self):
        r = dict(self.rule)
        c = self.cond.currentData()
        when = {"type": c}
        if c == "app":
            when["value"] = self.app.text().strip()
        elif c == "temp":
            when.update(value=self.t_hi.value(), secs=self.t_secs.value(), below=min(self.t_lo.value(),
                                                                                     self.t_hi.value() - 1))
        do = []
        for key, cb in self.cb.items():
            if not cb.isChecked():
                continue
            a = {"type": key}
            if key == "plan":
                a["value"] = self.c_plan.currentData()
            elif key == "overlay":
                a["value"] = self.c_ov.currentData()
            elif key == "vendor_power":
                a["value"] = self.c_vp.currentData()
            elif key == "notify":
                a["text"] = self.notify_text.text().strip()
            do.append(a)
        r.update(when=when, do=do, revert=self.revert.isChecked())
        cond, acts = rules.describe(r, self.vendor)
        r["name"] = self.name.text().strip() or cond
        return r

    def _save(self):
        r = self.result_rule()
        if r["when"]["type"] == "app" and not rules.app_names(r["when"].get("value")):
            self.app.setFocus()
            return
        if not r["do"]:
            return
        cond, acts = rules.describe(r, self.vendor)
        text = t("rule_confirm", cond=cond) + "\n\n• " + "\n• ".join(acts) + "\n\n" + \
            (t("rule_confirm_revert") if r["revert"] else t("rule_confirm_norevert"))
        if actions.confirm(self, t("rule_edit"), text, t("save"), destructive=False):
            self.rule = r
            self.accept()


class RulesCard(QWidget):
    """Ana anahtar + kural listesi. `make_card` Güç sekmesinin kart yapıcısıdır."""

    def __init__(self, make_card, vendor=None):
        super().__init__()
        self.vendor = vendor
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        f, v, head, _ = make_card(t("rule_title"))
        lay.addWidget(f)
        self.sw = QCheckBox(t("rule_master"))
        self.sw.setChecked(bool(rules.prefs.get("rules_on", False)))
        self.sw.toggled.connect(self._master)
        head.addWidget(self.sw)
        add = QPushButton(t("rule_add"))
        add.setObjectName("Pill")
        add.clicked.connect(self.add)
        head.addWidget(add)
        note = QLabel(t("rule_note"))
        note.setObjectName("Secondary")
        note.setWordWrap(True)
        v.addWidget(note)
        self.list = QVBoxLayout()
        self.list.setSpacing(4)
        v.addLayout(self.list)
        self.rebuild()
        eng = rules.engine(create=False)
        if eng is not None:
            eng.changed.connect(self.rebuild)

    def _master(self, on):
        eng = rules.engine()
        eng.changed.connect(self.rebuild, Qt.ConnectionType.UniqueConnection)
        eng.set_on(on)
        self.rebuild()

    def rebuild(self):
        while self.list.count():
            it = self.list.takeAt(0)
            wd = it.widget()
            if wd is not None:
                wd.hide()
                wd.deleteLater()
        rs = rules.rules()
        eng = rules.engine(create=False)
        active = set(eng.active_ids()) if eng is not None and rules.prefs.get("rules_on") else set()
        if not rs:
            lab = QLabel(t("rule_none"))
            lab.setObjectName("Secondary")
            self.list.addWidget(lab)
            return
        for r in rs:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            cb = QCheckBox(r.get("name") or rules.describe(r, self.vendor)[0])
            cb.setChecked(bool(r.get("enabled")))
            cb.toggled.connect(lambda on, rid=r["id"]: self._enable(rid, on))
            h.addWidget(cb)
            cond, acts = rules.describe(r, self.vendor)
            lab = QLabel(f"{cond} → {', '.join(acts)}")
            lab.setObjectName("Secondary")
            h.addWidget(lab, 1)
            if r["id"] in active:
                b = QLabel(t("rule_active"))
                b.setObjectName("Badge")
                h.addWidget(b)
            more = QPushButton("•••")
            more.setObjectName("Pill")
            more.clicked.connect(lambda _c=False, rr=r, w=more: self._menu(rr, w))
            h.addWidget(more)
            self.list.addWidget(row)

    def _menu(self, r, w):
        m = QMenu(self)
        m.addAction(t("rule_edit")).triggered.connect(lambda: self.edit(r))
        m.addAction(t("rule_run_now")).triggered.connect(lambda: self.run_now(r))
        m.addSeparator()
        m.addAction(t("delete")).triggered.connect(lambda: self.delete(r))
        m.exec(w.mapToGlobal(w.rect().bottomLeft()))

    def _enable(self, rid, on):
        rs = rules.rules()
        for r in rs:
            if r["id"] == rid:
                r["enabled"] = on
        rules.save_rules(rs)
        eng = rules.engine(create=False)
        if eng is not None:
            eng.apply()

    def add(self):
        self.edit(rules.new_rule(), new=True)

    def edit(self, r, new=False):
        d = RuleDialog(self, r, self.vendor)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        rs = rules.rules()
        if new:
            rs.append(d.rule)
        else:
            rs = [d.rule if x["id"] == r["id"] else x for x in rs]
        rules.save_rules(rs)
        eng = rules.engine(create=False)
        if eng is not None:
            eng.apply()
        self.rebuild()

    def run_now(self, r):
        cond, acts = rules.describe(r, self.vendor)
        if actions.confirm(self, t("rule_run_now"), t("rule_run_confirm") + "\n\n• " + "\n• ".join(acts),
                           t("apply"), destructive=False):
            rules.engine().run_now(r)

    def delete(self, r):
        if not actions.confirm(self, t("delete"), t("rule_delete_confirm", name=r.get("name")), t("delete")):
            return
        eng = rules.engine(create=False)
        if eng is not None and r["id"] in eng.active_ids():
            eng._deactivate(r["id"], r)
        rules.save_rules([x for x in rules.rules() if x["id"] != r["id"]])
        if eng is not None:
            eng.apply()
        self.rebuild()
