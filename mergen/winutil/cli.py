"""`mergen tweaks …` komutları (Windows ayarları, Chris Titus Tech WinUtil'den uyarlandı, MIT).

    tweaks list [essential|advanced|preferences|performance]
    tweaks show <ad>
    tweaks apply <ad…> [--option <seçenek>] [--restore-point] [--yes]
    tweaks undo <ad…> [--yes]          tweaks undo-list
    tweaks presets                     tweaks preset <Standard|Minimal|Advanced> [--yes]
    tweaks actions                     tweaks action <kimlik> [--yes]
    tweaks status                      tweaks updates
    tweaks dns [<sağlayıcı|DHCP> [--yes]]
    tweaks features                    tweaks feature <kimlik> [--disable] [--yes]

--yes verilmezse hiçbir şey değişmez: tam değişiklik listesi döner (NeedsYes)."""
from ..i18n import is_tr
from . import actions, engine


class NeedsYes(Exception):
    pass


class Usage(Exception):
    pass


def _L(tr, en):
    return tr if is_tr() else en


def _opts(args, flags=(), values=()):
    o, rest = {}, []
    it = iter(args)
    for a in it:
        if a.startswith("--") and a[2:] in flags:
            o[a[2:]] = True
        elif a.startswith("--") and a[2:] in values:
            o[a[2:]] = next(it, None)
        else:
            rest.append(a)
    return o, rest


def _state_text(st):
    if st is True:
        return _L("uygulanmış", "applied")
    if st is False:
        return _L("uygulanmamış", "not applied")
    if st is None:
        return "?"
    return str(st)


def _resolve(names):
    out = []
    for n in names:
        hits = engine.find(n)
        if not hits:
            raise Usage(_L("ayar bulunamadı: ", "no tweak matches: ") + n)
        if len(hits) > 1:
            raise Usage(_L("birden çok ayar eşleşti (" + n + "): ", "several tweaks match (" + n + "): ")
                        + ", ".join(t.id for t in hits[:12]))
        out.append(hits[0])
    return out


def _describe(steps):
    lines = []
    for s in steps:
        tag = {"reg": "reg", "svc": "svc", "script": "ps1", "explorer": "exp", "raw": "ps1"}.get(s.kind, s.kind)
        lines.append(f"  [{tag}{'*' if s.admin else ' '}] {s.describe()}")
    return lines


def _confirm(yes, title, steps, extra=""):
    if yes:
        return
    body = "\n".join(_describe(steps)) if steps else _L("  (değişiklik yok)", "  (nothing to change)")
    raise NeedsYes(title + "\n" + body + ("\n" + extra if extra else "") + "\n"
                   + _L("(* = yönetici ister, tek UAC). Uygulamak için --yes ekle.",
                        "(* = needs admin, one UAC prompt). Add --yes to apply."))


def _result(res, as_json):
    if as_json:
        return res
    lines = [("✓ " if r.get("ok") else "✗ ") + (r.get("what") or r.get("id") or "")
             + ("" if r.get("ok") else f"  ({r.get('error')})") for r in res.get("results", [])]
    lines.append(_L("Tamam.", "Done.") if res.get("ok") else _L("Bazı adımlar başarısız; günlük: ",
                                                               "Some steps failed; log: ") + engine.log_path())
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------------ komutlar
def _list(args, as_json):
    group = args[0].lower() if args else None
    rows = []
    for tw in engine.tweaks():
        if group and tw.group != group:
            continue
        try:
            st = None if tw.action else engine.state(tw)
        except Exception:
            st = None
        rows.append({"id": tw.id, "name": tw.name, "group": tw.group, "kind": tw.kind, "state": st,
                     "reversible": tw.reversible, "blocked": bool(tw.blocked), "action": tw.action})
    if as_json:
        return rows
    out = []
    for g in ("essential", "advanced", "preferences", "performance", "other"):
        rs = [r for r in rows if r["group"] == g]
        if not rs:
            continue
        out.append(f"== {g}")
        for r in rs:
            flag = _L(" [engelli]", " [blocked]") if r["blocked"] else (_L(" [eylem]", " [action]") if r["action"] else "")
            out.append(f"  {r['id']:<44} {_state_text(r['state']):<14} {r['name']}{flag}")
    return "\n".join(out)


def _show(args, as_json):
    if not args:
        raise Usage("tweaks show <ad>")
    tw = _resolve([" ".join(args)])[0]
    st = None if tw.action else engine.state(tw)
    d = {"id": tw.id, "name": tw.name, "description": tw.desc, "group": tw.group, "kind": tw.kind, "state": st,
         "reversible": tw.reversible, "link": tw.link, "options": tw.combo_items,
         "registry": tw.registry + tw.combo_registry, "services": tw.services, "script": tw.invoke,
         "undo_script": tw.undo_script, "saved_for_undo": engine.undo_records().get(tw.id)}
    if as_json:
        return d
    lines = [f"{tw.name}  ({tw.id})", tw.desc, _L("Durum: ", "State: ") + _state_text(st)]
    if tw.combo_items:
        lines.append(_L("Seçenekler: ", "Options: ") + " | ".join(tw.combo_items))
    for r in d["registry"]:
        val = r.get("Value") if "Values" not in r else r["Values"]
        lines.append(f"  reg  {engine.display_path(r['Path'])}\\{r['Name']} = {val}  [{r.get('Type')}]"
                     f"  ({_L('özgün', 'original')}: {r.get('OriginalValue')})")
    for s in tw.services:
        lines.append(f"  svc  {s['Name']}: {s.get('OriginalType')} → {s.get('StartupType')}")
    for s in tw.invoke:
        lines.append("  ps1  " + s.strip().replace("\n", "\n       "))
    if tw.undo_script:
        lines.append(_L("Geri alma betiği:", "Undo script:"))
        for s in tw.undo_script:
            lines.append("  ps1  " + s.strip().replace("\n", "\n       "))
    if tw.blocked:
        lines.append(_L("mergen bu ayarı engelliyor (veri kaybı riski).", "mergen blocks this tweak (risk of data loss)."))
    return "\n".join(x for x in lines if x is not None)


def _apply(args, as_json):
    o, names = _opts(args, flags=("yes", "restore-point"), values=("option",))
    if not names:
        raise Usage("tweaks apply <ad…> [--option X] [--restore-point] [--yes]")
    tws = _resolve(names)
    for tw in tws:
        if tw.blocked:
            raise Usage(f"{tw.id}: " + _L("mergen bu ayarı engelliyor.", "blocked by mergen."))
        if tw.action:
            raise Usage(f"{tw.id}: " + _L("bu bir eylem; 'tweaks actions' / 'tweaks dns' kullan.",
                                          "this is an action; use 'tweaks actions' / 'tweaks dns'."))
    options = {tw.id: o.get("option") for tw in tws if tw.kind == "combo"}
    try:
        steps = [s for tw in tws for s in engine.plan(tw, option=options.get(tw.id))]
    except ValueError as e:
        raise Usage(str(e))
    rp = "mergen: " + ", ".join(tw.name for tw in tws) if o.get("restore-point") else None
    if not steps and not rp:
        return {"ok": True, "results": []} if as_json else _L("Zaten uygulanmış.", "Already applied.")
    _confirm(o.get("yes"), _L("Uygulanacak:", "Will apply:"), steps,
             _L("  + sistem geri yükleme noktası", "  + system restore point") if rp else "")
    return _result(engine.apply([tw.id for tw in tws], options, rp), as_json)


def _undo(args, as_json):
    o, names = _opts(args, flags=("yes",))
    if not names:
        raise Usage("tweaks undo <ad…> [--yes]")
    tws = _resolve(names)
    steps = [s for tw in tws for s in engine.plan(tw, undo=True)]
    _confirm(o.get("yes"), _L("Geri alınacak:", "Will undo:"), steps)
    return _result(engine.undo([tw.id for tw in tws]), as_json)


def _undo_list(args, as_json):
    recs = {k: v for k, v in engine.undo_records().items() if not k.startswith("__")}
    if as_json:
        return recs
    if not recs:
        return _L("Kayıtlı geri alma yok.", "Nothing saved for undo.")
    return "\n".join(f"  {k:<44} {v.get('applied', '')}  ({len(v.get('registry', []))} reg, "
                     f"{len(v.get('services', []))} svc)" for k, v in recs.items())


def _presets(args, as_json):
    p = {k: v for k, v in engine.presets().items() if k != "AppxDefault"}
    if as_json:
        return p
    return "\n".join(f"{k}: " + ", ".join(v) for k, v in p.items())


def _preset(args, as_json):
    o, rest = _opts(args, flags=("yes", "restore-point"))
    p = engine.presets()
    name = next((k for k in p if rest and k.lower() == rest[0].lower() and k != "AppxDefault"), None)
    if not name:
        raise Usage("tweaks preset <" + "|".join(k for k in p if k != "AppxDefault") + ">")
    ids = [x for x in p[name] if x in engine.load("tweaks") and not engine.tweak(x).blocked
           and not engine.tweak(x).action]
    return _apply(ids + (["--yes"] if o.get("yes") else []) + (["--restore-point"] if o.get("restore-point") else []),
                  as_json)


def _actions(args, as_json):
    rows = [{"id": k, "risk": v[1]} for k, v in actions.ACTIONS.items()]
    links = actions.LINKS
    if as_json:
        return {"actions": rows, "links": links}
    return "\n".join([f"  {r['id']:<18} {r['risk']}" for r in rows] +
                     [_L("Yalnızca resmi sayfa açılanlar:", "Official page only:")] +
                     [f"  {k:<18} {u}" for k, u in links.items()])


def _action(args, as_json):
    o, rest = _opts(args, flags=("yes", "restore-point"))
    if not rest or rest[0] not in actions.ACTIONS:
        raise Usage("tweaks action <" + "|".join(actions.ACTIONS) + ">")
    aid = rest[0]
    steps = actions.action_steps(aid)
    if not o.get("yes"):
        raise NeedsYes(_L("Yükseltilmiş PowerShell'de çalışacak betik:", "Script to run in elevated PowerShell:")
                       + "\n" + steps[0].text + "\n" + _L("Uygulamak için --yes ekle.", "Add --yes to apply."))
    return _result(actions.run_action(aid, "mergen: " + aid if o.get("restore-point") else None), as_json)


def _updates(args, as_json):
    m = actions.update_mode()
    return {"mode": m} if as_json else m


def _dns(args, as_json):
    o, rest = _opts(args, flags=("yes",))
    ads = actions.adapters()
    if not rest:
        if as_json:
            return {"adapters": ads, "providers": list(actions.dns_providers())}
        return "\n".join([f"  {a['name']}: {', '.join(a['dns']) or '—'}" + (_L(" (elle)", " (static)") if a["static"]
                                                                              else " (DHCP)") for a in ads] +
                         [_L("Sağlayıcılar: ", "Providers: ") + ", ".join(["DHCP"] + list(actions.dns_providers()))])
    prov = rest[0]
    if prov == "undo":
        if not o.get("yes"):
            raise NeedsYes(_L("Kaydedilen DNS ayarlarına dönülür. --yes ekle.", "Restores saved DNS. Add --yes."))
        r = actions.undo_dns()
        return _result(r, as_json) if r else _L("Kayıt yok.", "Nothing saved.")
    match = next((k for k in ["DHCP"] + list(actions.dns_providers()) if k.lower() == prov.lower()), None)
    if not match:
        raise Usage(_L("bilinmeyen sağlayıcı: ", "unknown provider: ") + prov)
    if not ads:
        raise Usage(_L("bağlı bağdaştırıcı yok", "no connected adapter"))
    _confirm(o.get("yes"), _L("DNS değişecek:", "DNS will change:"), actions.dns_steps(match, ads))
    return _result(actions.set_dns(match, ads), as_json)


def _features(args, as_json):
    rows = [{"id": k, "name": v.get("Content"), "category": v.get("category"), "features": v.get("feature") or []}
            for k, v in engine.features()]
    if as_json:
        return rows
    return "\n".join(f"  {r['id']:<36} [{r['category']}] {r['name']}" for r in rows)


def _feature(args, as_json):
    o, rest = _opts(args, flags=("yes", "disable"))
    feats = dict(engine.features())
    if not rest or rest[0] not in feats:
        raise Usage("tweaks feature <id> [--disable] [--yes]  (tweaks features)")
    d = feats[rest[0]]
    if d.get("category") == "Legacy Windows Panels":
        actions.open_panel(rest[0])
        return {"opened": rest[0]} if as_json else _L("Açıldı.", "Opened.")
    if d.get("category") != "Features" or d.get("Type") == "Button":
        raise Usage(_L("bu öğe bir özellik değil; 'tweaks action' kullan.", "not a feature; use 'tweaks action'."))
    steps = engine.feature_steps(rest[0], disable=o.get("disable"))
    _confirm(o.get("yes"), _L("Windows özellikleri:", "Windows features:"), steps)
    if not steps:
        return _L("Zaten bu durumda.", "Already in that state.")
    return _result(engine.execute(steps), as_json)


def _status(args, as_json):
    feats = [(k, d) for k, d in engine.features() if d.get("feature")]
    st = engine.feature_states([n for _, d in feats for n in d["feature"]])
    data = {"updates": actions.update_mode(),
            "dns": [{"adapter": a["name"], "servers": a["dns"], "static": a["static"]} for a in actions.adapters()],
            "features": {d.get("Content"): [st.get(n) for n in d["feature"]] for _, d in feats},
            "ultimate_plan": actions.ultimate_plan_present()}
    if as_json:
        return data
    lines = ["Windows Update: " + data["updates"], "DNS:"]
    lines += [f"  {x['adapter']}: {', '.join(x['servers']) or '—'}" for x in data["dns"]]
    lines.append(_L("Özellikler:", "Features:"))
    lines += [f"  {k}: {', '.join(str(v) for v in vs)}" for k, vs in data["features"].items()]
    lines.append("Ultimate Performance: " + (_L("var", "present") if data["ultimate_plan"] else _L("yok", "absent")))
    return "\n".join(lines)


COMMANDS = {"status": _status, "list": _list, "show": _show, "apply": _apply, "undo": _undo, "undo-list": _undo_list,
            "presets": _presets, "preset": _preset, "actions": _actions, "action": _action, "updates": _updates,
            "dns": _dns, "features": _features, "feature": _feature}


def run(args, as_json):
    if not args:
        return _list([], as_json)
    fn = COMMANDS.get(args[0])
    if fn is None:
        raise Usage(__doc__.split("\n\n")[1])
    return fn(args[1:], as_json)
