import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr

from vmstudio import backend as be
from vmstudio import i18n
from vmstudio.cli import main
from tests.helpers import HOST, V, ScriptRunner, blklist, dominfo, ok


def run(argv, **kw):
    buf, err = io.StringIO(), io.StringIO()
    kw.setdefault("host", HOST)
    with redirect_stderr(err):
        code = main(argv, out=buf, **kw)
    return code, buf.getvalue(), err.getvalue()


def jrun(argv, **kw):
    code, out, err = run(argv, **kw)
    return code, json.loads(out), err


class TestDemoJson(unittest.TestCase):
    def test_list(self):
        code, d, _ = jrun(["--demo", "--json", "list"])
        self.assertEqual(code, 0)
        self.assertTrue(d["ok"])
        self.assertEqual([v["name"] for v in d["result"]], ["demo-debian", "demo-ubuntu"])
        self.assertEqual(set(d["result"][0]), {"name", "state", "vcpus", "ram_mib"})

    def test_flags_accepted_after_subcommand(self):
        code, d, _ = jrun(["list", "--demo", "--json"])
        self.assertEqual((code, len(d["result"])), (0, 2))

    def test_demo_never_runs_commands(self):
        r = ScriptRunner()
        code, _, _ = jrun(["--demo", "--json", "start", "demo-debian"], runner=r)
        self.assertEqual((code, r.calls), (0, []))

    def test_create_import(self):
        code, d, _ = jrun(["--demo", "--json", "create", "new", "--iso", "/x/a.iso",
                           "--vcpus", "2", "--ram-mib", "2048", "--disk-gib", "20", "--uefi"])
        self.assertEqual(code, 0)
        self.assertIn("new", d["message"])
        self.assertNotIn("boot", d["message"].lower().replace("not been started", ""))
        code, d, _ = jrun(["--demo", "--json", "import", "imp", "--image", "/x/d.qcow2",
                           "--vcpus", "1", "--ram-mib", "1024"])
        self.assertEqual(code, 0)

    def test_refusals_exit_1_with_json_error(self):
        cases = [["create", "n", "--iso", "/x/a.iso", "--vcpus", "8", "--ram-mib", "2048",
                  "--disk-gib", "20"],
                 ["create", "n", "--iso", "/x/a.txt", "--vcpus", "1", "--ram-mib", "2048",
                  "--disk-gib", "20"],
                 ["delete", "demo-debian"], ["stop", "demo-ubuntu", "--force"],
                 ["snapshot", "restore", "demo-ubuntu", "clean-install"],
                 ["disk", "grow", "demo-debian", "--size-gib", "8"],
                 ["edit", "demo-ubuntu", "--vcpus", "1"], ["edit", "demo-debian"],
                 ["start", "ghost"]]
        for argv in cases:
            code, d, err = jrun(["--demo", "--json"] + argv)
            self.assertEqual((code, d["ok"], err), (1, False, ""), argv)
            self.assertTrue(d["error"])

    def test_invalid_args_exit_2(self):
        code, d, _ = jrun(["--demo", "--json", "start", "a;b"])
        self.assertEqual((code, d["ok"]), (2, False))
        code, out, err = run(["--demo", "start", "a;b"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Invalid argument", err)

    def test_argparse_rejects(self):
        for argv in (["--demo", "start", "-rf"], ["--demo", "create", "n", "--iso", "x.iso",
                                                  "--vcpus", "0", "--ram-mib", "1", "--disk-gib", "8"],
                     ["--uri"], ["snapshot"], ["--demo", "snapshot"], ["--demo", "disk"]):
            with redirect_stderr(io.StringIO()):
                try:
                    code = main(argv, out=io.StringIO(), host=HOST)
                except SystemExit as e:
                    code = e.code
            self.assertEqual(code, 2, argv)

    def test_full_flow(self):
        steps = [
            ["start", "demo-debian"], ["stop", "demo-debian"],
            ["start", "demo-debian"], ["stop", "demo-debian", "--force", "--yes"],
            ["snapshot", "create", "demo-debian", "snap1"],
            ["snapshot", "restore", "demo-debian", "snap1", "--yes"],
            ["snapshot", "delete", "demo-debian", "snap1"],
            ["disk", "grow", "demo-debian", "--size-gib", "32"],
            ["edit", "demo-debian", "--vcpus", "2", "--ram-mib", "3072", "--disk-gib", "40"],
            ["delete", "demo-debian", "--remove-disk", "--yes"]]
        shared = be.FakeBackend.demo(HOST)  # --demo state is per invocation
        for s in steps:
            code, d, err = jrun(["--json"] + s, backend=shared)
            self.assertEqual((code, d["ok"]), (0, True), (s, d, err))

    def test_snapshot_list_and_disk_info(self):
        code, d, _ = jrun(["--demo", "--json", "snapshot", "list", "demo-ubuntu"])
        self.assertEqual(d["result"], ["clean-install"])
        code, d, _ = jrun(["--demo", "--json", "disk", "info", "demo-ubuntu"])
        self.assertEqual((d["result"]["format"], d["result"]["virtual_gib"]), ("qcow2", 32.0))

    def test_text_output_and_lang(self):
        code, out, _ = run(["--demo", "list"])
        self.assertIn("demo-ubuntu  running  2  4096", out)
        code, out, _ = run(["--demo", "--lang", "es", "list"])
        self.assertIn("ESTADO", out)
        code, out, err = run(["--demo", "--lang", "es", "delete", "demo-debian"])
        self.assertEqual((code, out), (1, ""))
        self.assertIn("confirmación", err)
        code, out, _ = run(["--demo", "snapshot", "list", "demo-debian"])
        self.assertIn("No snapshots", out)
        code, out, _ = run(["--demo", "disk", "info", "demo-debian"])
        self.assertIn("qcow2", out)

    def test_existing_commands_still_take_flags_either_side(self):
        code, d, _ = jrun(["--json", "limits", "--vcpus", "2", "--ram-mib", "4096",
                           "--disk-gib", "32"])
        self.assertEqual((code, d["ok"]), (0, True))
        code, out, _ = run(["limits", "--vcpus", "9", "--ram-mib", "4096", "--disk-gib", "32",
                            "--lang", "es"])
        self.assertEqual(code, 1)
        self.assertIn("vCPU", out)


class TestLibvirtViaCli(unittest.TestCase):
    def test_real_backend_gets_uri_and_runner(self):
        r = ScriptRunner(by_cmd={("virsh", "list"): ok("a\n"),
                                 ("virsh", "dominfo"): ok(dominfo("running", 2, 1048576))})
        code, d, _ = jrun(["--json", "--uri", "qemu:///system", "list"], runner=r)
        self.assertEqual(code, 0)
        self.assertEqual(d["result"], [{"name": "a", "state": "running", "vcpus": 2,
                                        "ram_mib": 1024}])
        self.assertEqual(r.calls[0], ("virsh", "-c", "qemu:///system", "list", "--all", "--name"))

    def test_default_uri(self):
        r = ScriptRunner()
        run(["start", "vm"], runner=r)
        self.assertEqual(r.calls, [tuple(V + ["start", "vm"])])

    def test_bad_uri_is_refusal(self):
        r = ScriptRunner()
        code, d, _ = jrun(["--json", "--uri", "qemu+ssh://h/system", "list"], runner=r)
        self.assertEqual((code, d["ok"], r.calls), (1, False, []))

    def test_injected_backend(self):
        code, d, _ = jrun(["--json", "list"], backend=be.FakeBackend())
        self.assertEqual(d["result"], [])

    def test_delete_without_yes_runs_nothing(self):
        r = ScriptRunner()
        code, _, _ = run(["delete", "vm", "--remove-disk"], runner=r)
        self.assertEqual((code, r.calls), (1, []))


class TestI18nCoverage(unittest.TestCase):
    def test_every_referenced_key_exists_in_both_languages(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "vmstudio")
        used = set()
        for fn in ("backend.py", "cli.py"):
            with open(os.path.join(root, fn), encoding="utf-8") as f:
                used |= set(re.findall(r'"((?:be|ok|list|snap|disk)\.[a-z_]+)"', f.read()))
        self.assertGreater(len(used), 30)
        for k in sorted(used):
            self.assertIn(k, i18n.EN, k)
            self.assertIn(k, i18n.ES, k)

    def test_backend_error_messages_render_in_both_languages(self):
        for k in [k for k in i18n.EN if k.startswith(("be.", "ok."))]:
            for lang in i18n.LANGS:
                self.assertNotEqual(i18n.t(k, lang), "", k)


if __name__ == "__main__":
    unittest.main()
