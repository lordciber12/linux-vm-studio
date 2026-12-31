import io
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from unittest import mock

from vmstudio import backend as be
from vmstudio import cli, i18n, limits, viewmodel as vm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOST = limits.HostInfo(threads=8, ram_mib=16384, disk_free_gib=500)


def _py(code):
    env = dict(os.environ, PYTHONPATH=ROOT)
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=env, cwd=ROOT, timeout=60)


class TestImportWithoutTk(unittest.TestCase):
    """tkinter is optional: nothing but the GUI entry points may need it."""

    BLOCK = "import sys; sys.modules['tkinter'] = None\n"  # makes import fail

    def test_cli_and_viewmodel_do_not_import_tkinter(self):
        r = _py("import sys, vmstudio.cli, vmstudio.viewmodel\n"
                "assert 'tkinter' not in sys.modules, 'tkinter imported'\n"
                "cli_main = vmstudio.cli.main\n"
                "assert 'tkinter' not in sys.modules\n")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_gui_imports_cleanly_without_tkinter(self):
        r = _py(self.BLOCK + "import vmstudio.cli, vmstudio.gui as g\n"
                "assert g.tk is None and not g.tk_available()\n"
                "assert g.TK_ERROR\n")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_gui_main_explains_and_exits_nonzero(self):
        r = _py(self.BLOCK + "import sys, vmstudio.gui as g\nsys.exit(g.main(['--demo']))\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("tkinter", r.stderr)
        self.assertIn("vm-studio-cli", r.stderr)

    def test_cli_gui_subcommand_without_tkinter(self):
        r = _py(self.BLOCK + "import sys, vmstudio.cli as c\n"
                "sys.exit(c.main(['gui', '--demo']))\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("tkinter", r.stderr)

    def test_python_dash_m_vmstudio_gui(self):
        env = dict(os.environ, PYTHONPATH=ROOT)
        code = "import sys; sys.modules['tkinter'] = None; import runpy; " \
               "runpy.run_module('vmstudio.gui', run_name='__main__')"
        r = subprocess.run([sys.executable, "-c", code, "--demo"], capture_output=True,
                           text=True, env=env, cwd=ROOT, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("tkinter", r.stderr)


class TestCliGuiSubcommand(unittest.TestCase):
    def test_dispatch(self):
        from vmstudio import gui
        with mock.patch.object(gui, "run", return_value=0) as run:
            self.assertEqual(cli.main(["--demo", "gui"]), 0)
            run.assert_called_once_with(demo=True, uri=be.DEFAULT_URI, lang=None)
            run.reset_mock()
            cli.main(["gui", "--uri", "qemu:///system", "--lang", "es"])
            run.assert_called_once_with(demo=False, uri="qemu:///system", lang="es")

    def test_gui_main_args(self):
        from vmstudio import gui
        with mock.patch.object(gui, "run", return_value=0) as run:
            self.assertEqual(gui.main(["--demo", "--lang", "es"]), 0)
            run.assert_called_once_with(True, be.DEFAULT_URI, "es")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            gui.main(["--lang", "xx"])

    def test_entry_point_declared(self):
        with open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8") as f:
            self.assertIn('vm-studio = "vmstudio.gui:main"', f.read())


class TestStringsUsed(unittest.TestCase):
    def test_every_literal_gui_key_exists(self):
        pat = re.compile(r'"((?:gui|wiz)\.[a-z0-9_.]*)"')
        found = set()
        for fn in ("gui.py", "viewmodel.py"):
            with open(os.path.join(ROOT, "vmstudio", fn), encoding="utf-8") as f:
                found.update(pat.findall(f.read()))
        self.assertGreater(len(found), 50)
        missing = sorted(k for k in found if not k.endswith(".") and k not in i18n.EN)
        self.assertEqual(missing, [])

    def test_dynamic_key_families_exist(self):
        families = [("gui.bar.", ("cpu", "ram", "disk")),
                    ("gui.wiz.step.", vm.STEPS),
                    ("gui.wiz.profile.", limits.PROFILES),
                    ("gui.doctor.summary.", ("green", "amber", "red")),
                    ("gui.btn.", tuple(vm.vm_actions("running"))),
                    ("gui.state.", ("running", "stopped", "paused", "unknown")),
                    ("wiz.", ("vcpus", "ram", "disk"))]
        for prefix, names in families:
            for n in names:
                self.assertIn(prefix + n, i18n.EN, prefix + n)
                self.assertIn(prefix + n, i18n.ES, prefix + n)


def _skip_reason():
    try:
        import tkinter
    except ImportError:
        return "tkinter is not installed"
    try:
        root = tkinter.Tk()
        root.destroy()
    except tkinter.TclError as e:
        return "no display available (%s)" % e
    return None


SKIP = _skip_reason()


def pump(app, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if app.idle() and app._q.empty():
            app.update()
            return
        time.sleep(0.01)
    raise AssertionError("background work did not finish")


@unittest.skipIf(SKIP is not None, SKIP or "")
class TestGuiSmoke(unittest.TestCase):
    def setUp(self):
        from vmstudio import gui
        self.gui = gui
        self.backend = be.FakeBackend.demo(HOST)
        self.app = gui.App(self.backend, "qemu:///session", demo=True, lang="en", host=HOST)
        self.addCleanup(self.app._quit)
        pump(self.app)

    def test_list_detail_and_start_stop(self):
        app = self.app
        self.assertEqual([v.name for v in app.vms], ["demo-debian", "demo-ubuntu"])
        self.assertEqual(app.selected, "demo-debian")
        self.assertEqual(str(app.action_btns["start"]["state"]), "normal")
        self.assertEqual(str(app.action_btns["stop"]["state"]), "disabled")
        app.action_btns["start"].invoke()
        pump(app)
        self.assertEqual(self.backend.vms["demo-debian"].state, be.STATE_RUNNING)
        self.assertEqual(str(app.action_btns["stop"]["state"]), "normal")

    def test_force_stop_and_delete_need_confirmation(self):
        app = self.app
        app.select("demo-ubuntu")
        pump(app)
        with mock.patch.object(self.gui.Confirm, "show", return_value=False) as c:
            app.action_btns["force_stop"].invoke()
            pump(app)
            self.assertTrue(c.called)
        self.assertEqual(self.backend.vms["demo-ubuntu"].state, be.STATE_RUNNING)
        with mock.patch.object(self.gui.Confirm, "show", return_value=True):
            app.action_btns["force_stop"].invoke()
            pump(app)
        self.assertEqual(self.backend.vms["demo-ubuntu"].state, be.STATE_OFF)
        with mock.patch.object(self.gui.Confirm, "show", return_value=False):
            app.delete()
        self.assertIn("demo-ubuntu", self.backend.vms)
        with mock.patch.object(self.gui.Confirm, "show", return_value=True):
            app.delete()
            pump(app)
        self.assertNotIn("demo-ubuntu", self.backend.vms)

    def test_language_switch_at_runtime(self):
        app = self.app
        self.assertEqual(app.nav["vms"]["text"], "Virtual machines")
        app.set_lang("es")
        pump(app)
        self.assertEqual(app.nav["vms"]["text"], i18n.ES["gui.nav.vms"])
        self.assertEqual(app.action_btns["start"]["text"], i18n.ES["gui.btn.start"])
        self.assertIn("demo", app.conn_text)

    def test_console_shows_uri_when_no_viewer(self):
        app = self.app
        app.select("demo-ubuntu")
        pump(app)
        with mock.patch.object(self.gui.Info, "show") as show:
            app.console()
            pump(app)
        self.assertEqual(show.call_count, 1)

    def test_doctor_and_consent(self):
        app = self.app
        app._show("doctor")
        pump(app)
        self.assertIsNotNone(app.report)
        self.assertEqual(str(app.b_install["state"]), "normal")
        model = vm.ConsentDialog.from_report(app.report)
        win = self.gui.ConsentWindow(app, model)
        self.assertEqual(str(win.install_btn["state"]), "disabled")
        win.typed.set("INSTALL")
        self.assertEqual(str(win.install_btn["state"]), "normal")
        win._finish(vm.ACTION_CANCEL)
        self.assertEqual(win.result, vm.ACTION_CANCEL)

    def test_wizard_creates_vm(self):
        app = self.app
        with tempfile.TemporaryDirectory() as d:
            iso = os.path.join(d, "x.iso")
            with open(iso, "wb") as f:
                f.write(b"iso")
            wiz = vm.Wizard(HOST)
            win = self.gui.WizardWindow(app, wiz)
            self.addCleanup(lambda: win.winfo_exists() and win.destroy())
            self.assertEqual(str(win.b_next["state"]), "disabled")
            win.v_name.set("newvm")
            win.v_path.set(iso)
            app.update()
            self.assertEqual(str(win.b_next["state"]), "normal")
            win._next()
            self.assertEqual(wiz.step, vm.STEP_RESOURCES)
            win.v_cpu.set("99")  # live limits feedback blocks Next
            app.update()
            self.assertEqual(str(win.b_next["state"]), "disabled")
            win.v_cpu.set("2")
            app.update()
            self.assertEqual(str(win.b_next["state"]), "normal")
            win._next()
            self.assertEqual(wiz.step, vm.STEP_REVIEW)
            win._next()
            self.assertEqual(wiz.step, vm.STEP_CREATE)
            pump(app)
            self.assertTrue(wiz.done)
            self.assertEqual(win.created, "newvm")
            self.assertIn("newvm", self.backend.vms)


if __name__ == "__main__":
    unittest.main()
