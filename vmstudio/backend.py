"""VM backends: an in-memory FakeBackend and a LibvirtBackend (virsh + qemu-img).

All external commands go through an injected runner as argv lists (never a
shell). Nothing here touches the network: ISOs and images must be local files
and a checksum is only ever compared, never downloaded.
"""

import hashlib
import json
import math
import os
import re
import tempfile
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional

from . import i18n, limits, validate, xmlgen
from .runner import Runner

DEFAULT_URI = "qemu:///session"
DEFAULT_STORAGE_DIR = os.path.join("~", ".local", "share", "vm-studio", "disks")
IMPORT_FORMATS = ("qcow2", "raw", "vmdk", "vdi")
GIB = 1024 ** 3
STATE_RUNNING = "running"
STATE_OFF = "shut_off"
LONG_TIMEOUT = 3600

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_DISPLAY_RE = re.compile(r"(spice|vnc)://[A-Za-z0-9_.:\[\]/-]+")
_URI_RE = re.compile(r"qemu(\+unix)?:///[A-Za-z0-9_/-]+(\?[A-Za-z0-9_=&./-]*)?")


class BackendError(Exception):
    """A refusal or failure. Carries an i18n key so the CLI can translate it."""

    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key = key
        self.params = params

    def message(self, lang: str = "en") -> str:
        return i18n.t(self.key, lang, **self.params)


class LimitsRefused(BackendError):
    def __init__(self, result: limits.LimitsResult):
        super().__init__("be.limits_refused")
        self.result = result

    def message(self, lang: str = "en") -> str:
        return i18n.t(self.key, lang, details=" ".join(self.result.messages(lang)))


@dataclass(frozen=True)
class VMInfo:
    name: str
    state: str
    vcpus: int
    ram_mib: int

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class DiskInfo:
    path: str
    format: str
    virtual_size: int  # bytes
    actual_size: int   # bytes

    @property
    def virtual_gib(self) -> float:
        return round(self.virtual_size / GIB, 2)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["virtual_gib"] = self.virtual_gib
        return d


# ---------------------------------------------------------------- helpers

def _clean(text: str, limit: int = 200) -> str:
    text = "".join(c if c.isprintable() else " " for c in (text or "")).strip()
    return text[:limit]


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_checksum(value: str) -> str:
    v = value.strip().lower() if isinstance(value, str) else ""
    if v.startswith("sha256:"):
        v = v[len("sha256:"):]
    if not _SHA256_RE.fullmatch(v):
        raise BackendError("be.checksum_format")
    return v


@dataclass(frozen=True)
class EditPlan:
    vcpus: Optional[int]
    ram_mib: Optional[int]
    disk_gib: Optional[int]


class Backend(ABC):
    """Operations every backend offers. Shared policy lives in the helpers."""

    def __init__(self, host: Optional[limits.HostInfo] = None):
        self._host = host

    # -- shared policy -------------------------------------------------
    def _host_info(self) -> limits.HostInfo:
        if self._host is not None:
            return self._host
        try:
            return limits.read_host_info()
        except (OSError, ValueError) as e:
            raise BackendError("be.host_info", error=_clean(str(e))) from None

    def host_info(self) -> limits.HostInfo:
        """Host numbers the limits guard uses (public for the GUI)."""
        return self._host_info()

    def display_uri(self, name: str) -> Optional[str]:
        """spice:// or vnc:// URI of a running VM's display, if known."""
        return None

    def _guard(self, vcpus: int, ram_mib: int, disk_gib: int,
               only=("vcpus", "ram", "disk")) -> None:
        res = limits.check_request(vcpus, ram_mib, disk_gib, self._host_info())
        kept = tuple(r for r in res.refusals
                     if r.key.split(".", 1)[1].split("_", 1)[0] in only)
        if kept:
            raise LimitsRefused(limits.LimitsResult(kept))

    @staticmethod
    def _snap_name(value: str) -> str:
        try:
            return validate.vm_name(value)
        except ValueError:
            raise ValueError("invalid snapshot name: %r" % (value,)) from None

    @staticmethod
    def _need_confirm(confirm) -> None:
        if confirm is not True:
            raise BackendError("be.confirm_required")

    @staticmethod
    def _iso_path(path: str) -> str:
        """Syntax checks for an ISO path: local, absolute, '.iso'."""
        path = validate.local_path(path)
        if "://" in path or path.startswith("\\\\"):
            raise BackendError("be.iso_not_local")
        if not path.lower().endswith(".iso"):
            raise BackendError("be.iso_ext")
        return os.path.abspath(path)

    @staticmethod
    def _verify_checksum(path: str, checksum: Optional[str]) -> None:
        if checksum is None:
            return
        want = parse_checksum(checksum)
        try:
            got = sha256_file(path)
        except OSError:
            raise BackendError("be.iso_missing") from None
        if got != want:
            raise BackendError("be.checksum_mismatch", want=want, got=got)

    @staticmethod
    def _check_grow(current_bytes: int, new_gib: int) -> None:
        new_bytes = new_gib * GIB
        if new_bytes < current_bytes:
            raise BackendError("be.shrink", new=new_gib,
                               current=math.ceil(current_bytes / GIB))
        if new_bytes == current_bytes:
            raise BackendError("be.not_larger", new=new_gib)

    @staticmethod
    def _need_off(name: str, state: str) -> None:
        if state != STATE_OFF:
            raise BackendError("be.not_shut_off", name=name, state=state)


    def _plan_edit(self, name, state, cur_vcpus, cur_ram, cur_disk_bytes_fn,
                   vcpus, ram_mib, disk_gib) -> "EditPlan":
        """Validate an edit and return only the values that really change.
        Checks everything before any change is made."""
        if vcpus is not None:
            vcpus = validate.positive_int(vcpus, "vcpus")
        if ram_mib is not None:
            ram_mib = validate.positive_int(ram_mib, "ram_mib")
        if disk_gib is not None:
            disk_gib = validate.positive_int(disk_gib, "disk_gib")
        if vcpus is None and ram_mib is None and disk_gib is None:
            raise BackendError("be.nothing_to_edit")
        self._need_off(name, state)
        cur_disk = None
        if disk_gib is not None:
            cur_disk = cur_disk_bytes_fn()
            self._check_grow(cur_disk, disk_gib)
        changed = tuple(k for k, v in (("vcpus", vcpus), ("ram", ram_mib),
                                       ("disk", disk_gib)) if v is not None)
        self._guard(vcpus if vcpus is not None else cur_vcpus,
                    ram_mib if ram_mib is not None else cur_ram,
                    disk_gib if disk_gib is not None else limits.MIN_DISK_GIB,
                    only=changed)
        return EditPlan(None if vcpus in (None, cur_vcpus) else vcpus,
                        None if ram_mib in (None, cur_ram) else ram_mib,
                        disk_gib)

    # -- operations ----------------------------------------------------
    @abstractmethod
    def list_vms(self) -> List[VMInfo]: ...

    @abstractmethod
    def create_vm(self, name: str, iso_path: str, vcpus: int, ram_mib: int,
                  disk_gib: int, uefi: bool = False,
                  checksum: Optional[str] = None) -> None: ...

    @abstractmethod
    def import_image(self, name: str, image_path: str, vcpus: int, ram_mib: int,
                     uefi: bool = False) -> None: ...

    @abstractmethod
    def start(self, name: str) -> None: ...

    @abstractmethod
    def stop(self, name: str) -> None: ...

    @abstractmethod
    def force_stop(self, name: str, confirm: bool = False) -> None: ...

    @abstractmethod
    def delete_vm(self, name: str, remove_disk: bool = False,
                  confirm: bool = False) -> None: ...

    @abstractmethod
    def snapshot_create(self, name: str, snapshot: str) -> None: ...

    @abstractmethod
    def snapshot_list(self, name: str) -> List[str]: ...

    @abstractmethod
    def snapshot_restore(self, name: str, snapshot: str,
                         confirm: bool = False) -> None: ...

    @abstractmethod
    def snapshot_delete(self, name: str, snapshot: str) -> None: ...

    @abstractmethod
    def disk_info(self, name: str) -> DiskInfo: ...

    @abstractmethod
    def disk_grow(self, name: str, new_gib: int) -> None: ...

    @abstractmethod
    def edit_resources(self, name: str, vcpus: Optional[int] = None,
                       ram_mib: Optional[int] = None,
                       disk_gib: Optional[int] = None) -> None: ...


# ------------------------------------------------------------------ fake

@dataclass
class _FakeVM:
    name: str
    state: str
    vcpus: int
    ram_mib: int
    disk_bytes: int
    snapshots: List[str] = field(default_factory=list)


class FakeBackend(Backend):
    """In-memory backend for tests and --demo. Touches no files and runs nothing
    (except reading an ISO to compare a checksum, when one is given)."""

    def __init__(self, host: Optional[limits.HostInfo] = None,
                 storage_dir: str = "/demo/vm-studio/disks"):
        super().__init__(host)
        self.storage_dir = storage_dir
        self.vms: Dict[str, _FakeVM] = {}

    @classmethod
    def demo(cls, host: Optional[limits.HostInfo] = None) -> "FakeBackend":
        b = cls(host)
        b.vms["demo-ubuntu"] = _FakeVM("demo-ubuntu", STATE_RUNNING, 2, 4096,
                                       32 * GIB, ["clean-install"])
        b.vms["demo-debian"] = _FakeVM("demo-debian", STATE_OFF, 1, 2048, 16 * GIB)
        return b

    def _get(self, name: str) -> _FakeVM:
        name = validate.vm_name(name)
        if name not in self.vms:
            raise BackendError("be.not_found", name=name)
        return self.vms[name]

    def list_vms(self):
        return [VMInfo(v.name, v.state, v.vcpus, v.ram_mib)
                for v in sorted(self.vms.values(), key=lambda v: v.name)]

    def create_vm(self, name, iso_path, vcpus, ram_mib, disk_gib, uefi=False,
                  checksum=None):
        name = validate.vm_name(name)
        vcpus = validate.positive_int(vcpus, "vcpus")
        ram_mib = validate.positive_int(ram_mib, "ram_mib")
        disk_gib = validate.positive_int(disk_gib, "disk_gib")
        self._guard(vcpus, ram_mib, disk_gib)
        iso = self._iso_path(iso_path)
        self._verify_checksum(iso, checksum)
        if name in self.vms:
            raise BackendError("be.exists", name=name)
        self.vms[name] = _FakeVM(name, STATE_OFF, vcpus, ram_mib, disk_gib * GIB)

    def import_image(self, name, image_path, vcpus, ram_mib, uefi=False):
        name = validate.vm_name(name)
        vcpus = validate.positive_int(vcpus, "vcpus")
        ram_mib = validate.positive_int(ram_mib, "ram_mib")
        path = validate.local_path(image_path)
        ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""
        if "://" in path or ext not in IMPORT_FORMATS + ("img",):
            raise BackendError("be.image_format", fmt=ext or "?",
                               allowed=", ".join(IMPORT_FORMATS))
        disk_gib = limits.MIN_DISK_GIB
        self._guard(vcpus, ram_mib, disk_gib)
        if name in self.vms:
            raise BackendError("be.exists", name=name)
        self.vms[name] = _FakeVM(name, STATE_OFF, vcpus, ram_mib, disk_gib * GIB)

    def start(self, name):
        vm = self._get(name)
        if vm.state == STATE_RUNNING:
            raise BackendError("be.already_running", name=vm.name)
        vm.state = STATE_RUNNING

    def stop(self, name):
        vm = self._get(name)
        if vm.state != STATE_RUNNING:
            raise BackendError("be.not_running", name=vm.name)
        vm.state = STATE_OFF

    def force_stop(self, name, confirm=False):
        self._need_confirm(confirm)
        vm = self._get(name)
        if vm.state != STATE_RUNNING:
            raise BackendError("be.not_running", name=vm.name)
        vm.state = STATE_OFF

    def delete_vm(self, name, remove_disk=False, confirm=False):
        self._need_confirm(confirm)
        vm = self._get(name)
        self._need_off(vm.name, vm.state)
        del self.vms[vm.name]

    def display_uri(self, name):
        vm = self._get(name)
        # Demo value: there is no real display behind a fake VM.
        return "spice://127.0.0.1:5900" if vm.state == STATE_RUNNING else None

    def snapshot_create(self, name, snapshot):
        snapshot = self._snap_name(snapshot)
        vm = self._get(name)
        if snapshot in vm.snapshots:
            raise BackendError("be.snap_exists", snapshot=snapshot)
        vm.snapshots.append(snapshot)

    def snapshot_list(self, name):
        return list(self._get(name).snapshots)

    def _need_snap(self, vm: _FakeVM, snapshot: str) -> None:
        if snapshot not in vm.snapshots:
            raise BackendError("be.snap_missing", snapshot=snapshot)

    def snapshot_restore(self, name, snapshot, confirm=False):
        self._need_confirm(confirm)
        snapshot = self._snap_name(snapshot)
        vm = self._get(name)
        self._need_snap(vm, snapshot)

    def snapshot_delete(self, name, snapshot):
        snapshot = self._snap_name(snapshot)
        vm = self._get(name)
        self._need_snap(vm, snapshot)
        vm.snapshots.remove(snapshot)

    def disk_info(self, name):
        vm = self._get(name)
        return DiskInfo(os.path.join(self.storage_dir, vm.name + ".qcow2"),
                        "qcow2", vm.disk_bytes, 0)

    def disk_grow(self, name, new_gib):
        vm = self._get(name)
        new_gib = validate.positive_int(new_gib, "disk_gib")
        self._need_off(vm.name, vm.state)
        self._check_grow(vm.disk_bytes, new_gib)
        self._guard(vm.vcpus, vm.ram_mib, new_gib, only=("disk",))
        vm.disk_bytes = new_gib * GIB

    def edit_resources(self, name, vcpus=None, ram_mib=None, disk_gib=None):
        vm = self._get(name)
        plan = self._plan_edit(vm.name, vm.state, vm.vcpus, vm.ram_mib,
                               lambda: vm.disk_bytes, vcpus, ram_mib, disk_gib)
        if plan.vcpus is not None:
            vm.vcpus = plan.vcpus
        if plan.ram_mib is not None:
            vm.ram_mib = plan.ram_mib
        if plan.disk_gib is not None:
            vm.disk_bytes = plan.disk_gib * GIB


# --------------------------------------------------------------- libvirt

class LibvirtBackend(Backend):
    """Drives `virsh` and `qemu-img` through an injected runner (argv lists)."""

    def __init__(self, runner=None, uri: str = DEFAULT_URI,
                 storage_dir: Optional[str] = None,
                 host: Optional[limits.HostInfo] = None):
        super().__init__(host)
        if (not isinstance(uri, str) or not _URI_RE.fullmatch(uri)):
            raise BackendError("be.uri_bad", uri=_clean(str(uri), 80))
        self.runner = runner or Runner()
        self.uri = uri
        self.uri_kind = "session" if uri.split("?")[0].endswith("/session") else "system"
        self.storage_dir = os.path.abspath(os.path.expanduser(
            storage_dir if storage_dir is not None else DEFAULT_STORAGE_DIR))

    # -- plumbing ------------------------------------------------------
    def _run(self, argv, timeout=30):
        res = self.runner.run(list(argv), timeout=timeout)
        if not res.ok:
            sub = argv[3] if argv[0] == "virsh" and len(argv) > 3 else argv[1]
            raise BackendError("be.cmd_failed", cmd="%s %s" % (argv[0], sub),
                               code=res.returncode, detail=_clean(res.stderr))
        return res

    def _virsh(self, *args, timeout=30):
        return self._run(["virsh", "-c", self.uri] + list(args), timeout)

    def _inside_storage(self, path: str) -> bool:
        root = os.path.realpath(self.storage_dir)
        real = os.path.realpath(path)
        try:
            return os.path.commonpath([root, real]) == root and real != root
        except ValueError:
            return False

    def _names(self) -> List[str]:
        out = self._virsh("list", "--all", "--name").stdout
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def _dominfo(self, name: str) -> VMInfo:
        out = self._virsh("dominfo", name).stdout
        kv = {}
        for ln in out.splitlines():
            k, sep, v = ln.partition(":")
            if sep:
                kv[k.strip()] = v.strip()
        try:
            state = kv["State"].lower().replace(" ", "_")
            vcpus = int(kv["CPU(s)"])
            ram_mib = int(kv["Max memory"].split()[0]) // 1024
        except (KeyError, ValueError, IndexError):
            raise BackendError("be.cmd_failed", cmd="virsh dominfo", code=0,
                               detail="unparseable output") from None
        return VMInfo(name, state, vcpus, ram_mib)

    def _block_devices(self, name: str) -> List[tuple]:
        """(device, source) for file-backed block devices from domblklist."""
        out = self._virsh("domblklist", "--details", name).stdout
        rows, seen_rule = [], False
        for ln in out.splitlines():
            if ln.strip().startswith("---"):
                seen_rule = True
                continue
            if not seen_rule or not ln.strip():
                continue
            parts = ln.split(None, 3)
            if len(parts) == 4 and parts[0] == "file" and parts[3].strip() != "-":
                rows.append((parts[1], parts[3].strip()))
        return rows

    def _managed_disks(self, name: str) -> List[str]:
        return [src for dev, src in self._block_devices(name) if dev == "disk"]

    def _disk_path(self, name: str) -> str:
        disks = self._managed_disks(name)
        if not disks:
            raise BackendError("be.no_disk", name=name)
        path = disks[0]
        if not os.path.isabs(path) or not self._inside_storage(path):
            raise BackendError("be.disk_outside", path=_clean(path, 120))
        return path

    def _qemu_info(self, path: str, force_share: bool = False) -> dict:
        argv = ["qemu-img", "info", "--output=json"]
        if force_share:
            argv.append("--force-share")
        res = self._run(argv + [path])
        try:
            info = json.loads(res.stdout)
            if not isinstance(info, dict) or not isinstance(info.get("format"), str):
                raise ValueError("no format")
            int(info["virtual-size"])
        except (ValueError, KeyError, TypeError):
            raise BackendError("be.image_info_bad") from None
        return info

    def _prepare_disk_target(self, name: str) -> str:
        if name in self._names():
            raise BackendError("be.exists", name=name)
        disk = os.path.join(self.storage_dir, name + ".qcow2")
        if os.path.lexists(disk):
            raise BackendError("be.disk_exists", path=disk)
        os.makedirs(self.storage_dir, mode=0o700, exist_ok=True)
        return disk

    def _define(self, name, vcpus, ram_mib, disk, iso, uefi) -> None:
        xml = xmlgen.build_domain_xml(name, vcpus, ram_mib, disk, iso, uefi,
                                      self.uri_kind)
        fd, tmp = tempfile.mkstemp(prefix="vmstudio-", suffix=".xml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(xml)
            self._virsh("define", tmp)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _remove_quietly(self, path: str) -> None:
        try:
            os.unlink(path)
        except OSError:
            pass

    # -- operations ----------------------------------------------------
    def list_vms(self):
        return [self._dominfo(n) for n in self._names()]

    def create_vm(self, name, iso_path, vcpus, ram_mib, disk_gib, uefi=False,
                  checksum=None):
        name = validate.vm_name(name)
        vcpus = validate.positive_int(vcpus, "vcpus")
        ram_mib = validate.positive_int(ram_mib, "ram_mib")
        disk_gib = validate.positive_int(disk_gib, "disk_gib")
        self._guard(vcpus, ram_mib, disk_gib)
        iso = self._iso_path(iso_path)
        if not os.path.isfile(iso):
            raise BackendError("be.iso_missing")
        iso = os.path.realpath(iso)
        self._verify_checksum(iso, checksum)
        disk = self._prepare_disk_target(name)
        self._run(["qemu-img", "create", "-f", "qcow2", disk, "%dG" % disk_gib])
        try:
            self._define(name, vcpus, ram_mib, disk, iso, bool(uefi))
        except BaseException:
            self._remove_quietly(disk)
            raise

    def import_image(self, name, image_path, vcpus, ram_mib, uefi=False):
        name = validate.vm_name(name)
        vcpus = validate.positive_int(vcpus, "vcpus")
        ram_mib = validate.positive_int(ram_mib, "ram_mib")
        src = validate.local_path(image_path)
        if "://" in src or not os.path.isfile(src):
            raise BackendError("be.image_missing")
        # Absolute real path: qemu-img can never read it as "json:" or a URL.
        src = os.path.realpath(src)
        info = self._qemu_info(src)
        fmt = info["format"]
        if fmt not in IMPORT_FORMATS:
            raise BackendError("be.image_format", fmt=_clean(fmt, 40),
                               allowed=", ".join(IMPORT_FORMATS))
        if info.get("backing-filename") or info.get("full-backing-filename"):
            raise BackendError("be.image_backing")
        data = (info.get("format-specific") or {}).get("data") or {}
        extents = data.get("extents") or []
        if data.get("data-file") or any(
                os.path.realpath(str(e.get("filename", ""))) != src
                for e in extents if isinstance(e, dict)):
            raise BackendError("be.image_external")
        disk_gib = max(limits.MIN_DISK_GIB,
                       math.ceil(int(info["virtual-size"]) / GIB))
        self._guard(vcpus, ram_mib, disk_gib)
        disk = self._prepare_disk_target(name)
        self._run(["qemu-img", "convert", "-f", fmt, "-O", "qcow2", src, disk],
                  LONG_TIMEOUT)
        try:
            self._define(name, vcpus, ram_mib, disk, None, bool(uefi))
        except BaseException:
            self._remove_quietly(disk)
            raise

    def start(self, name):
        self._virsh("start", validate.vm_name(name))

    def stop(self, name):
        self._virsh("shutdown", validate.vm_name(name))

    def force_stop(self, name, confirm=False):
        self._need_confirm(confirm)
        self._virsh("destroy", validate.vm_name(name))

    def delete_vm(self, name, remove_disk=False, confirm=False):
        self._need_confirm(confirm)
        name = validate.vm_name(name)
        info = self._dominfo(name)
        self._need_off(name, info.state)
        doomed: List[str] = []
        if remove_disk:
            # Only disks (never cdrom/ISO) inside the app storage dir.
            for path in self._managed_disks(name):
                if (not os.path.isabs(path) or path.lower().endswith(".iso")
                        or not self._inside_storage(path)):
                    raise BackendError("be.disk_outside", path=_clean(path, 120))
                doomed.append(path)
        self._virsh("undefine", name, "--nvram", "--snapshots-metadata")
        for path in doomed:
            self._remove_quietly(path)

    def snapshot_create(self, name, snapshot):
        name = validate.vm_name(name)
        self._virsh("snapshot-create-as", name, self._snap_name(snapshot))

    def snapshot_list(self, name):
        out = self._virsh("snapshot-list", validate.vm_name(name), "--name").stdout
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def snapshot_restore(self, name, snapshot, confirm=False):
        self._need_confirm(confirm)
        name = validate.vm_name(name)
        self._virsh("snapshot-revert", name, self._snap_name(snapshot))

    def snapshot_delete(self, name, snapshot):
        name = validate.vm_name(name)
        self._virsh("snapshot-delete", name, self._snap_name(snapshot))

    def display_uri(self, name):
        name = validate.vm_name(name)
        res = self.runner.run(["virsh", "-c", self.uri, "domdisplay", name], timeout=30)
        text = res.stdout.strip() if res.ok else ""
        return text if _DISPLAY_RE.fullmatch(text) else None

    def disk_info(self, name):
        path = self._disk_path(validate.vm_name(name))
        info = self._qemu_info(path, force_share=True)
        return DiskInfo(path, info["format"], int(info["virtual-size"]),
                        int(info.get("actual-size") or 0))

    def disk_grow(self, name, new_gib):
        name = validate.vm_name(name)
        new_gib = validate.positive_int(new_gib, "disk_gib")
        vm = self._dominfo(name)
        self._need_off(name, vm.state)
        path = self._disk_path(name)
        self._check_grow(int(self._qemu_info(path)["virtual-size"]), new_gib)
        self._guard(vm.vcpus, vm.ram_mib, new_gib, only=("disk",))
        self._run(["qemu-img", "resize", path, "%dG" % new_gib])

    def edit_resources(self, name, vcpus=None, ram_mib=None, disk_gib=None):
        name = validate.vm_name(name)
        vm = self._dominfo(name)
        disk_path = []

        def disk_bytes():
            disk_path.append(self._disk_path(name))
            return int(self._qemu_info(disk_path[0])["virtual-size"])

        plan = self._plan_edit(name, vm.state, vm.vcpus, vm.ram_mib, disk_bytes,
                               vcpus, ram_mib, disk_gib)
        if plan.disk_gib is not None:
            self._run(["qemu-img", "resize", disk_path[0], "%dG" % plan.disk_gib])
        if plan.vcpus is not None:
            n = str(plan.vcpus)
            steps = [("--maximum",), ()] if plan.vcpus > vm.vcpus else [(), ("--maximum",)]
            for extra in steps:
                self._virsh("setvcpus", name, n, *extra, "--config")
        if plan.ram_mib is not None:
            kib = str(plan.ram_mib * 1024)
            steps = ["setmaxmem", "setmem"] if plan.ram_mib > vm.ram_mib \
                else ["setmem", "setmaxmem"]
            for cmd in steps:
                self._virsh(cmd, name, kib, "--config")
