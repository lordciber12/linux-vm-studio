"""Command line interface: vm-studio-cli."""

import argparse
import json
import shlex
import sys
from typing import List, Optional

from . import backend as be
from . import deps, doctor, i18n, limits, validate, xmlgen
from .runner import Runner


def _pos_int(s: str) -> int:
    try:
        return validate.positive_int(s)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="vm-studio-cli",
                                description="Linux VM Studio (alpha)")
    p.add_argument("--demo", action="store_true",
                   help="use an in-memory backend with 2 fake VMs (touches nothing)")
    p.add_argument("--uri", default=be.DEFAULT_URI,
                   help="libvirt connection URI (default: %(default)s)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--lang", choices=i18n.LANGS, default="en")
    # Global flags are also accepted after the subcommand; SUPPRESS keeps a
    # value given before the subcommand from being overwritten by a default.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--demo", action="store_true", default=argparse.SUPPRESS,
                        help=argparse.SUPPRESS)
    common.add_argument("--uri", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help=argparse.SUPPRESS)
    common.add_argument("--lang", choices=i18n.LANGS, default=argparse.SUPPRESS,
                        help=argparse.SUPPRESS)
    sub = p.add_subparsers(dest="cmd")

    def add(group, name, **kw):
        return group.add_parser(name, parents=[common], **kw)

    lp = add(sub, "limits", help="check a VM size against host limits")
    lp.add_argument("--vcpus", type=_pos_int, required=True)
    lp.add_argument("--ram-mib", type=_pos_int, required=True)
    lp.add_argument("--disk-gib", type=_pos_int, required=True)
    dp = add(sub, "doctor", help="check that this host can run KVM VMs")
    ip = add(sub, "install-deps", help="install missing packages (dry-run by default)")
    ip.add_argument("--yes", action="store_true",
                    help="really install; asks you to type INSTALL")
    ip.add_argument("--elevate", choices=deps.ELEVATORS, default="sudo")
    xp = add(sub, "xml", help="print domain XML (does not define anything)")
    xp.add_argument("--name", required=True)
    xp.add_argument("--vcpus", type=_pos_int, required=True)
    xp.add_argument("--ram-mib", type=_pos_int, required=True)
    xp.add_argument("--disk", required=True, help="disk image path")
    xp.add_argument("--iso", default=None)
    xp.add_argument("--uefi", action="store_true")
    xp.add_argument("--uri-kind", choices=xmlgen.URI_KINDS, default="system")
    xp.add_argument("--graphics", choices=xmlgen.GRAPHICS, default="spice")
    add(sub, "gui", help="open the graphical interface (needs tkinter)")
    _vm_parsers(sub, add)
    return p


def _vm_parsers(sub, add) -> None:
    add(sub, "list", help="list VMs")
    cp = add(sub, "create", help="define a VM that boots from a local ISO")
    cp.add_argument("name")
    cp.add_argument("--iso", required=True, help="local .iso file (never downloaded)")
    cp.add_argument("--vcpus", type=_pos_int, required=True)
    cp.add_argument("--ram-mib", type=_pos_int, required=True)
    cp.add_argument("--disk-gib", type=_pos_int, required=True)
    cp.add_argument("--uefi", action="store_true")
    cp.add_argument("--sha256", default=None, metavar="HEX",
                    help="expected SHA-256 of the ISO; refuse on mismatch")
    mp = add(sub, "import", help="import a qcow2/raw/vmdk/vdi image as a VM")
    mp.add_argument("name")
    mp.add_argument("--image", required=True, help="local image file")
    mp.add_argument("--vcpus", type=_pos_int, required=True)
    mp.add_argument("--ram-mib", type=_pos_int, required=True)
    mp.add_argument("--uefi", action="store_true")
    add(sub, "start", help="start a VM").add_argument("name")
    op = add(sub, "stop", help="ask a VM to shut down (--force: power off)")
    op.add_argument("name")
    op.add_argument("--force", action="store_true", help="hard power-off (needs --yes)")
    op.add_argument("--yes", action="store_true", help="confirm --force")
    xp = add(sub, "delete", help="undefine a shut-off VM")
    xp.add_argument("name")
    xp.add_argument("--remove-disk", action="store_true",
                    help="also delete its disk files inside the app storage dir")
    xp.add_argument("--yes", action="store_true", help="confirm the deletion")
    sp = add(sub, "snapshot", help="manage snapshots")
    ssub = sp.add_subparsers(dest="snap_cmd")
    for nm in ("create", "restore", "delete"):
        q = add(ssub, nm)
        q.add_argument("name")
        q.add_argument("snapshot")
        if nm == "restore":
            q.add_argument("--yes", action="store_true", help="confirm the restore")
    add(ssub, "list").add_argument("name")
    dk = add(sub, "disk", help="disk information and growing")
    dsub = dk.add_subparsers(dest="disk_cmd")
    add(dsub, "info").add_argument("name")
    gp = add(dsub, "grow")
    gp.add_argument("name")
    gp.add_argument("--size-gib", type=_pos_int, required=True,
                    help="new total size (must be larger than now)")
    ep = add(sub, "edit", help="change vCPUs/RAM/disk of a shut-off VM")
    ep.add_argument("name")
    ep.add_argument("--vcpus", type=_pos_int)
    ep.add_argument("--ram-mib", type=_pos_int)
    ep.add_argument("--disk-gib", type=_pos_int, help="grow only")


def _doctor(args, env, out) -> int:
    rep = doctor.run_doctor(env or doctor.real_env(), args.lang)
    if args.json:
        print(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2), file=out)
        return 0 if rep.ok else 1
    if rep.family:
        print(i18n.t("doctor.family", args.lang, family=rep.family), file=out)
    else:
        print(i18n.t("doctor.family_unknown", args.lang), file=out)
    for c in rep.checks:
        print("[%s] %s" % (c.status.upper(), c.message), file=out)
        if c.fix:
            print(i18n.t("doctor.fix", args.lang, cmd=c.fix), file=out)
    print(i18n.t("doctor.summary_ok" if rep.ok else "doctor.summary_fail",
                 args.lang), file=out)
    return 0 if rep.ok else 1


def _install(args, env, runner, input_fn, out) -> int:
    rep = doctor.run_doctor(env or doctor.real_env(), args.lang)
    if rep.family is None:
        print(i18n.t("deps.unknown_family", args.lang), file=sys.stderr)
        return 2
    if not rep.missing:
        print(i18n.t("deps.nothing", args.lang), file=out)
        return 0
    cmd = shlex.join(deps.build_install_command(rep.family, rep.missing, args.elevate))
    word = None
    if args.yes:
        print(cmd, file=out)
        word = input_fn(i18n.t("deps.prompt", args.lang))
    runner = runner or (env.runner if env else Runner())
    res = deps.install_deps(rep.family, rep.missing, runner, yes=args.yes,
                            confirm_word=word, elevator=args.elevate)
    if res.status == "dry-run":
        print(i18n.t("deps.dry_run", args.lang), file=out)
        print(cmd, file=out)
        print(i18n.t("deps.rerun", args.lang), file=out)
        return 0
    if res.status == "refused":
        print(i18n.t(res.reason, args.lang), file=out)
        return 1
    if res.status == "failed":
        print(i18n.t("deps.failed", args.lang, code=res.result.returncode), file=out)
        return res.result.returncode or 1
    print(i18n.t("deps.done", args.lang), file=out)
    return 0


def _xml(args, out) -> int:
    try:
        name = validate.vm_name(args.name)
        disk = validate.local_path(args.disk)
        iso = validate.local_path(args.iso) if args.iso is not None else None
    except ValueError as e:
        print(i18n.t("xml.error", args.lang, error=e), file=sys.stderr)
        return 2
    print(xmlgen.build_domain_xml(name, args.vcpus, args.ram_mib, disk, iso,
                                  args.uefi, args.uri_kind, args.graphics), file=out)
    return 0


def _make_backend(args, host, runner) -> be.Backend:
    if args.demo:
        return be.FakeBackend.demo(host)
    return be.LibvirtBackend(runner=runner, uri=args.uri, host=host)


def _vm_command(args, backend: be.Backend):
    """Run a VM subcommand; returns (i18n key, params, json result)."""
    c, name = args.cmd, getattr(args, "name", None)
    if c == "list":
        return None, {}, [v.to_dict() for v in backend.list_vms()]
    if c == "create":
        backend.create_vm(name, args.iso, args.vcpus, args.ram_mib, args.disk_gib,
                          uefi=args.uefi, checksum=args.sha256)
        return "ok.created", {"name": name}, None
    if c == "import":
        backend.import_image(name, args.image, args.vcpus, args.ram_mib,
                             uefi=args.uefi)
        return "ok.imported", {"name": name}, None
    if c == "start":
        backend.start(name)
        return "ok.started", {"name": name}, None
    if c == "stop":
        if args.force:
            backend.force_stop(name, confirm=args.yes)
            return "ok.force_stopped", {"name": name}, None
        backend.stop(name)
        return "ok.stopped", {"name": name}, None
    if c == "delete":
        backend.delete_vm(name, remove_disk=args.remove_disk, confirm=args.yes)
        return "ok.deleted", {"name": name}, None
    if c == "snapshot":
        sc = args.snap_cmd
        if sc == "list":
            return None, {}, backend.snapshot_list(name)
        snap = args.snapshot
        if sc == "create":
            backend.snapshot_create(name, snap)
            return "ok.snap_created", {"name": name, "snapshot": snap}, None
        if sc == "restore":
            backend.snapshot_restore(name, snap, confirm=args.yes)
            return "ok.snap_restored", {"name": name, "snapshot": snap}, None
        backend.snapshot_delete(name, snap)
        return "ok.snap_deleted", {"name": name, "snapshot": snap}, None
    if c == "disk":
        if args.disk_cmd == "info":
            return None, {}, backend.disk_info(name).to_dict()
        backend.disk_grow(name, args.size_gib)
        return "ok.disk_grown", {"name": name, "size": args.size_gib}, None
    backend.edit_resources(name, vcpus=args.vcpus, ram_mib=args.ram_mib,
                           disk_gib=args.disk_gib)
    return "ok.edited", {"name": name}, None


def _render(args, key, params, result, out) -> None:
    lang = args.lang
    if args.json:
        doc = {"ok": True}
        if key:
            doc["message"] = i18n.t(key, lang, **params)
        if result is not None:
            doc["result"] = result
        print(json.dumps(doc, ensure_ascii=False, indent=2), file=out)
    elif key:
        print(i18n.t(key, lang, **params), file=out)
    elif args.cmd == "list":
        if not result:
            print(i18n.t("list.empty", lang), file=out)
        else:
            print(i18n.t("list.header", lang), file=out)
            for v in result:
                print("%s  %s  %d  %d" % (v["name"], v["state"], v["vcpus"],
                                         v["ram_mib"]), file=out)
    elif args.cmd == "snapshot":
        print("\n".join(result) if result else i18n.t("snap.none", lang), file=out)
    else:
        print(i18n.t("disk.info", lang, path=result["path"], format=result["format"],
                     virtual_gib=result["virtual_gib"],
                     actual_mib=result["actual_size"] // (1024 * 1024)), file=out)


def _vm(args, host, runner, backend, out) -> int:
    try:
        backend = backend or _make_backend(args, host, runner)
        key, params, result = _vm_command(args, backend)
    except (ValueError, be.BackendError) as e:
        refusal = isinstance(e, be.BackendError)
        msg = e.message(args.lang) if refusal else i18n.t(
            "be.invalid_arg", args.lang, error=e)
        code = 1 if refusal else 2
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False,
                             indent=2), file=out)
        else:
            print(msg, file=sys.stderr)
        return code
    _render(args, key, params, result, out)
    return 0


VM_COMMANDS = ("list", "create", "import", "start", "stop", "delete", "snapshot",
               "disk", "edit")


def main(argv: Optional[List[str]] = None, host: Optional[limits.HostInfo] = None,
         out=None, env: Optional[doctor.DoctorEnv] = None, runner=None,
         input_fn=input, backend: Optional[be.Backend] = None) -> int:
    out = out or sys.stdout
    parser = _parser()
    args = parser.parse_args(argv)
    if args.cmd == "gui":
        from . import gui  # imported lazily: tkinter is optional
        given = "--lang" in (sys.argv[1:] if argv is None else argv)
        return gui.run(demo=args.demo, uri=args.uri, lang=args.lang if given else None)
    if args.cmd == "doctor":
        return _doctor(args, env, out)
    if args.cmd == "install-deps":
        return _install(args, env, runner, input_fn, out)
    if args.cmd == "xml":
        return _xml(args, out)
    if args.cmd in VM_COMMANDS:
        if (args.cmd == "snapshot" and not args.snap_cmd) or (
                args.cmd == "disk" and not args.disk_cmd):
            parser.print_usage(sys.stderr)
            return 2
        return _vm(args, host, runner, backend, out)
    if args.cmd != "limits":
        parser.print_usage(sys.stderr)
        return 2
    if host is None:
        try:
            host = limits.read_host_info()
        except (OSError, ValueError) as e:
            print("error: cannot read host info: %s" % e, file=sys.stderr)
            return 2
    res = limits.check_request(args.vcpus, args.ram_mib, args.disk_gib, host)
    msgs = res.messages(args.lang)
    if args.json:
        doc = {
            "ok": res.ok,
            "errors": msgs,
            "host": {"threads": host.threads, "ram_mib": host.ram_mib,
                     "disk_free_gib": host.disk_free_gib},
            "max": {"vcpus": limits.max_vcpus(host),
                    "ram_mib": limits.max_ram_mib(host),
                    "disk_gib": limits.max_disk_gib(host)},
            "profiles": {p: limits.suggest(p, host) for p in limits.PROFILES},
        }
        print(json.dumps(doc, ensure_ascii=False, indent=2), file=out)
    elif res.ok:
        print(i18n.t("limits.ok", args.lang), file=out)
    else:
        for m in msgs:
            print(m, file=out)
    return 0 if res.ok else 1
