"""Host readiness checks (injectable environment, no side effects)."""

import os
import shlex
import shutil
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

from . import deps, i18n
from .runner import Runner

OVMF_PATHS = (
    "/usr/share/OVMF/OVMF_CODE.fd",
    "/usr/share/OVMF/OVMF_CODE_4M.fd",
    "/usr/share/OVMF/OVMF_CODE.secboot.fd",
    "/usr/share/edk2/ovmf/OVMF_CODE.fd",
    "/usr/share/edk2/x64/OVMF_CODE.4m.fd",
    "/usr/share/edk2/x64/OVMF_CODE.fd",
    "/usr/share/edk2-ovmf/x64/OVMF_CODE.fd",
    "/usr/share/qemu/ovmf-x86_64-code.bin",
    "/usr/share/qemu/OVMF_CODE.fd",
)
SERVICES = ("libvirtd", "virtqemud")
BINARIES = (("virsh", "libvirt"), ("qemu-img", "qemu"),
            ("qemu-system-x86_64", "qemu"))

_FAMILY_BY_ID = {
    "debian": "debian", "ubuntu": "debian",
    "fedora": "fedora", "rhel": "fedora", "centos": "fedora",
    "arch": "arch",
    "opensuse": "opensuse", "suse": "opensuse",
}


@dataclass
class DoctorEnv:
    cpuinfo: str
    os_release: str
    which: Callable[[str], Optional[str]]
    dev_kvm_exists: bool
    dev_kvm_access: bool
    groups: Sequence[str]
    runner: object
    path_exists: Callable[[str], bool] = os.path.exists


def real_env() -> DoctorEnv:
    def read(p):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    try:
        import grp
        groups = [grp.getgrgid(g).gr_name for g in os.getgroups()]
    except (ImportError, KeyError):
        groups = []
    return DoctorEnv(
        cpuinfo=read("/proc/cpuinfo"), os_release=read("/etc/os-release"),
        which=shutil.which, dev_kvm_exists=os.path.exists("/dev/kvm"),
        dev_kvm_access=os.access("/dev/kvm", os.R_OK | os.W_OK),
        groups=groups, runner=Runner())


def detect_family(os_release: str) -> Optional[str]:
    vals = {}
    for line in os_release.splitlines():
        k, sep, v = line.partition("=")
        if sep:
            vals[k.strip()] = v.strip().strip("\"'")
    ids = [vals.get("ID", "").lower()] + vals.get("ID_LIKE", "").lower().split()
    for i in ids:
        if i in _FAMILY_BY_ID:
            return _FAMILY_BY_ID[i]
        if i.startswith("opensuse"):
            return "opensuse"
    return None


@dataclass(frozen=True)
class Check:
    id: str
    status: str  # "ok", "warn" or "fail"
    message: str
    fix: Optional[str] = None
    needs: Tuple[str, ...] = ()  # deps.PACKAGES components


@dataclass
class Report:
    family: Optional[str]
    checks: List[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.status != "fail" for c in self.checks)

    @property
    def missing(self) -> List[str]:
        out: List[str] = []
        for c in self.checks:
            for n in c.needs:
                if n not in out:
                    out.append(n)
        return out

    def to_dict(self) -> dict:
        return {
            "family": self.family, "ok": self.ok, "missing": self.missing,
            "checks": [{"id": c.id, "status": c.status, "message": c.message,
                        "fix": c.fix} for c in self.checks],
        }


def _listed(out: str, name: str) -> Optional[str]:
    """State column for `name` in `virsh *-list --all` output, else None."""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == name:
            return parts[1]
    return None


def run_doctor(env: DoctorEnv, lang: str = "en") -> Report:
    family = detect_family(env.os_release)
    rep = Report(family)

    def add(cid, status, key, fix=None, needs=(), **fmt):
        if needs and family:
            fix = shlex.join(deps.build_install_command(family, needs))
        rep.checks.append(Check(cid, status, i18n.t(key, lang, **fmt), fix,
                                tuple(needs)))

    # CPU virtualization flag
    flags = set()
    for line in env.cpuinfo.splitlines():
        if line.startswith("flags"):
            flags.update(line.partition(":")[2].split())
    if "vmx" in flags or "svm" in flags:
        add("cpu", "ok", "doctor.cpu.ok")
    else:
        add("cpu", "fail", "doctor.cpu.fail")

    # /dev/kvm
    mod = "kvm_intel" if "vmx" in flags else "kvm_amd" if "svm" in flags else None
    if not env.dev_kvm_exists:
        add("kvm", "fail", "doctor.kvm.missing",
            fix="sudo modprobe " + mod if mod else None)
    elif not env.dev_kvm_access:
        add("kvm", "fail", "doctor.kvm.denied", fix="sudo usermod -aG kvm $USER")
    else:
        add("kvm", "ok", "doctor.kvm.ok")
    if {"kvm", "libvirt"} & set(env.groups):
        add("groups", "ok", "doctor.groups.ok")
    else:
        add("groups", "warn", "doctor.groups.warn",
            fix="sudo usermod -aG libvirt,kvm $USER")

    # binaries
    for binary, comp in BINARIES:
        if env.which(binary):
            add(binary, "ok", "doctor.bin.ok", name=binary)
        else:
            add(binary, "fail", "doctor.bin.fail", needs=(comp,), name=binary)
    have_virsh = bool(env.which("virsh"))

    # libvirt daemon
    active = None
    for svc in SERVICES:
        r = env.runner.run(["systemctl", "is-active", svc])
        if r.ok and r.stdout.strip() == "active":
            active = svc
            break
    if active:
        add("service", "ok", "doctor.service.ok", name=active)
    else:
        add("service", "fail", "doctor.service.fail",
            fix="sudo systemctl enable --now libvirtd")

    # firmware / tpm (optional)
    ovmf = next((p for p in OVMF_PATHS if env.path_exists(p)), None)
    if ovmf:
        add("ovmf", "ok", "doctor.ovmf.ok", path=ovmf)
    else:
        add("ovmf", "warn", "doctor.ovmf.warn", needs=("ovmf",))
    if env.which("swtpm"):
        add("swtpm", "ok", "doctor.swtpm.ok")
    else:
        add("swtpm", "warn", "doctor.swtpm.warn", needs=("swtpm",))

    # default network / pool (need virsh)
    if have_virsh:
        for cid, sub, fix_def in (
                ("network", "net", "sudo virsh net-define /usr/share/libvirt/networks/default.xml"),
                ("pool", "pool",
                 "sudo virsh pool-define-as default dir --target /var/lib/libvirt/images")):
            r = env.runner.run(["virsh", sub + "-list", "--all"])
            state = _listed(r.stdout, "default") if r.ok else None
            if state is None:
                add(cid, "warn", "doctor.%s.missing" % cid, fix=fix_def)
            elif state != "active":
                add(cid, "warn", "doctor.%s.inactive" % cid,
                    fix="sudo virsh %s-start default" % sub)
            else:
                add(cid, "ok", "doctor.%s.ok" % cid)
    return rep
