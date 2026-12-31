import os
import unittest

from vmstudio import backend as be
from vmstudio.backend import BackendError
from tests.base_libvirt import GIB, Base, qinfo
from tests.helpers import V, ScriptRunner, blklist, dominfo, fail, ok


class TestDelete(Base):
    UNDEF = ["undefine", "vm", "--nvram", "--snapshots-metadata"]

    def make_vm(self, state="shut off", rows=None):
        self.disk_p = self.touch_disk()
        self.iso_p = os.path.join(self.store, "keep.iso")
        open(self.iso_p, "w").close()
        rows = rows if rows is not None else [("file", "disk", "vda", self.disk_p),
                                              ("file", "cdrom", "sda", self.iso_p)]
        return self.make(ScriptRunner(by_cmd={("virsh", "dominfo"): ok(dominfo(state)),
                                              ("virsh", "domblklist"): ok(blklist(*rows))}))

    def undefines(self):
        return [c for c in self.r.calls if "undefine" in c]

    def test_confirm_required(self):
        b = self.make_vm()
        for c in (False, None, "yes"):
            with self.assertRaises(BackendError) as e:
                b.delete_vm("vm", remove_disk=True, confirm=c)
            self.assertEqual(e.exception.key, "be.confirm_required")
        self.assertEqual(self.r.calls, [])
        self.assertTrue(os.path.exists(self.disk_p))

    def test_running_refused(self):
        b = self.make_vm("running")
        with self.assertRaises(BackendError) as e:
            b.delete_vm("vm", confirm=True)
        self.assertEqual(e.exception.key, "be.not_shut_off")
        self.assertEqual(self.undefines(), [])

    def test_keeps_disk_by_default(self):
        b = self.make_vm()
        b.delete_vm("vm", confirm=True)
        self.assertEqual(self.r.calls[-1], tuple(V + self.UNDEF))
        self.assertTrue(os.path.exists(self.disk_p))

    def test_remove_disk_only_disk_not_iso(self):
        b = self.make_vm()
        b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertEqual(self.r.calls[-1], tuple(V + self.UNDEF))
        self.assertFalse(os.path.exists(self.disk_p))
        self.assertTrue(os.path.exists(self.iso_p))
        self.assertTrue(os.path.exists(self.iso))

    def test_iso_in_disk_slot_never_deleted(self):
        self.make_vm()
        b = self.make_vm(rows=[("file", "disk", "vda", self.iso_p)])
        with self.assertRaises(BackendError):
            b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertTrue(os.path.exists(self.iso_p))
        self.assertEqual(self.undefines(), [])

    def test_outside_storage_refused_before_undefine(self):
        outside = self.touch_disk("other", store=os.path.join(self.tmp, "elsewhere"))
        b = self.make_vm(rows=[("file", "disk", "vda", outside)])
        with self.assertRaises(BackendError) as e:
            b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertEqual(e.exception.key, "be.disk_outside")
        self.assertTrue(os.path.exists(outside))
        self.assertEqual(self.undefines(), [])

    def test_relative_path_refused(self):
        b = self.make_vm(rows=[("file", "disk", "vda", "disks/vm.qcow2")])
        with self.assertRaises(BackendError):
            b.delete_vm("vm", remove_disk=True, confirm=True)

    def test_outside_storage_ok_without_remove_disk(self):
        outside = self.touch_disk("other", store=os.path.join(self.tmp, "elsewhere"))
        b = self.make_vm(rows=[("file", "disk", "vda", outside)])
        b.delete_vm("vm", confirm=True)
        self.assertTrue(os.path.exists(outside))
        self.assertEqual(len(self.undefines()), 1)

    def test_symlink_escape_refused(self):
        outside = self.touch_disk("secret", store=os.path.join(self.tmp, "elsewhere"))
        os.makedirs(self.store, exist_ok=True)
        link = os.path.join(self.store, "link.qcow2")
        os.symlink(outside, link)
        b = self.make_vm(rows=[("file", "disk", "vda", link)])
        with self.assertRaises(BackendError):
            b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertTrue(os.path.exists(outside))

    def test_sibling_prefix_dir_refused(self):
        sib = self.touch_disk("x", store=self.store + "-evil")
        b = self.make_vm(rows=[("file", "disk", "vda", sib)])
        with self.assertRaises(BackendError):
            b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertTrue(os.path.exists(sib))

    def test_storage_dir_itself_refused(self):
        b = self.make_vm(rows=[("file", "disk", "vda", self.store)])
        with self.assertRaises(BackendError):
            b.delete_vm("vm", remove_disk=True, confirm=True)

    def test_undefine_failure_keeps_disk(self):
        b = self.make_vm()
        self.r.by_cmd[("virsh", "undefine")] = fail()
        with self.assertRaises(BackendError):
            b.delete_vm("vm", remove_disk=True, confirm=True)
        self.assertTrue(os.path.exists(self.disk_p))


class TestSnapshots(Base):
    def test_argv(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "snapshot-list"): ok("s1\n\ns2\n")}))
        b.snapshot_create("vm", "s1")
        self.assertEqual(b.snapshot_list("vm"), ["s1", "s2"])
        b.snapshot_restore("vm", "s1", confirm=True)
        b.snapshot_delete("vm", "s1")
        self.assertEqual(self.r.calls, [
            tuple(V + ["snapshot-create-as", "vm", "s1"]),
            tuple(V + ["snapshot-list", "vm", "--name"]),
            tuple(V + ["snapshot-revert", "vm", "s1"]),
            tuple(V + ["snapshot-delete", "vm", "s1"])])

    def test_restore_needs_confirm(self):
        b = self.make()
        for c in (False, None, "yes"):
            with self.assertRaises(BackendError):
                b.snapshot_restore("vm", "s1", confirm=c)
        self.assertEqual(self.r.calls, [])

    def test_hostile_snapshot_names(self):
        b = self.make()
        ops = [b.snapshot_create, b.snapshot_delete,
               lambda n, s: b.snapshot_restore(n, s, True)]
        for bad in ("-x", "a b", "a;b", "$(id)", "", "a\nb", "--all", "a/b"):
            for op in ops:
                with self.assertRaises(ValueError, msg=bad):
                    op("vm", bad)
        self.assertEqual(self.r.calls, [])


class DiskBase(Base):
    def setUp(self):
        super().setUp()
        self.path = self.touch_disk()

    def make_vm(self, state="shut off", vsize=10 * GIB, rows=None, **kw):
        rows = rows if rows is not None else [("file", "disk", "vda", self.path)]
        return self.make(ScriptRunner(by_cmd={
            ("virsh", "dominfo"): ok(dominfo(state, **kw)),
            ("virsh", "domblklist"): ok(blklist(*rows)),
            ("qemu-img", "info"): qinfo(vsize=vsize)}))

    def resizes(self):
        return [c for c in self.r.calls if c[:2] == ("qemu-img", "resize")]


class TestDisk(DiskBase):
    def test_info(self):
        b = self.make_vm()
        d = b.disk_info("vm")
        self.assertEqual(self.r.calls, [
            tuple(V + ["domblklist", "--details", "vm"]),
            ("qemu-img", "info", "--output=json", "--force-share", self.path)])
        self.assertEqual((d.path, d.format, d.virtual_size, d.virtual_gib),
                         (self.path, "qcow2", 10 * GIB, 10.0))

    def test_info_outside_storage_refused(self):
        other = self.touch_disk("o", store=os.path.join(self.tmp, "else"))
        b = self.make_vm(rows=[("file", "disk", "vda", other)])
        with self.assertRaises(BackendError) as e:
            b.disk_info("vm")
        self.assertEqual(e.exception.key, "be.disk_outside")

    def test_no_disk(self):
        b = self.make_vm(rows=[("file", "cdrom", "sda", self.iso)])
        with self.assertRaises(BackendError) as e:
            b.disk_info("vm")
        self.assertEqual(e.exception.key, "be.no_disk")

    def test_grow(self):
        b = self.make_vm()
        b.disk_grow("vm", 20)
        self.assertEqual(self.r.calls[-1], ("qemu-img", "resize", self.path, "20G"))

    def test_grow_refusals(self):
        cases = [("running", 20, "be.not_shut_off"), ("paused", 20, "be.not_shut_off"),
                 ("shut off", 5, "be.shrink"), ("shut off", 10, "be.not_larger")]
        for state, size, key in cases:
            b = self.make_vm(state)
            with self.assertRaises(BackendError, msg=(state, size)) as e:
                b.disk_grow("vm", size)
            self.assertEqual(e.exception.key, key)
            self.assertEqual(self.resizes(), [])

    def test_grow_limits(self):
        b = self.make_vm()
        with self.assertRaises(be.LimitsRefused):
            b.disk_grow("vm", 9999)
        self.assertEqual(self.resizes(), [])

    def test_grow_ignores_vm_cpu_ram_limits(self):
        self.make_vm(cpus=64).disk_grow("vm", 20)


class TestEdit(DiskBase):
    def mutations(self):
        return [c for c in self.r.calls
                if c[:2] == ("qemu-img", "resize") or (len(c) > 3 and c[3].startswith("set"))]

    def test_running_refused(self):
        b = self.make_vm("running")
        with self.assertRaises(BackendError) as e:
            b.edit_resources("vm", vcpus=2)
        self.assertEqual(e.exception.key, "be.not_shut_off")
        self.assertEqual(self.mutations(), [])

    def test_nothing(self):
        with self.assertRaises(BackendError) as e:
            self.make_vm().edit_resources("vm")
        self.assertEqual(e.exception.key, "be.nothing_to_edit")

    def test_increase(self):
        b = self.make_vm(cpus=2, mem_kib=2048 * 1024)
        b.edit_resources("vm", vcpus=4, ram_mib=4096, disk_gib=20)
        self.assertEqual(self.mutations(), [
            ("qemu-img", "resize", self.path, "20G"),
            tuple(V + ["setvcpus", "vm", "4", "--maximum", "--config"]),
            tuple(V + ["setvcpus", "vm", "4", "--config"]),
            tuple(V + ["setmaxmem", "vm", str(4096 * 1024), "--config"]),
            tuple(V + ["setmem", "vm", str(4096 * 1024), "--config"])])

    def test_decrease(self):
        b = self.make_vm(cpus=4, mem_kib=4096 * 1024)
        b.edit_resources("vm", vcpus=1, ram_mib=1024)
        self.assertEqual(self.mutations(), [
            tuple(V + ["setvcpus", "vm", "1", "--config"]),
            tuple(V + ["setvcpus", "vm", "1", "--maximum", "--config"]),
            tuple(V + ["setmem", "vm", str(1024 * 1024), "--config"]),
            tuple(V + ["setmaxmem", "vm", str(1024 * 1024), "--config"])])

    def test_unchanged_values_skipped(self):
        b = self.make_vm(cpus=2, mem_kib=2048 * 1024)
        b.edit_resources("vm", vcpus=2, ram_mib=2048)
        self.assertEqual(self.mutations(), [])

    def test_shrink_refused_before_any_change(self):
        b = self.make_vm()
        with self.assertRaises(BackendError) as e:
            b.edit_resources("vm", vcpus=1, disk_gib=5)
        self.assertEqual(e.exception.key, "be.shrink")
        self.assertEqual(self.mutations(), [])

    def test_limits_refused_before_any_change(self):
        for kw in ({"vcpus": 8}, {"ram_mib": 99999}, {"disk_gib": 9999}):
            b = self.make_vm()
            with self.assertRaises(be.LimitsRefused, msg=kw):
                b.edit_resources("vm", **kw)
            self.assertEqual(self.mutations(), [], kw)

    def test_only_changed_fields_are_guarded(self):
        # A VM already above today's RAM cap can still grow its disk.
        self.make_vm(mem_kib=64 * 1024 * 1024).edit_resources("vm", disk_gib=20)




class TestDisplayUri(Base):
    def test_valid_uri(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "domdisplay"): ok("spice://127.0.0.1:5900\n")}))
        self.assertEqual(b.display_uri("vm"), "spice://127.0.0.1:5900")
        self.assertEqual(self.r.calls[-1], tuple(V + ["domdisplay", "vm"]))

    def test_failure_or_odd_output_gives_none(self):
        b = self.make(ScriptRunner(by_cmd={("virsh", "domdisplay"): fail("not running")}))
        self.assertIsNone(b.display_uri("vm"))
        b = self.make(ScriptRunner(by_cmd={("virsh", "domdisplay"): ok("x; rm -rf /\n")}))
        self.assertIsNone(b.display_uri("vm"))
        b = self.make(ScriptRunner(by_cmd={("virsh", "domdisplay"): ok("")}))
        self.assertIsNone(b.display_uri("vm"))
