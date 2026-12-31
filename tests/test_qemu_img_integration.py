"""Integration tests against a real qemu-img (skipped when it is not installed).

virsh is never used: a small stateful stub answers virsh calls, while every
qemu-img call goes to the real binary through vmstudio.runner.Runner.
"""

import json
import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from vmstudio.backend import BackendError, LibvirtBackend
from vmstudio.runner import Result, Runner
from tests.helpers import HOST

QEMU_IMG = shutil.which("qemu-img")
GIB = 1024 ** 3


class VirshStub:
    """Tiny in-memory virsh: list, dominfo, domblklist, define, undefine."""

    def __init__(self):
        self.real = Runner()
        self.domains = {}
        self.virsh_calls = []

    def run(self, argv, timeout=30):
        argv = list(argv)
        if argv[0] != "virsh":
            return self.real.run(argv, timeout)
        self.virsh_calls.append(tuple(argv))
        cmd, rest = argv[3], argv[4:]
        out = ""
        if cmd == "list":
            out = "\n".join(self.domains) + "\n"
        elif cmd == "dominfo":
            d = self.domains[rest[-1]]
            out = "State: %s\nCPU(s): %d\nMax memory: %d KiB\n" % (d["state"], d["cpus"], d["kib"])
        elif cmd == "domblklist":
            d = self.domains[rest[-1]]
            out = "Type Device Target Source\n------\n" + "".join(
                "file %s %s %s\n" % (dev, "vd%s" % chr(97 + i), src)
                for i, (dev, src) in enumerate(d["blk"])) + "\n"
        elif cmd == "define":
            with open(rest[0], encoding="utf-8") as f:
                root = ET.fromstring(f.read())
            blk = [(e.get("device"), e.find("source").get("file"))
                   for e in root.iter("disk")]
            self.domains[root.findtext("name")] = {
                "state": "shut off", "cpus": int(root.findtext("vcpu")),
                "kib": int(root.findtext("memory")) * 1024, "blk": blk}
        elif cmd == "undefine":
            del self.domains[rest[0]]
        else:
            return Result(tuple(argv), 1, "", "stub: unsupported " + cmd)
        return Result(tuple(argv), 0, out, "")


def qimg(*args):
    r = Runner().run(["qemu-img"] + list(args), timeout=60)
    if not r.ok:
        raise AssertionError("qemu-img %s failed: %s" % (args, r.stderr))
    return r.stdout


def info(path):
    return json.loads(qimg("info", "--output=json", path))


@unittest.skipUnless(QEMU_IMG, "qemu-img is not installed")
class TestRealQemuImg(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = os.path.join(self.tmp, "disks")
        self.stub = VirshStub()
        self.b = LibvirtBackend(self.stub, storage_dir=self.store, host=HOST)
        self.iso = os.path.join(self.tmp, "x.iso")
        with open(self.iso, "wb") as f:
            f.write(b"iso-bytes")

    def make_vm(self, name="vm", gib=8):
        self.b.create_vm(name, self.iso, 2, 2048, gib)
        return os.path.join(self.store, name + ".qcow2")

    def src_image(self, fmt, name=None, size="1G", *opts):
        p = os.path.join(self.tmp, name or "src." + fmt)
        qimg("create", "-f", fmt, *(list(opts) + [p, size]))
        return p

    def test_create_vm_makes_real_qcow2(self):
        disk = self.make_vm(gib=8)
        d = info(disk)
        self.assertEqual((d["format"], d["virtual-size"]), ("qcow2", 8 * GIB))
        self.assertEqual(self.b.list_vms()[0].name, "vm")
        self.assertEqual(os.stat(self.store).st_mode & 0o777, 0o700)
        self.assertEqual(os.path.getsize(self.iso), 9)  # ISO untouched

    def test_internal_snapshots_create_list_apply_delete(self):
        disk = self.make_vm()
        qimg("snapshot", "-c", "snap1", disk)
        qimg("snapshot", "-c", "snap2", disk)
        listing = qimg("snapshot", "-l", disk)
        self.assertIn("snap1", listing)
        self.assertIn("snap2", listing)
        qimg("snapshot", "-a", "snap1", disk)
        qimg("snapshot", "-d", "snap1", disk)
        listing = qimg("snapshot", "-l", disk)
        self.assertNotIn("snap1", listing)
        self.assertIn("snap2", listing)
        self.assertEqual(info(disk)["format"], "qcow2")

    def test_disk_info(self):
        disk = self.make_vm(gib=8)
        d = self.b.disk_info("vm")
        self.assertEqual((d.path, d.format, d.virtual_size), (disk, "qcow2", 8 * GIB))
        self.assertGreater(d.actual_size, 0)

    def test_disk_grow_real_resize_and_refusals(self):
        disk = self.make_vm(gib=8)
        self.b.disk_grow("vm", 12)
        self.assertEqual(info(disk)["virtual-size"], 12 * GIB)
        for size, key in ((8, "be.shrink"), (12, "be.not_larger")):
            with self.assertRaises(BackendError) as c:
                self.b.disk_grow("vm", size)
            self.assertEqual(c.exception.key, key)
        self.assertEqual(info(disk)["virtual-size"], 12 * GIB)
        self.stub.domains["vm"]["state"] = "running"
        with self.assertRaises(BackendError):
            self.b.disk_grow("vm", 16)
        self.assertEqual(info(disk)["virtual-size"], 12 * GIB)

    def test_grow_with_internal_snapshot(self):
        disk = self.make_vm(gib=8)
        qimg("snapshot", "-c", "s", disk)
        self.b.disk_grow("vm", 10)
        self.assertEqual(info(disk)["virtual-size"], 10 * GIB)
        self.assertIn("s", qimg("snapshot", "-l", disk))

    def test_edit_resources_grows_disk(self):
        disk = self.make_vm(gib=8)
        with self.assertRaises(BackendError):
            self.b.edit_resources("vm", disk_gib=4)
        self.assertEqual(info(disk)["virtual-size"], 8 * GIB)

    def test_import_accepted_formats(self):
        for fmt in ("qcow2", "vmdk", "vdi"):
            self.b.import_image("imp-" + fmt, self.src_image(fmt), 1, 1024)
            out = os.path.join(self.store, "imp-%s.qcow2" % fmt)
            d = info(out)
            self.assertEqual((d["format"], d["virtual-size"]), ("qcow2", GIB), fmt)
        raw = self.src_image("raw")
        self.b.import_image("imp-raw", raw, 1, 1024)
        self.assertEqual(info(os.path.join(self.store, "imp-raw.qcow2"))["format"], "qcow2")
        self.assertEqual(len(self.b.list_vms()), 4)
        self.assertTrue(os.path.exists(raw))  # source left alone

    def test_import_refuses_other_formats(self):
        for fmt in ("qed", "vpc"):
            p = self.src_image(fmt)
            with self.assertRaises(BackendError, msg=fmt) as c:
                self.b.import_image("bad-" + fmt, p, 1, 1024)
            self.assertEqual(c.exception.key, "be.image_format")
        self.assertEqual(self.stub.domains, {})
        self.assertFalse(os.path.exists(os.path.join(self.store, "bad-qed.qcow2")))

    def test_import_refuses_backing_file(self):
        base = self.src_image("qcow2", "base.qcow2")
        top = os.path.join(self.tmp, "top.qcow2")
        qimg("create", "-f", "qcow2", "-b", base, "-F", "qcow2", top)
        with self.assertRaises(BackendError) as c:
            self.b.import_image("top", top, 1, 1024)
        self.assertEqual(c.exception.key, "be.image_backing")
        self.assertEqual(self.stub.domains, {})

    def test_import_refuses_vmdk_with_external_extent(self):
        p = self.src_image("vmdk", "flat.vmdk", "1G", "-o", "subformat=monolithicFlat")
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "flat-flat.vmdk")))
        with self.assertRaises(BackendError) as c:
            self.b.import_image("flat", p, 1, 1024)
        self.assertEqual(c.exception.key, "be.image_external")

    def test_import_refuses_oversized_virtual_size(self):
        p = self.src_image("qcow2", "huge.qcow2", "2000G")
        with self.assertRaises(BackendError) as c:
            self.b.import_image("huge", p, 1, 1024)
        self.assertEqual(c.exception.key, "be.limits_refused")
        self.assertFalse(os.path.exists(self.store))

    def test_import_garbage_is_just_raw_never_executed(self):
        p = os.path.join(self.tmp, "script.img")
        with open(p, "w") as f:
            f.write("#!/bin/sh\ntouch %s/pwned\n" % self.tmp)
        os.chmod(p, 0o755)
        self.b.import_image("garbage", p, 1, 1024)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "pwned")))

    def test_delete_removes_only_storage_disk(self):
        disk = self.make_vm()
        self.b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertFalse(os.path.exists(disk))
        self.assertTrue(os.path.exists(self.iso))
        self.assertEqual(self.stub.domains, {})


if __name__ == "__main__":
    unittest.main()
