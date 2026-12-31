"""Command line interface: vm-studio-cli."""

import argparse
import json
import sys
from typing import List, Optional

from . import i18n, limits, validate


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
    return p


def main(argv: Optional[List[str]] = None, host: Optional[limits.HostInfo] = None,
         out=None) -> int:
    out = out or sys.stdout
    parser = _parser()
    args = parser.parse_args(argv)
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
