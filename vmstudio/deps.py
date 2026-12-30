"""Distro packages needed by VM Studio and the (consent-gated) installer."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from .runner import Result

CONFIRM_WORD = "INSTALL"
ELEVATORS = ("sudo", "pkexec")

# The one table of package names. Keys of the inner dicts are logical
# components that the doctor reports as missing.
PACKAGES: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "debian": {
        "libvirt": ("libvirt-daemon-system", "libvirt-clients"),
        "qemu": ("qemu-system-x86", "qemu-utils"),
        "ovmf": ("ovmf",),
        "swtpm": ("swtpm",),
    },
    "fedora": {
        "libvirt": ("libvirt-daemon-kvm", "libvirt-client"),
        "qemu": ("qemu-kvm", "qemu-img"),
        "ovmf": ("edk2-ovmf",),
        "swtpm": ("swtpm",),
    },
    "arch": {
        "libvirt": ("libvirt",),
        "qemu": ("qemu-system-x86", "qemu-img"),
        "ovmf": ("edk2-ovmf",),
        "swtpm": ("swtpm",),
    },
    "opensuse": {
        "libvirt": ("libvirt-daemon-qemu", "libvirt-client"),
        "qemu": ("qemu-x86", "qemu-tools"),
        "ovmf": ("qemu-ovmf-x86_64",),
        "swtpm": ("swtpm",),
    },
}

_INSTALL_PREFIX: Dict[str, Tuple[str, ...]] = {
    "debian": ("apt-get", "install", "-y"),
    "fedora": ("dnf", "install", "-y"),
    "arch": ("pacman", "-S", "--needed", "--noconfirm"),
    "opensuse": ("zypper", "--non-interactive", "install"),
}


def build_install_command(family: str, missing: Sequence[str],
                          elevator: str = "sudo") -> List[str]:
    """argv list to install the packages for the missing components."""
    if family not in PACKAGES:
        raise ValueError("unknown distro family: %r" % (family,))
    if elevator not in ELEVATORS:
        raise ValueError("elevator must be one of %s" % ", ".join(ELEVATORS))
    pkgs: List[str] = []
    for comp in missing:
        if comp not in PACKAGES[family]:
            raise ValueError("unknown component: %r" % (comp,))
        for p in PACKAGES[family][comp]:
            if p not in pkgs:
                pkgs.append(p)
    if not pkgs:
        raise ValueError("nothing to install")
    return [elevator, *_INSTALL_PREFIX[family], *pkgs]


@dataclass(frozen=True)
class InstallOutcome:
    status: str  # "dry-run", "refused", "done" or "failed"
    argv: Tuple[str, ...]
    reason: Optional[str] = None  # i18n key when refused
    result: Optional[Result] = None


def install_deps(family: str, missing: Sequence[str], runner, yes: bool = False,
                 confirm_word: Optional[str] = None,
                 elevator: str = "sudo") -> InstallOutcome:
    """Dry-run unless yes=True and confirm_word == "INSTALL".

    Anything else that asks to install is refused and runs nothing.
    """
    argv = tuple(build_install_command(family, missing, elevator))
    if not yes:
        return InstallOutcome("dry-run", argv)
    if confirm_word is None:
        return InstallOutcome("refused", argv, "deps.refused_no_consent")
    if confirm_word != CONFIRM_WORD:
        return InstallOutcome("refused", argv, "deps.refused_bad_word")
    res = runner.run(list(argv), timeout=1800)
    return InstallOutcome("done" if res.ok else "failed", argv, None, res)
