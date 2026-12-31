"""Command line interface: vm-studio-cli."""

import argparse
import json
import shlex
import sys
from typing import List, Optional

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
    sub = p.add_subparsers(dest="cmd")
    lp = sub.add_parser("limits", help="check a VM size against host limits")
    lp.add_argument("--vcpus", type=_pos_int, required=True)
    lp.add_argument("--ram-mib", type=_pos_int, required=True)
    lp.add_argument("--disk-gib", type=_pos_int, required=True)
    lp.add_argument("--json", action="store_true", help="machine-readable output")
    lp.add_argument("--lang", choices=i18n.LANGS, default="en")
    dp = sub.add_parser("doctor", help="check that this host can run KVM VMs")
    dp.add_argument("--json", action="store_true", help="machine-readable output")
    dp.add_argument("--lang", choices=i18n.LANGS, default="en")
    ip = sub.add_parser("install-deps", help="install missing packages (dry-run by default)")
    ip.add_argument("--yes", action="store_true",
                    help="really install; asks you to type INSTALL")
    ip.add_argument("--elevate", choices=deps.ELEVATORS, default="sudo")
    ip.add_argument("--lang", choices=i18n.LANGS, default="en")
    xp = sub.add_parser("xml", help="print domain XML (does not define anything)")
    xp.add_argument("--name", required=True)
    xp.add_argument("--vcpus", type=_pos_int, required=True)
    xp.add_argument("--ram-mib", type=_pos_int, required=True)
    xp.add_argument("--disk", required=True, help="disk image path")
    xp.add_argument("--iso", default=None)
    xp.add_argument("--uefi", action="store_true")
    xp.add_argument("--uri-kind", choices=xmlgen.URI_KINDS, default="system")
    xp.add_argument("--graphics", choices=xmlgen.GRAPHICS, default="spice")
    xp.add_argument("--lang", choices=i18n.LANGS, default="en")
    return p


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


def main(argv: Optional[List[str]] = None, host: Optional[limits.HostInfo] = None,
         out=None, env: Optional[doctor.DoctorEnv] = None, runner=None,
         input_fn=input) -> int:
    out = out or sys.stdout
    parser = _parser()
    args = parser.parse_args(argv)
    if args.cmd == "doctor":
        return _doctor(args, env, out)
    if args.cmd == "install-deps":
        return _install(args, env, runner, input_fn, out)
    if args.cmd == "xml":
        return _xml(args, out)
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
