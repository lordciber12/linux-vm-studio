"""libvirt domain XML generation (ElementTree, so every value is escaped)."""

import xml.etree.ElementTree as ET
from typing import Optional

from . import validate

URI_KINDS = ("system", "session")
GRAPHICS = ("spice", "vnc")
LOCALHOST = "127.0.0.1"


def _sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if text is not None:
        el.text = text
    return el


def build_domain_xml(name: str, vcpus: int, ram_mib: int, disk_path: str,
                     iso_path: Optional[str] = None, uefi: bool = False,
                     uri_kind: str = "system", graphics: str = "spice") -> str:
    """Return domain XML. Does not validate name/paths: callers should use
    vmstudio.validate; values are still escaped here."""
    if uri_kind not in URI_KINDS:
        raise ValueError("uri_kind must be one of %s" % ", ".join(URI_KINDS))
    if graphics not in GRAPHICS:
        raise ValueError("graphics must be one of %s" % ", ".join(GRAPHICS))
    vcpus = validate.positive_int(vcpus, "vcpus")
    ram_mib = validate.positive_int(ram_mib, "ram_mib")

    dom = ET.Element("domain", {"type": "kvm"})
    _sub(dom, "name", name)
    _sub(dom, "memory", str(ram_mib), unit="MiB")
    _sub(dom, "vcpu", str(vcpus), placement="static")
    os_el = _sub(dom, "os", firmware="efi") if uefi else _sub(dom, "os")
    _sub(os_el, "type", "hvm", arch="x86_64", machine="q35")
    if iso_path:
        _sub(os_el, "boot", dev="cdrom")
    _sub(os_el, "boot", dev="hd")
    feats = _sub(dom, "features")
    _sub(feats, "acpi")
    _sub(feats, "apic")
    _sub(dom, "cpu", mode="host-passthrough")

    dev = _sub(dom, "devices")
    disk = _sub(dev, "disk", type="file", device="disk")
    _sub(disk, "driver", name="qemu", type="qcow2")
    _sub(disk, "source", file=disk_path)
    _sub(disk, "target", dev="vda", bus="virtio")
    if iso_path:
        cd = _sub(dev, "disk", type="file", device="cdrom")
        _sub(cd, "driver", name="qemu", type="raw")
        _sub(cd, "source", file=iso_path)
        _sub(cd, "target", dev="sda", bus="sata")
        _sub(cd, "readonly")
    if uri_kind == "system":
        nic = _sub(dev, "interface", type="network")
        _sub(nic, "source", network="default")
    else:  # qemu:///session has no libvirt networks; use user-mode NAT
        nic = _sub(dev, "interface", type="user")
    _sub(nic, "model", type="virtio")
    gfx = _sub(dev, "graphics", type=graphics, autoport="yes", listen=LOCALHOST)
    _sub(gfx, "listen", type="address", address=LOCALHOST)
    _sub(dev, "video").append(ET.Element("model", {"type": "virtio"}))

    ET.indent(dom)
    return ET.tostring(dom, encoding="unicode")
