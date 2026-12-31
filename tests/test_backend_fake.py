import hashlib
import os
import tempfile
import unittest

from vmstudio import backend as be
from vmstudio.backend import BackendError, FakeBackend
from tests.helpers import HOST


class TestFake(unittest.TestCase):
    def setUp(self):
        self.b = FakeBackend.demo(HOST)

    def key(self, fn, *a, **kw):
        with self.assertRaises(BackendError) as c:
            fn(*a, **kw)
        return c.exception.key

    def test_demo_seed(self):
        vms = self.b.list_vms()
        self.assertEqual([(v.name, v.state, v.vcpus, v.ram_mib) for v in vms],
                         [("demo-debian", "shut_off", 1, 2048),
                          ("demo-ubuntu", "running", 2, 4096)])
        self.assertEqual(FakeBackend(HOST).list_vms(), [])

    def test_create_and_list(self):
        self.b.create_vm("new", "/x/a.iso", 2, 2048, 20)
        v = [v for v in self.b.list_vms() if v.name == "new"][0]
        self.assertEqual((v.state, v.vcpus, v.ram_mib), ("shut_off", 2, 2048))
        self.assertEqual(self.key(self.b.create_vm, "new", "/x/a.iso", 1, 512, 10), "be.exists")

    def test_create_refusals(self):
        self.assertEqual(self.key(self.b.create_vm, "n", "/x/a.iso", 8, 2048, 20), "be.limits_refused")
        self.assertEqual(self.key(self.b.create_vm, "n", "/x/a.txt", 2, 2048, 20), "be.iso_ext")
        self.assertEqual(self.key(self.b.create_vm, "n", "http://h/a.iso", 2, 2048, 20),
                         "be.iso_not_local")
        self.assertEqual(self.key(self.b.create_vm, "n", "/nonexistent/a.iso", 2, 2048, 20,
                                  checksum="0" * 64), "be.iso_missing")
        self.assertEqual(len(self.b.list_vms()), 2)

    def test_create_checksum(self):
        with tempfile.TemporaryDirectory() as d:
            iso = os.path.join(d, "a.iso")
            with open(iso, "wb") as f:
                f.write(b"abc")
            self.b.create_vm("ok1", iso, 1, 512, 10, checksum=hashlib.sha256(b"abc").hexdigest())
            self.assertEqual(self.key(self.b.create_vm, "bad", iso, 1, 512, 10, checksum="1" * 64),
                             "be.checksum_mismatch")

    def test_hostile_names(self):
        for bad in ("-x", "a b", "a;b", "", "$(id)", "a\nb", "../x", "x" * 41):
            for fn in (self.b.start, self.b.stop, self.b.snapshot_list, self.b.disk_info,
                       lambda n: self.b.create_vm(n, "/x/a.iso", 1, 512, 10),
                       lambda n: self.b.delete_vm(n, confirm=True)):
                with self.assertRaises(ValueError, msg=bad):
                    fn(bad)
        for bad in ("-x", "a b", "a;b", ""):
            with self.assertRaises(ValueError):
                self.b.snapshot_create("demo-ubuntu", bad)

    def test_power(self):
        self.assertEqual(self.key(self.b.start, "demo-ubuntu"), "be.already_running")
        self.b.start("demo-debian")
        self.assertEqual(self.key(self.b.force_stop, "demo-debian"), "be.confirm_required")
        self.b.stop("demo-debian")
        self.assertEqual(self.key(self.b.stop, "demo-debian"), "be.not_running")
        self.b.start("demo-debian")
        self.b.force_stop("demo-debian", confirm=True)
        self.assertEqual(self.key(self.b.start, "ghost"), "be.not_found")

    def test_delete(self):
        self.assertEqual(self.key(self.b.delete_vm, "demo-debian"), "be.confirm_required")
        self.assertEqual(self.key(self.b.delete_vm, "demo-debian", confirm="yes"),
                         "be.confirm_required")
        self.assertEqual(self.key(self.b.delete_vm, "demo-ubuntu", confirm=True), "be.not_shut_off")
        self.b.delete_vm("demo-debian", remove_disk=True, confirm=True)
        self.assertEqual([v.name for v in self.b.list_vms()], ["demo-ubuntu"])

    def test_snapshots(self):
        self.b.snapshot_create("demo-debian", "s1")
        self.assertEqual(self.key(self.b.snapshot_create, "demo-debian", "s1"), "be.snap_exists")
        self.assertEqual(self.b.snapshot_list("demo-debian"), ["s1"])
        self.assertEqual(self.key(self.b.snapshot_restore, "demo-debian", "s1"),
                         "be.confirm_required")
        self.assertEqual(self.key(self.b.snapshot_restore, "demo-debian", "nope", confirm=True),
                         "be.snap_missing")
        self.b.snapshot_restore("demo-debian", "s1", confirm=True)
        self.b.snapshot_delete("demo-debian", "s1")
        self.assertEqual(self.b.snapshot_list("demo-debian"), [])
        self.assertEqual(self.key(self.b.snapshot_delete, "demo-debian", "s1"), "be.snap_missing")

    def test_disk(self):
        self.assertEqual(self.b.disk_info("demo-debian").virtual_gib, 16.0)
        self.b.disk_grow("demo-debian", 24)
        self.assertEqual(self.b.disk_info("demo-debian").virtual_gib, 24.0)
        self.assertEqual(self.key(self.b.disk_grow, "demo-debian", 8), "be.shrink")
        self.assertEqual(self.key(self.b.disk_grow, "demo-debian", 24), "be.not_larger")
        self.assertEqual(self.key(self.b.disk_grow, "demo-ubuntu", 64), "be.not_shut_off")
        self.assertEqual(self.key(self.b.disk_grow, "demo-debian", 9999), "be.limits_refused")

    def test_edit(self):
        self.b.edit_resources("demo-debian", vcpus=3, ram_mib=4096, disk_gib=20)
        v = [v for v in self.b.list_vms() if v.name == "demo-debian"][0]
        self.assertEqual((v.vcpus, v.ram_mib), (3, 4096))
        self.assertEqual(self.b.disk_info("demo-debian").virtual_gib, 20.0)
        self.assertEqual(self.key(self.b.edit_resources, "demo-ubuntu", vcpus=1), "be.not_shut_off")
        self.assertEqual(self.key(self.b.edit_resources, "demo-debian"), "be.nothing_to_edit")
        self.assertEqual(self.key(self.b.edit_resources, "demo-debian", vcpus=99), "be.limits_refused")
        self.assertEqual(self.key(self.b.edit_resources, "demo-debian", disk_gib=10), "be.shrink")
        # a refused edit changes nothing
        self.assertEqual(self.key(self.b.edit_resources, "demo-debian", vcpus=2, disk_gib=10),
                         "be.shrink")
        v = [v for v in self.b.list_vms() if v.name == "demo-debian"][0]
        self.assertEqual(v.vcpus, 3)

    def test_import(self):
        self.b.import_image("imp", "/x/disk.vmdk", 2, 2048)
        self.assertEqual(self.key(self.b.import_image, "imp2", "/x/disk.exe", 2, 2048),
                         "be.image_format")
        self.assertEqual(self.key(self.b.import_image, "imp3", "nbd://h/x.qcow2", 2, 2048),
                         "be.image_format")

    def test_limits_message_translated(self):
        with self.assertRaises(be.LimitsRefused) as c:
            self.b.create_vm("n", "/x/a.iso", 8, 2048, 20)
        self.assertIn("vCPU", c.exception.message("en"))
        self.assertIn("Rechazado", c.exception.message("es"))


if __name__ == "__main__":
    unittest.main()


class TestGuiHelpers(unittest.TestCase):
    def test_display_uri_and_host_info(self):
        from vmstudio import limits
        host = limits.HostInfo(4, 8192, 100)
        b = FakeBackend.demo(host)
        self.assertEqual(b.host_info(), host)
        self.assertTrue(b.display_uri("demo-ubuntu").startswith("spice://"))
        self.assertIsNone(b.display_uri("demo-debian"))  # shut off
