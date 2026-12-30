import hashlib
import os
import unittest
import xml.etree.ElementTree as ET

from vmstudio import backend as be
from vmstudio.backend import BackendError, LibvirtBackend
from tests.base_libvirt import GIB, Base, qinfo
from tests.helpers import HOST, V, ScriptRunner, dominfo, fail, ok


class TestConstruction(Base):
    def test_defaults(self):
        b = LibvirtBackend(ScriptRunner(), host=HOST)
        self.assertEqual(b.uri, "qemu:///session")
        self.assertEqual(b.uri_kind, "session")
        self.assertEqual(b.storage_dir,
                         os.path.expanduser("~/.local/share/vm-studio/disks"))

    def test_uri_configurable(self):
        b = LibvirtBackend(ScriptRunner(), uri="qemu:///system", host=HOST)
        self.assertEqual(b.uri_kind, "system")
        b.start("vm")
        self.assertEqual(b.runner.calls[-1],
                         ("virsh", "-c", "qemu:///system", "start", "vm"))

    def test_bad_uris(self):
        for u in ("qemu+ssh://host/system", "qemu+tcp://h/system", "-c", "", "http://x",
                  "qemu:///session;rm", "test:///default"):
            with self.assertRaises(BackendError, msg=u):
                LibvirtBackend(ScriptRunner(), uri=u)


class TestList(Base):
    def test_list(self):
        b = self.make(ScriptRunner(by_cmd={
            ("virsh", "list"): ok("a\nb\n\n"),
            ("virsh", "dominfo"): ok(dominfo("running", 4, 4194304))}))
        vms = b.list_vms()
        self.assertEqual(self.r.calls, [
            tuple(V + ["list", "--all", "--name"]),
            tuple(V + ["dominfo", "a"]), tuple(V + ["dominfo", "b"])])
        self.assertEqual([v.to_dict() for v in vms], [
            {"name": "a", "state": "running", "vcpus": 4, "ram_mib": 4096},
            {"name": "b", "state": "running", "vcpus": 4, "ram_mib": 4096}])

    def test_state_normalized(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "list"): ok("a\n"),
                                           ("virsh", "dominfo"): ok(dominfo("shut off"))}))
        self.assertEqual(b.list_vms()[0].state, "shut_off")

    def test_failure_and_garbage(self):
        with self.assertRaises(BackendError):
            self.make(ScriptRunner(default=fail())).list_vms()
        b = self.make(ScriptRunner(by_cmd={("virsh", "list"): ok("a\n"),
                                           ("virsh", "dominfo"): ok("garbage")}))
        with self.assertRaises(BackendError):
            b.list_vms()


class TestCreate(Base):
    def create(self, b=None, **kw):
        b = b or self.make(ScriptRunner(by_cmd={("virsh", "list"): ok("other\n")}))
        args = dict(name="vm", iso_path=self.iso, vcpus=2, ram_mib=2048, disk_gib=20)
        args.update(kw)
        return b.create_vm(**args)

    def test_argv_and_xml(self):
        self.create(uefi=True)
        calls = self.r.calls
        self.assertEqual(calls[0], tuple(V + ["list", "--all", "--name"]))
        self.assertEqual(calls[1], ("qemu-img", "create", "-f", "qcow2", self.disk(), "20G"))
        self.assertEqual(calls[2][:4], tuple(V + ["define"]))
        self.assertEqual(len(calls), 3)
        root = ET.fromstring(self.r.defined_xml[0])
        self.assertEqual(root.findtext("name"), "vm")
        self.assertEqual(root.findtext("vcpu"), "2")
        self.assertEqual(root.find("os").get("firmware"), "efi")
        sources = [e.get("file") for e in root.iter("source")]
        self.assertEqual(sources, [self.disk(), self.iso])
        self.assertEqual(root.find(".//interface").get("type"), "user")  # session URI
        self.assertFalse(os.path.exists(self.r.define_path))  # temp XML removed

    def test_system_uri_uses_network(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "list"): ok("")}), uri="qemu:///system")
        self.create(b)
        root = ET.fromstring(self.r.defined_xml[0])
        self.assertEqual(root.find(".//interface").get("type"), "network")

    def test_checksum_ok_forms(self):
        h = hashlib.sha256(b"not really an iso").hexdigest()
        self.create(checksum=h.upper())
        self.create(checksum="sha256:" + h, name="vm2")

    def test_checksum_mismatch(self):
        with self.assertRaises(BackendError) as c:
            self.create(checksum="0" * 64)
        self.assertEqual(c.exception.key, "be.checksum_mismatch")
        self.assertEqual(self.r.calls, [])

    def test_checksum_bad_format(self):
        for bad in ("abc", "g" * 64, "", "0" * 63):
            with self.assertRaises(BackendError, msg=bad) as c:
                self.create(checksum=bad)
            self.assertEqual(c.exception.key, "be.checksum_format")

    def test_limits_guard_first(self):
        for kw in ({"vcpus": 8}, {"ram_mib": 99999}, {"disk_gib": 9999}, {"disk_gib": 1}):
            b = self.make()
            with self.assertRaises(be.LimitsRefused, msg=kw) as c:
                self.create(b, iso_path="/nonexistent/x.iso", **kw)
            self.assertIn("limits guard", c.exception.message("en"))
            self.assertEqual(self.r.calls, [])
        self.assertFalse(os.path.exists(self.store))

    def test_bad_iso(self):
        txt = os.path.join(self.tmp, "a.txt")
        open(txt, "w").close()
        cases = [("/nonexistent/x.iso", "be.iso_missing"), (txt, "be.iso_ext"),
                 ("http://example.com/a.iso", "be.iso_not_local"),
                 ("https://example.com/a.iso", "be.iso_not_local"),
                 (self.tmp + "/x.iso.exe", "be.iso_ext"), (self.tmp, "be.iso_ext")]
        for path, key in cases:
            with self.assertRaises(BackendError, msg=path) as c:
                self.create(iso_path=path)
            self.assertEqual(c.exception.key, key, path)
        for bad in ("", "-x.iso", "/a/../etc/x.iso", "a\n.iso"):
            with self.assertRaises(ValueError, msg=bad):
                self.create(iso_path=bad)
        self.assertEqual(self.r.calls, [])

    def test_directory_named_iso_refused(self):
        d = os.path.join(self.tmp, "dir.iso")
        os.mkdir(d)
        with self.assertRaises(BackendError):
            self.create(iso_path=d)

    def test_existing_vm_refused(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "list"): ok("vm\n")}))
        with self.assertRaises(BackendError) as c:
            self.create(b)
        self.assertEqual(c.exception.key, "be.exists")
        self.assertEqual(len(self.r.calls), 1)

    def test_existing_disk_not_overwritten(self):
        p = self.touch_disk()
        with self.assertRaises(BackendError) as c:
            self.create()
        self.assertEqual(c.exception.key, "be.disk_exists")
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b"x")

    def test_define_failure_removes_new_disk(self):
        def hook(args):
            if args[0] == "qemu-img":
                self.touch_disk()
        b = self.make(ScriptRunner(by_cmd={("virsh", "list"): ok(""),
                                           ("virsh", "define"): fail()}, hook=hook))
        with self.assertRaises(BackendError):
            self.create(b)
        self.assertFalse(os.path.exists(self.disk()))
        self.assertFalse(os.path.exists(self.r.define_path))

    def test_qemu_img_failure(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "list"): ok(""),
                                           ("qemu-img", "create"): fail()}))
        with self.assertRaises(BackendError):
            self.create(b)
        self.assertFalse(any("define" in c for c in self.r.calls))

    def test_hostile_names(self):
        for bad in ("-rf", "a b", "a;b", "$(x)", "../x", "a/b", "", "x" * 41, "<x>",
                    "a\nb", "a'b"):
            b = self.make()
            with self.assertRaises(ValueError, msg=bad):
                self.create(b, name=bad)
            self.assertEqual(self.r.calls, [], bad)

    def test_bad_numbers(self):
        for kw in ({"vcpus": 0}, {"ram_mib": -1}, {"disk_gib": "x"}, {"vcpus": True}):
            with self.assertRaises(ValueError):
                self.create(**kw)


class TestImport(Base):
    def setUp(self):
        super().setUp()
        self.img = os.path.join(self.tmp, "img.bin")
        with open(self.img, "wb") as f:
            f.write(b"data")
        self.info_argv = ("qemu-img", "info", "--output=json", self.img)

    def imp(self, info, **kw):
        b = self.make(ScriptRunner(responses={self.info_argv: info},
                                   by_cmd={("virsh", "list"): ok("")}))
        args = dict(name="vm", image_path=self.img, vcpus=2, ram_mib=2048)
        args.update(kw)
        return b.import_image(**args)

    def convert_calls(self):
        return [c for c in self.r.calls if c[:2] == ("qemu-img", "convert")]

    def test_accepted_formats(self):
        for fmt in ("qcow2", "raw", "vmdk", "vdi"):
            name = "vm-" + fmt
            self.imp(qinfo(fmt, filename=self.img), name=name)
            want = ("qemu-img", "convert", "-f", fmt, "-O", "qcow2", self.img, self.disk(name))
            self.assertEqual(self.r.calls[0], self.info_argv)
            self.assertIn(want, self.r.calls)
            self.assertEqual(self.r.timeouts[self.r.calls.index(want)], be.LONG_TIMEOUT)
            root = ET.fromstring(self.r.defined_xml[0])
            self.assertEqual([e.get("file") for e in root.iter("source")], [self.disk(name)])

    def test_refused_formats(self):
        for fmt in ("qed", "vhdx", "vpc", "luks", "nbd", "file", "iso", "../x"):
            with self.assertRaises(BackendError, msg=fmt) as c:
                self.imp(qinfo(fmt))
            self.assertEqual(c.exception.key, "be.image_format")
            self.assertEqual(self.convert_calls(), [])

    def test_backing_file_refused(self):
        for key in ("backing-filename", "full-backing-filename"):
            with self.assertRaises(BackendError) as c:
                self.imp(qinfo("qcow2", **{key: "/etc/shadow"}))
            self.assertEqual(c.exception.key, "be.image_backing")

    def test_external_extents_and_data_file_refused(self):
        ext = {"type": "vmdk", "data": {"extents": [{"filename": "/etc/passwd"}]}}
        with self.assertRaises(BackendError) as c:
            self.imp(qinfo("vmdk", **{"format-specific": ext}))
        self.assertEqual(c.exception.key, "be.image_external")
        df = {"type": "qcow2", "data": {"data-file": "/etc/passwd"}}
        with self.assertRaises(BackendError):
            self.imp(qinfo("qcow2", **{"format-specific": df}))

    def test_own_extent_ok(self):
        ext = {"type": "vmdk", "data": {"extents": [{"filename": self.img}]}}
        self.imp(qinfo("vmdk", **{"format-specific": ext}))

    def test_unreadable_info(self):
        for res in (ok("not json"), ok("[]"), ok("{}"), fail("bad image")):
            with self.assertRaises(BackendError):
                self.imp(res)

    def test_missing_and_url(self):
        for p in ("/nonexistent/img", "nbd://host/x", self.tmp):
            with self.assertRaises(BackendError, msg=p) as c:
                self.imp(qinfo(), image_path=p)
            self.assertEqual(c.exception.key, "be.image_missing")
        self.assertEqual(self.r.calls, [])

    def test_hostile_image_path(self):
        for p in ("-x", "../x", "json:{}\n"):
            with self.assertRaises(ValueError, msg=p):
                self.imp(qinfo(), image_path=p)

    def test_limits_use_virtual_size(self):
        with self.assertRaises(be.LimitsRefused):
            self.imp(qinfo("qcow2", vsize=900 * GIB))
        with self.assertRaises(be.LimitsRefused):
            self.imp(qinfo(), vcpus=64)
        self.assertEqual(self.convert_calls(), [])

    def test_small_image_ok(self):
        self.imp(qinfo("qcow2", vsize=GIB))

    def test_symlink_is_resolved(self):
        link = os.path.join(self.tmp, "link.img")
        os.symlink(self.img, link)
        self.imp(qinfo(), image_path=link)
        self.assertEqual(self.r.calls[0], self.info_argv)


class TestPower(Base):
    def test_start_stop(self):
        b = self.make()
        b.start("vm")
        b.stop("vm")
        self.assertEqual(self.r.calls, [tuple(V + ["start", "vm"]), tuple(V + ["shutdown", "vm"])])

    def test_force_stop_needs_confirm(self):
        b = self.make()
        for c in (False, None, "yes", 1):
            with self.assertRaises(BackendError):
                b.force_stop("vm", confirm=c)
        self.assertEqual(self.r.calls, [])
        b.force_stop("vm", confirm=True)
        self.assertEqual(self.r.calls, [tuple(V + ["destroy", "vm"])])

    def test_failure_propagates(self):
        b = self.make(ScriptRunner(default=fail("no such domain\x1b[31m")))
        with self.assertRaises(BackendError) as c:
            b.start("vm")
        msg = c.exception.message("en")
        self.assertIn("virsh start", msg)
        self.assertNotIn("\x1b", msg)

    def test_hostile_names_everywhere(self):
        b = self.make()
        ops = [b.start, b.stop, lambda n: b.force_stop(n, True),
               lambda n: b.delete_vm(n, confirm=True), b.snapshot_list,
               lambda n: b.snapshot_create(n, "s"), b.disk_info,
               lambda n: b.disk_grow(n, 20), lambda n: b.edit_resources(n, vcpus=1)]
        for bad in ("-x", "a b", "a;b", "$(id)", "", "a\nb", "../x"):
            for op in ops:
                with self.assertRaises(ValueError, msg=bad):
                    op(bad)
        self.assertEqual(self.r.calls, [])


if __name__ == "__main__":
    unittest.main()
