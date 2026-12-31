import os
import unittest

from vmstudio import backend as be
from vmstudio import deps, doctor, i18n, limits, viewmodel as vm
from vmstudio.runner import RecordingRunner, Result

HOST = limits.HostInfo(threads=8, ram_mib=16384, disk_free_gib=500)
# caps for HOST: 7 vCPUs, 12288 MiB RAM, 450 GiB disk


def make_wizard(**kw):
    kw.setdefault("exists", lambda p: True)
    return vm.Wizard(HOST, **kw)


def fill_source(w, kind=vm.SRC_ISO, name="vm1", path="/tmp/x.iso", **kw):
    w.set_source(kind, name, path, **kw)


class TestLangAndRows(unittest.TestCase):
    def test_default_lang(self):
        self.assertEqual(vm.default_lang({"LANG": "es_ES.UTF-8"}), "es")
        self.assertEqual(vm.default_lang({"LANG": "en_US.UTF-8"}), "en")
        self.assertEqual(vm.default_lang({"LANG": "C"}), "en")
        self.assertEqual(vm.default_lang({}), "en")
        self.assertEqual(vm.default_lang({"LC_ALL": "es_MX", "LANG": "en_US"}), "es")

    def test_pills(self):
        self.assertEqual(vm.state_pill("running", "en"), ("Running", vm.PILL_GREEN))
        self.assertEqual(vm.state_pill("shut_off", "en"), ("Stopped", vm.PILL_MUTED))
        self.assertEqual(vm.state_pill("paused", "es"), ("En pausa", vm.PILL_AMBER))
        self.assertEqual(vm.state_pill("weird")[1], vm.PILL_MUTED)

    def test_format_ram(self):
        self.assertEqual(vm.format_ram(512), "512 MiB")
        self.assertEqual(vm.format_ram(4096), "4 GiB")
        self.assertEqual(vm.format_ram(1536), "1.5 GiB")

    def test_row(self):
        row = vm.format_vm_row(be.VMInfo("a", "running", 2, 4096), "en")
        self.assertEqual((row.name, row.pill_label, row.pill_role),
                         ("a", "Running", vm.PILL_GREEN))
        self.assertIn("2 vCPU", row.summary)
        self.assertIn("4 GiB", row.summary)

    def test_actions(self):
        run, off = vm.vm_actions("running"), vm.vm_actions("shut_off")
        self.assertTrue(run["stop"] and run["force_stop"] and run["console"])
        self.assertFalse(run["start"] or run["delete"])
        self.assertTrue(off["start"] and off["delete"])
        self.assertFalse(off["stop"] or off["force_stop"] or off["console"])


class TestBars(unittest.TestCase):
    def test_fractions_against_caps(self):
        cpu, ram, disk = vm.resource_bars(7, 6144, 225, HOST)
        self.assertEqual((cpu.cap, ram.cap, disk.cap), (7, 12288, 450))
        self.assertEqual(cpu.fraction, 1.0)
        self.assertAlmostEqual(ram.fraction, 0.5)
        self.assertAlmostEqual(disk.fraction, 0.5)
        self.assertEqual(ram.level, vm.LEVEL_OK)
        self.assertEqual(cpu.level, vm.LEVEL_WARN)  # at the cap, not over it

    def test_over_cap_is_clamped_and_flagged(self):
        cpu = vm.resource_bars(20, 1, 1, HOST)[0]
        self.assertEqual(cpu.fraction, 1.0)
        self.assertTrue(cpu.over)

    def test_missing_values_and_zero_cap(self):
        bars = vm.resource_bars(None, None, None, HOST)
        self.assertTrue(all(b.fraction == 0 for b in bars))
        self.assertTrue(vm.make_bar("ram", 5, 0).over)
        self.assertEqual(vm.make_bar("ram", 0, 0).fraction, 0.0)

    def test_caption(self):
        bar = vm.resource_bars(2, 4096, 32, HOST)[1]
        self.assertIn("12 GiB", vm.bar_caption(bar, "en"))


class TestLimitsFeedback(unittest.TestCase):
    def test_ok(self):
        fb = vm.limits_feedback("2", "2048", "20", HOST)
        self.assertTrue(fb.ok)
        self.assertEqual(len(fb.bars), 3)

    def test_over_cap_gives_refusals_with_text(self):
        fb = vm.limits_feedback(8, 20000, 9999, HOST)
        self.assertEqual({i.key for i in fb.issues},
                         {"limits.vcpus_over", "limits.ram_over", "limits.disk_over"})
        self.assertIn("maximum is 7", fb.issues[0].message("en"))
        self.assertIn("m\u00e1ximo es 7", fb.issues[0].message("es"))

    def test_matches_limits_module(self):
        res = limits.check_request(1, 1024, 4, HOST)
        fb = vm.limits_feedback(1, 1024, 4, HOST)
        self.assertEqual([i.key for i in fb.issues], [r.key for r in res.refusals])

    def test_non_numbers(self):
        fb = vm.limits_feedback("abc", "", "0", HOST)
        self.assertEqual([i.key for i in fb.issues], ["wiz.err.number"] * 3)
        self.assertIn("vCPUs", fb.issues[0].message("en"))
        self.assertIn("vCPU", fb.issues[0].message("es"))

    def test_fixed_disk_ignores_disk_input(self):
        fb = vm.limits_feedback(1, 1024, "junk", HOST, fixed_disk=True)
        self.assertTrue(fb.ok)
        self.assertEqual(fb.bars[2].value, 0)


class TestWizard(unittest.TestCase):
    def test_starts_at_source_with_balanced_defaults(self):
        w = make_wizard()
        s = limits.suggest("balanced", HOST)
        self.assertEqual(w.step, vm.STEP_SOURCE)
        self.assertEqual((w.vcpus, w.ram_mib, w.disk_gib),
                         (s["vcpus"], s["ram_mib"], s["disk_gib"]))
        self.assertFalse(w.can_next())  # no name / path yet
        self.assertFalse(w.next())
        self.assertEqual(w.step, vm.STEP_SOURCE)

    def test_full_happy_path_iso(self):
        w = make_wizard()
        fill_source(w, sha256="AB" * 32, uefi=True)
        self.assertEqual(w.issues(), [])
        self.assertTrue(w.next())
        self.assertEqual(w.step, vm.STEP_RESOURCES)
        w.set_resources("2", "4096", "32")
        self.assertTrue(w.next())
        self.assertEqual(w.step, vm.STEP_REVIEW)
        self.assertTrue(w.next())
        self.assertEqual(w.step, vm.STEP_CREATE)
        req = w.request()
        self.assertEqual(req, vm.CreateRequest(vm.SRC_ISO, "vm1", "/tmp/x.iso", 2, 4096,
                                               32, True, "ab" * 32))
        w.mark_done()
        self.assertTrue(w.done)

    def test_back_and_no_back_from_create(self):
        w = make_wizard()
        fill_source(w)
        w.next()
        w.next()
        self.assertEqual(w.step, vm.STEP_REVIEW)
        self.assertTrue(w.back())
        self.assertEqual(w.step, vm.STEP_RESOURCES)
        self.assertTrue(w.back())
        self.assertEqual(w.step, vm.STEP_SOURCE)
        self.assertFalse(w.back())
        w.next()
        w.next()
        w.next()
        self.assertEqual(w.step, vm.STEP_CREATE)
        self.assertFalse(w.back())
        self.assertFalse(w.next())
        with self.assertRaises(RuntimeError):
            w.set_resources(1, 1024, 16)

    def test_resources_step_blocks_on_limits(self):
        w = make_wizard()
        fill_source(w)
        w.next()
        w.set_resources(8, 2048, 32)  # one more vCPU than allowed
        self.assertFalse(w.can_next())
        self.assertFalse(w.next())
        self.assertEqual(w.step, vm.STEP_RESOURCES)
        self.assertEqual([i.key for i in w.issues()], ["limits.vcpus_over"])
        w.set_resources(7, 2048, 32)
        self.assertTrue(w.next())

    def test_source_validation(self):
        cases = [
            (dict(name=""), "wiz.err.name"),
            (dict(name="-bad"), "wiz.err.name"),
            (dict(name="a b"), "wiz.err.name"),
            (dict(name="x" * 41), "wiz.err.name"),
            (dict(path=""), "wiz.err.path"),
            (dict(path="../x.iso"), "wiz.err.path"),
            (dict(path="-x.iso"), "wiz.err.path"),
            (dict(path="http://h/x.iso"), "be.iso_not_local"),
            (dict(path="/tmp/x.img"), "be.iso_ext"),
            (dict(sha256="zz"), "be.checksum_format"),
        ]
        for kw, key in cases:
            w = make_wizard()
            args = dict(name="vm1", path="/tmp/x.iso")
            args.update(kw)
            w.set_source(vm.SRC_ISO, args["name"], args["path"],
                         kw.get("sha256", ""))
            self.assertIn(key, [i.key for i in w.source_issues()], kw)
            self.assertFalse(w.can_next(), kw)

    def test_missing_file_and_duplicate_name(self):
        w = make_wizard(exists=lambda p: False)
        fill_source(w)
        self.assertEqual([i.key for i in w.source_issues()], ["be.iso_missing"])
        w = make_wizard(existing_names=("vm1",))
        fill_source(w)
        self.assertEqual([i.key for i in w.source_issues()], ["be.exists"])

    def test_import_path(self):
        w = make_wizard()
        fill_source(w, vm.SRC_IMPORT, "imp", "/tmp/disk.qcow2")
        self.assertEqual(w.issues(), [])
        self.assertTrue(w.fixed_disk)
        w.next()
        w.set_resources(2, 2048, "garbage")  # disk ignored for imports
        self.assertTrue(w.next())
        w.next()
        req = w.request()
        self.assertEqual((req.kind, req.disk_gib), (vm.SRC_IMPORT, limits.MIN_DISK_GIB))
        self.assertIsNone(req.checksum)
        w2 = make_wizard()
        fill_source(w2, vm.SRC_IMPORT, "imp", "/tmp/disk.iso")
        self.assertEqual([i.key for i in w2.source_issues()], ["be.image_format"])

    def test_request_refuses_invalid(self):
        with self.assertRaises(ValueError):
            make_wizard().request()

    def test_failure_returns_to_review(self):
        w = make_wizard()
        fill_source(w)
        w.next()
        w.next()
        w.next()
        w.mark_failed("boom")
        self.assertEqual((w.step, w.error, w.done), (vm.STEP_REVIEW, "boom", False))
        self.assertTrue(w.next())  # can retry
        self.assertIsNone(w.error)

    def test_profile_and_bad_kind(self):
        w = make_wizard()
        w.apply_profile("performance")
        s = limits.suggest("performance", HOST)
        self.assertEqual(w.vcpus, s["vcpus"])
        with self.assertRaises(ValueError):
            w.apply_profile("nope")
        with self.assertRaises(ValueError):
            w.set_source("floppy", "a", "b")

    def test_create_request_applies_to_backend(self):
        b = be.FakeBackend(HOST)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.iso")
            with open(p, "wb") as f:
                f.write(b"x")
            vm.CreateRequest(vm.SRC_ISO, "made", p, 2, 2048, 16).apply(b)
        self.assertEqual([v.name for v in b.list_vms()], ["made"])
        vm.CreateRequest(vm.SRC_IMPORT, "imp", "/x/d.qcow2", 1, 1024, 8).apply(b)
        self.assertEqual(len(b.list_vms()), 2)


def report(*checks, family="debian"):
    return doctor.Report(family, list(checks))


class TestDoctorMapping(unittest.TestCase):
    def test_levels(self):
        rep = report(doctor.Check("a", "ok", "fine"),
                     doctor.Check("b", "warn", "hmm", fix="do b"),
                     doctor.Check("c", "fail", "bad", fix="do c", needs=("qemu",)))
        items = vm.doctor_items(rep)
        self.assertEqual([i.level for i in items], ["green", "amber", "red"])
        self.assertEqual(items[2].fix, "do c")
        self.assertEqual(items[2].needs, ("qemu",))
        self.assertEqual(vm.doctor_summary_level(rep), vm.LEVEL_RED)

    def test_summary_levels(self):
        self.assertEqual(vm.doctor_summary_level(report(doctor.Check("a", "ok", "x"))),
                         vm.LEVEL_GREEN)
        self.assertEqual(vm.doctor_summary_level(
            report(doctor.Check("a", "ok", "x"), doctor.Check("b", "warn", "y"))),
            vm.LEVEL_AMBER)
        self.assertEqual(vm.doctor_summary_level(report()), vm.LEVEL_GREEN)

    def test_unknown_status_is_red(self):
        self.assertEqual(vm.doctor_level("???"), vm.LEVEL_RED)

    def test_real_doctor_report_maps(self):
        env = doctor.DoctorEnv(
            cpuinfo="flags: vmx\n", os_release="ID=debian\n", which=lambda n: None,
            dev_kvm_exists=True, dev_kvm_access=True, groups=[],
            runner=RecordingRunner(default=Result(("x",), 1)))
        rep = doctor.run_doctor(env, "en")
        levels = {i.id: i.level for i in vm.doctor_items(rep)}
        self.assertEqual(levels["cpu"], "green")
        self.assertEqual(levels["groups"], "amber")
        self.assertEqual(levels["virsh"], "red")


class TestConsent(unittest.TestCase):
    def model(self, **kw):
        return vm.ConsentDialog("debian", ["qemu", "swtpm"], **kw)

    def test_default_is_cancel_and_install_disabled(self):
        m = self.model()
        self.assertEqual(m.default_action, vm.ACTION_CANCEL)
        self.assertFalse(m.install_enabled)
        self.assertEqual(m.resolve(), vm.ACTION_CANCEL)
        self.assertEqual(m.resolve(vm.ACTION_INSTALL), vm.ACTION_CANCEL)
        self.assertEqual(m.resolve("whatever"), vm.ACTION_CANCEL)

    def test_shows_exact_command(self):
        m = self.model(elevator="sudo")
        self.assertEqual(m.command, "sudo apt-get install -y qemu-system-x86 qemu-utils swtpm")
        self.assertEqual(list(m.argv), deps.build_install_command(
            "debian", ["qemu", "swtpm"], "sudo"))

    def test_install_needs_explicit_word(self):
        m = self.model()
        for text in ("", "install", "INSTAL", "yes", "INSTALL now"):
            m.set_typed(text)
            self.assertFalse(m.install_enabled, text)
            self.assertEqual(m.resolve(vm.ACTION_INSTALL), vm.ACTION_CANCEL)
        m.set_typed("INSTALL")
        self.assertTrue(m.install_enabled)
        self.assertEqual(m.resolve(vm.ACTION_INSTALL), vm.ACTION_INSTALL)
        self.assertEqual(m.resolve(), vm.ACTION_CANCEL)  # Enter/close still cancels

    def test_changing_command_clears_consent(self):
        m = self.model(elevator="sudo")
        m.set_typed("INSTALL")
        m.set_elevator("pkexec")
        self.assertFalse(m.install_enabled)
        self.assertTrue(m.command.startswith("pkexec "))

    def test_elevator_default_from_which(self):
        self.assertEqual(self.model(which=lambda n: "/usr/bin/pkexec").elevator, "pkexec")
        self.assertEqual(self.model(which=lambda n: None).elevator, "sudo")
        with self.assertRaises(ValueError):
            self.model().set_elevator("su")

    def test_from_report(self):
        rep = doctor.Report("debian", [doctor.Check("a", "fail", "m", needs=("qemu",))])
        self.assertIsNotNone(vm.ConsentDialog.from_report(rep))
        self.assertIsNone(vm.ConsentDialog.from_report(doctor.Report(None, rep.checks)))
        self.assertIsNone(vm.ConsentDialog.from_report(
            doctor.Report("debian", [doctor.Check("a", "ok", "m")])))

    def test_run_is_gated(self):
        r = RecordingRunner(default=Result(("x",), 0))
        m = self.model(elevator="sudo")
        out = m.run(r)  # nothing typed: dry run, runs nothing
        self.assertEqual(out.status, "dry-run")
        self.assertEqual(r.calls, [])
        m.set_typed("INSTALL")
        out = m.run(r)
        self.assertEqual(out.status, "done")
        self.assertEqual(r.calls, [m.argv])


class TestConsoleAndErrors(unittest.TestCase):
    def test_console_plan(self):
        both = {"virt-viewer": "/u/vv", "remote-viewer": "/u/rv"}.get
        p = vm.console_plan("vm1", "qemu:///session", "spice://h:1", both)
        self.assertEqual(p.argv, ("/u/vv", "-c", "qemu:///session", "vm1"))
        rv = {"remote-viewer": "/u/rv"}.get
        p = vm.console_plan("vm1", "qemu:///session", "spice://h:1", rv)
        self.assertEqual(p.argv, ("/u/rv", "spice://h:1"))
        p = vm.console_plan("vm1", "qemu:///session", None, rv)
        self.assertIsNone(p.argv)
        p = vm.console_plan("vm1", "qemu:///session", "spice://h:1", lambda n: None)
        self.assertEqual((p.argv, p.display_uri), (None, "spice://h:1"))
        with self.assertRaises(ValueError):
            vm.console_plan("-bad", "qemu:///session", None, both)

    def test_describe_error(self):
        self.assertIn("not found", vm.describe_error(be.BackendError("be.not_found", name="x")))
        self.assertIn("Invalid argument", vm.describe_error(ValueError("v")))
        self.assertIn("RuntimeError", vm.describe_error(RuntimeError("r")))


class TestPurity(unittest.TestCase):
    def test_no_tkinter_import(self):
        import ast
        path = os.path.join(os.path.dirname(vm.__file__), "viewmodel.py")
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        self.assertFalse([n for n in names if n.split(".")[0] in ("tkinter", "Tkinter")])


if __name__ == "__main__":
    unittest.main()
