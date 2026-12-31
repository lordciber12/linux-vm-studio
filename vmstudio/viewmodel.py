"""Pure GUI logic (no tkinter): row formatting, resource bars, the new-VM
wizard state machine, doctor mapping and the install-consent dialog model."""

import os
import shlex
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from . import backend as be
from . import deps, i18n, limits, validate

# ------------------------------------------------------------- language

def default_lang(env: Optional[Dict[str, str]] = None) -> str:
    """Language from LC_ALL / LC_MESSAGES / LANG; Spanish if it starts with es."""
    env = os.environ if env is None else env
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = (env.get(var) or "").strip().lower()
        if val and val not in ("c", "posix"):
            return "es" if val.startswith("es") else "en"
    return "en"


# ------------------------------------------------------------ VM rows

PILL_GREEN, PILL_MUTED, PILL_AMBER = "green", "muted", "amber"


def state_pill(state: str, lang: str = "en") -> Tuple[str, str]:
    """(label, color role) for a backend/libvirt state string."""
    s = (state or "").lower().replace(" ", "_")
    if s == "running":
        return i18n.t("gui.state.running", lang), PILL_GREEN
    if s in ("shut_off", "shutoff", "stopped"):
        return i18n.t("gui.state.stopped", lang), PILL_MUTED
    if s in ("paused", "pmsuspended"):
        return i18n.t("gui.state.paused", lang), PILL_AMBER
    return i18n.t("gui.state.unknown", lang), PILL_MUTED


def format_ram(ram_mib: int) -> str:
    if ram_mib < 1024:
        return "%d MiB" % ram_mib
    gib = ram_mib / 1024
    return ("%d GiB" % gib) if ram_mib % 1024 == 0 else ("%.1f GiB" % gib)


@dataclass(frozen=True)
class VMRow:
    name: str
    state: str
    pill_label: str
    pill_role: str
    summary: str


def format_vm_row(vm, lang: str = "en") -> VMRow:
    label, role = state_pill(vm.state, lang)
    summary = i18n.t("gui.vm.summary", lang, vcpus=vm.vcpus, ram=format_ram(vm.ram_mib))
    return VMRow(vm.name, vm.state, label, role, summary)


def vm_actions(state: str) -> Dict[str, bool]:
    """Which action buttons make sense for a VM state."""
    s = (state or "").lower()
    running = s in ("running", "paused")
    off = s in ("shut_off", "shutoff")
    return {
        "start": off,
        "stop": running,
        "force_stop": running,
        "snapshot": True,
        "restore": True,
        "console": s == "running",
        "delete": off,
    }


# ------------------------------------------------------- resource bars

LEVEL_OK, LEVEL_WARN, LEVEL_OVER = "ok", "warn", "over"
WARN_FRACTION = 0.75


@dataclass(frozen=True)
class ResourceBar:
    kind: str       # "cpu", "ram" or "disk"
    value: int
    cap: int        # limits-guard cap for this resource
    fraction: float  # clamped to 0..1
    level: str      # ok / warn / over

    @property
    def over(self) -> bool:
        return self.level == LEVEL_OVER


def make_bar(kind: str, value: Optional[int], cap: int) -> ResourceBar:
    v = max(0, int(value or 0))
    if cap <= 0:
        frac, over = (1.0 if v > 0 else 0.0), v > 0
    else:
        raw = v / cap
        frac, over = min(1.0, raw), raw > 1.0
    level = LEVEL_OVER if over else LEVEL_WARN if frac >= WARN_FRACTION else LEVEL_OK
    return ResourceBar(kind, v, max(0, cap), frac, level)


def resource_bars(vcpus: Optional[int], ram_mib: Optional[int],
                  disk_gib: Optional[int], host: limits.HostInfo) -> List[ResourceBar]:
    """CPU/RAM/disk bars against the Limits guard caps for this host."""
    return [make_bar("cpu", vcpus, limits.max_vcpus(host)),
            make_bar("ram", ram_mib, limits.max_ram_mib(host)),
            make_bar("disk", disk_gib, limits.max_disk_gib(host))]


def bar_caption(bar: ResourceBar, lang: str = "en") -> str:
    if bar.kind == "cpu":
        return i18n.t("gui.bar.cpu_detail", lang, value=bar.value, max=bar.cap)
    if bar.kind == "ram":
        return i18n.t("gui.bar.ram_detail", lang, value=format_ram(bar.value),
                      max=format_ram(bar.cap))
    return i18n.t("gui.bar.disk_detail", lang, value=bar.value, max=bar.cap)


# ------------------------------------------------------------- wizard

STEP_SOURCE, STEP_RESOURCES, STEP_REVIEW, STEP_CREATE = (
    "source", "resources", "review", "create")
STEPS = (STEP_SOURCE, STEP_RESOURCES, STEP_REVIEW, STEP_CREATE)
SRC_ISO, SRC_IMPORT = "iso", "import"
IMAGE_EXTS = be.IMPORT_FORMATS + ("img",)


@dataclass(frozen=True)
class Issue:
    key: str
    params: Dict[str, object] = field(default_factory=dict)

    def message(self, lang: str = "en") -> str:
        p = dict(self.params)
        if "field" in p:  # an i18n key naming the offending input
            p["field"] = i18n.t(str(p["field"]), lang)
        return i18n.t(self.key, lang, **p)


def parse_int(value) -> Optional[int]:
    """Positive int from user text or int; None if it is not one."""
    try:
        return validate.positive_int(value.strip() if isinstance(value, str) else value)
    except ValueError:
        return None


@dataclass(frozen=True)
class Feedback:
    bars: Tuple[ResourceBar, ...]
    issues: Tuple[Issue, ...]

    @property
    def ok(self) -> bool:
        return not self.issues


def limits_feedback(vcpus, ram_mib, disk_gib, host: limits.HostInfo,
                    fixed_disk: bool = False) -> Feedback:
    """Live feedback for the resources step. With fixed_disk (importing an
    image) the disk is not user-chosen, so only the minimum is checked."""
    issues: List[Issue] = []
    v, r = parse_int(vcpus), parse_int(ram_mib)
    d = limits.MIN_DISK_GIB if fixed_disk else parse_int(disk_gib)
    for field_name, val in (("vcpus", v), ("ram", r), ("disk", d)):
        if val is None:
            issues.append(Issue("wiz.err.number", {"field": "wiz." + field_name}))
    if not issues:
        res = limits.check_request(v, r, d, host)
        issues = [Issue(x.key, dict(x.params)) for x in res.refusals]
    bars = resource_bars(v, r, None if fixed_disk else d, host)
    return Feedback(tuple(bars), tuple(issues))


@dataclass(frozen=True)
class CreateRequest:
    kind: str
    name: str
    path: str
    vcpus: int
    ram_mib: int
    disk_gib: int
    uefi: bool = False
    checksum: Optional[str] = None

    def apply(self, backend: "be.Backend") -> None:
        if self.kind == SRC_ISO:
            backend.create_vm(self.name, self.path, self.vcpus, self.ram_mib,
                              self.disk_gib, uefi=self.uefi, checksum=self.checksum)
        else:
            backend.import_image(self.name, self.path, self.vcpus, self.ram_mib,
                                 uefi=self.uefi)


class Wizard:
    """source (ISO or import) -> resources -> review -> create."""

    def __init__(self, host: limits.HostInfo,
                 exists: Callable[[str], bool] = os.path.isfile,
                 existing_names: Tuple[str, ...] = ()):
        self.host = host
        self._exists = exists
        self.existing_names = tuple(existing_names)
        self.step = STEP_SOURCE
        self.source_kind = SRC_ISO
        self.name = ""
        self.path = ""
        self.sha256 = ""
        self.uefi = False
        self.vcpus: object = ""
        self.ram_mib: object = ""
        self.disk_gib: object = ""
        self.done = False
        self.error: Optional[str] = None  # last create failure message
        self.apply_profile("balanced")

    # -- inputs ----------------------------------------------------
    def set_source(self, kind: str, name: str, path: str, sha256: str = "",
                   uefi: bool = False) -> None:
        if kind not in (SRC_ISO, SRC_IMPORT):
            raise ValueError("unknown source kind: %r" % (kind,))
        self._editable()
        self.source_kind, self.name, self.path = kind, name.strip(), path.strip()
        self.sha256, self.uefi = sha256.strip(), bool(uefi)

    def set_resources(self, vcpus, ram_mib, disk_gib) -> None:
        self._editable()
        self.vcpus, self.ram_mib, self.disk_gib = vcpus, ram_mib, disk_gib

    def apply_profile(self, profile: str) -> None:
        s = limits.suggest(profile, self.host)
        self.set_resources(s["vcpus"], s["ram_mib"], s["disk_gib"])

    def _editable(self) -> None:
        if self.step == STEP_CREATE:
            raise RuntimeError("the wizard is already creating the VM")

    @property
    def fixed_disk(self) -> bool:
        return self.source_kind == SRC_IMPORT

    # -- validation ------------------------------------------------
    def source_issues(self) -> List[Issue]:
        out: List[Issue] = []
        try:
            validate.vm_name(self.name)
        except ValueError:
            out.append(Issue("wiz.err.name"))
        else:
            if self.name in self.existing_names:
                out.append(Issue("be.exists", {"name": self.name}))
        iso = self.source_kind == SRC_ISO
        try:
            path = validate.local_path(self.path)
        except ValueError:
            out.append(Issue("wiz.err.path"))
            return out
        if "://" in path:
            out.append(Issue("be.iso_not_local"))
        elif iso and not path.lower().endswith(".iso"):
            out.append(Issue("be.iso_ext"))
        elif not iso and path.rsplit(".", 1)[-1].lower() not in IMAGE_EXTS:
            out.append(Issue("be.image_format", {
                "fmt": path.rsplit(".", 1)[-1].lower() if "." in path else "?",
                "allowed": ", ".join(be.IMPORT_FORMATS)}))
        elif not self._exists(path):
            out.append(Issue("be.iso_missing" if iso else "be.image_missing"))
        if iso and self.sha256:
            try:
                be.parse_checksum(self.sha256)
            except be.BackendError:
                out.append(Issue("be.checksum_format"))
        return out

    def feedback(self) -> Feedback:
        return limits_feedback(self.vcpus, self.ram_mib, self.disk_gib, self.host,
                               self.fixed_disk)

    def issues(self, step: Optional[str] = None) -> List[Issue]:
        step = step or self.step
        if step == STEP_SOURCE:
            return self.source_issues()
        if step == STEP_RESOURCES:
            return list(self.feedback().issues)
        if step == STEP_REVIEW:
            return self.source_issues() + list(self.feedback().issues)
        return []

    # -- transitions -----------------------------------------------
    def can_next(self) -> bool:
        return self.step != STEP_CREATE and not self.issues()

    def next(self) -> bool:
        """Advance if the current step validates. REVIEW -> CREATE is the
        explicit 'Create' action. Returns whether the step changed."""
        if not self.can_next():
            return False
        self.step = STEPS[STEPS.index(self.step) + 1]
        if self.step == STEP_CREATE:
            self.done, self.error = False, None
        return True

    def back(self) -> bool:
        if self.step in (STEP_SOURCE, STEP_CREATE):
            return False
        self.step = STEPS[STEPS.index(self.step) - 1]
        return True

    def request(self) -> CreateRequest:
        """The validated request; raises ValueError if any step is invalid."""
        if self.source_issues() or not self.feedback().ok:
            raise ValueError("wizard input is not valid")
        iso = self.source_kind == SRC_ISO
        disk = limits.MIN_DISK_GIB if self.fixed_disk else parse_int(self.disk_gib)
        return CreateRequest(
            self.source_kind, validate.vm_name(self.name),
            validate.local_path(self.path), parse_int(self.vcpus),
            parse_int(self.ram_mib), disk, self.uefi,
            be.parse_checksum(self.sha256) if iso and self.sha256 else None)

    def mark_done(self) -> None:
        if self.step == STEP_CREATE:
            self.done, self.error = True, None

    def mark_failed(self, message: str) -> None:
        """Creation failed: return to the review step, nothing is lost."""
        if self.step == STEP_CREATE:
            self.step, self.error, self.done = STEP_REVIEW, message, False


# ------------------------------------------------------ errors, console

def describe_error(exc: BaseException, lang: str = "en") -> str:
    """User-facing text for an exception raised by a backend operation."""
    if isinstance(exc, be.BackendError):
        return exc.message(lang)
    if isinstance(exc, ValueError):
        return i18n.t("be.invalid_arg", lang, error=exc)
    return "%s: %s" % (type(exc).__name__, exc)


@dataclass(frozen=True)
class ConsolePlan:
    argv: Optional[Tuple[str, ...]]  # viewer command, None if no viewer found
    display_uri: Optional[str]


def console_plan(name: str, conn_uri: str, display_uri: Optional[str],
                 which: Callable[[str], Optional[str]]) -> ConsolePlan:
    """Run virt-viewer / remote-viewer only if found; else just show the URI."""
    name = validate.vm_name(name)
    viewer = which("virt-viewer")
    if viewer:
        return ConsolePlan((viewer, "-c", conn_uri, name), display_uri)
    viewer = which("remote-viewer")
    if viewer and display_uri:
        return ConsolePlan((viewer, display_uri), display_uri)
    return ConsolePlan(None, display_uri)


# ------------------------------------------------------------- doctor

LEVEL_GREEN, LEVEL_AMBER, LEVEL_RED = "green", "amber", "red"
_STATUS_LEVEL = {"ok": LEVEL_GREEN, "warn": LEVEL_AMBER, "fail": LEVEL_RED}


@dataclass(frozen=True)
class DoctorItem:
    id: str
    level: str
    message: str
    fix: Optional[str]
    needs: Tuple[str, ...]


def doctor_level(status: str) -> str:
    return _STATUS_LEVEL.get(status, LEVEL_RED)  # unknown status: be cautious


def doctor_items(report) -> List[DoctorItem]:
    return [DoctorItem(c.id, doctor_level(c.status), c.message, c.fix,
                       tuple(c.needs)) for c in report.checks]


def doctor_summary_level(report) -> str:
    levels = {doctor_level(c.status) for c in report.checks}
    if LEVEL_RED in levels:
        return LEVEL_RED
    return LEVEL_AMBER if LEVEL_AMBER in levels else LEVEL_GREEN


# ---------------------------------------------------- install consent

ACTION_CANCEL, ACTION_INSTALL = "cancel", "install"


class ConsentDialog:
    """Model of the install-consent dialog.

    It shows the exact command. The default action is Cancel (also what
    closing the window or pressing Enter means). Install only becomes enabled
    after the user types the confirmation word; changing the command (the
    privilege helper) clears that choice again.
    """

    default_action = ACTION_CANCEL

    def __init__(self, family: str, missing, elevator: Optional[str] = None,
                 which: Callable[[str], Optional[str]] = lambda _n: None):
        if family not in deps.PACKAGES:
            raise ValueError("unknown distro family: %r" % (family,))
        self.family = family
        self.missing = tuple(missing)
        if elevator is None:
            elevator = "pkexec" if which("pkexec") else "sudo"
        self._elevator = elevator
        self._typed = ""
        self.argv = tuple(deps.build_install_command(family, self.missing, elevator))

    @classmethod
    def from_report(cls, report, which=lambda _n: None) -> Optional["ConsentDialog"]:
        if report.family is None or not report.missing:
            return None
        return cls(report.family, report.missing, which=which)

    @property
    def command(self) -> str:
        return shlex.join(self.argv)

    @property
    def elevator(self) -> str:
        return self._elevator

    def set_elevator(self, elevator: str) -> None:
        self.argv = tuple(deps.build_install_command(self.family, self.missing, elevator))
        self._elevator = elevator
        self._typed = ""

    @property
    def confirm_word(self) -> str:
        return deps.CONFIRM_WORD

    def set_typed(self, text: str) -> None:
        self._typed = text

    @property
    def install_enabled(self) -> bool:
        return self._typed.strip() == deps.CONFIRM_WORD

    def resolve(self, action: Optional[str] = None) -> str:
        """The final decision. Anything but an enabled Install is Cancel."""
        if action == ACTION_INSTALL and self.install_enabled:
            return ACTION_INSTALL
        return ACTION_CANCEL

    def run(self, runner):
        """Run the install through deps.install_deps (still double-gated)."""
        return deps.install_deps(self.family, self.missing, runner,
                                 yes=self.install_enabled,
                                 confirm_word=self._typed.strip() or None,
                                 elevator=self._elevator)
