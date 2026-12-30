import io
import json
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr

from vmstudio.cli import main
from vmstudio.runner import RecordingRunner, Result
from tests.test_doctor import make_env, NOVMX


def run(argv, **kw):
    buf = io.StringIO()
    with redirect_stderr(io.StringIO()):
        code = main(argv, out=buf, **kw)
    return code, buf.getvalue()


class TestDoctorCli(unittest.TestCase):
    def test_json_ok(self):
        code, out = run(["doctor", "--json"], env=make_env("fedora"))
        d = json.loads(out)
        self.assertEqual((code, d["ok"], d["family"]), (0, True, "fedora"))
        self.assertIn("cpu", [c["id"] for c in d["checks"]])

    def test_json_fail_es(self):
        code, out = run(["doctor", "--json", "--lang", "es"],
                        env=make_env("arch", cpu=NOVMX, bins={"qemu-img"}))
        d = json.loads(out)
        self.assertEqual((code, d["ok"]), (1, False))
        self.assertIn("libvirt", d["missing"])
        virsh = [c for c in d["checks"] if c["id"] == "virsh"][0]
        self.assertEqual(virsh["fix"], "sudo pacman -S --needed --noconfirm libvirt")

    def test_text(self):
        code, out = run(["doctor"], env=make_env("debian", bins=set()))
        self.assertEqual(code, 1)
        self.assertIn("[FAIL]", out)
        self.assertIn("fix: sudo apt-get install -y", out)


class TestInstallCli(unittest.TestCase):
    def setUp(self):
        self.env = make_env("debian", bins={"qemu-img", "qemu-system-x86_64", "swtpm"})
        self.r = RecordingRunner(default=Result(("x",), 0))

    def test_dry_run(self):
        code, out = run(["install-deps"], env=self.env, runner=self.r)
        self.assertEqual(code, 0)
        self.assertIn("sudo apt-get install -y libvirt-daemon-system libvirt-clients", out)
        self.assertEqual(self.r.calls, [])

    def test_yes_wrong_word(self):
        code, _ = run(["install-deps", "--yes"], env=self.env, runner=self.r,
                      input_fn=lambda p: "yes")
        self.assertEqual(code, 1)
        self.assertEqual(self.r.calls, [])

    def test_yes_install(self):
        code, _ = run(["install-deps", "--yes"], env=self.env, runner=self.r,
                      input_fn=lambda p: "INSTALL")
        self.assertEqual(code, 0)
        self.assertEqual(self.r.calls[-1][:4], ("sudo", "apt-get", "install", "-y"))

    def test_unknown_family(self):
        code, _ = run(["install-deps"], env=make_env("ID=plan9\n", bins=set()), runner=self.r)
        self.assertEqual(code, 2)


class TestXmlCli(unittest.TestCase):
    def test_xml(self):
        code, out = run(["xml", "--name", "vm1", "--vcpus", "2", "--ram-mib", "2048",
                         "--disk", "/tmp/d.qcow2", "--iso", "/tmp/a.iso", "--uefi"])
        self.assertEqual(code, 0)
        self.assertEqual(ET.fromstring(out).findtext("name"), "vm1")

    def test_hostile_name_rejected(self):
        code, out = run(["xml", "--name", "<x>&\"'", "--vcpus", "1", "--ram-mib", "512",
                         "--disk", "/tmp/d"])
        self.assertEqual((code, out), (2, ""))


if __name__ == "__main__":
    unittest.main()
