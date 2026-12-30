import unittest

from vmstudio import deps
from vmstudio.runner import RecordingRunner, Result

EXPECT = {
    "debian": ["sudo", "apt-get", "install", "-y", "qemu-system-x86", "qemu-utils", "swtpm"],
    "fedora": ["sudo", "dnf", "install", "-y", "qemu-kvm", "qemu-img", "swtpm"],
    "arch": ["sudo", "pacman", "-S", "--needed", "--noconfirm", "qemu-system-x86", "qemu-img", "swtpm"],
    "opensuse": ["sudo", "zypper", "--non-interactive", "install", "qemu-x86", "qemu-tools", "swtpm"],
}


class TestDeps(unittest.TestCase):
    def test_exact_argv(self):
        for fam, argv in EXPECT.items():
            self.assertEqual(deps.build_install_command(fam, ["qemu", "swtpm"]), argv)

    def test_pkexec_and_dedupe(self):
        argv = deps.build_install_command("debian", ["ovmf", "ovmf"], "pkexec")
        self.assertEqual(argv, ["pkexec", "apt-get", "install", "-y", "ovmf"])

    def test_bad_input(self):
        for args in (("gentoo", ["qemu"]), ("debian", ["nope"]), ("debian", []),
                     ("debian", ["qemu"], "su")):
            with self.assertRaises(ValueError):
                deps.build_install_command(*args)

    def test_dry_run_default(self):
        r = RecordingRunner()
        out = deps.install_deps("arch", ["ovmf"], r)
        self.assertEqual(out.status, "dry-run")
        self.assertEqual(r.calls, [])
        out = deps.install_deps("arch", ["ovmf"], r, yes=False, confirm_word="INSTALL")
        self.assertEqual(out.status, "dry-run")
        self.assertEqual(r.calls, [])

    def test_refusals_run_nothing(self):
        r = RecordingRunner()
        out = deps.install_deps("arch", ["ovmf"], r, yes=True)
        self.assertEqual((out.status, out.reason), ("refused", "deps.refused_no_consent"))
        for word in ("install", "INSTALL ", "yes", ""):
            out = deps.install_deps("arch", ["ovmf"], r, yes=True, confirm_word=word)
            self.assertEqual((out.status, out.reason), ("refused", "deps.refused_bad_word"))
        self.assertEqual(r.calls, [])

    def test_consent_runs_exact_argv(self):
        r = RecordingRunner(default=Result(("x",), 0))
        out = deps.install_deps("fedora", ["ovmf"], r, yes=True, confirm_word="INSTALL")
        self.assertEqual(out.status, "done")
        self.assertEqual(r.calls, [("sudo", "dnf", "install", "-y", "edk2-ovmf")])
        r = RecordingRunner(default=Result(("x",), 1))
        out = deps.install_deps("fedora", ["ovmf"], r, yes=True, confirm_word="INSTALL")
        self.assertEqual(out.status, "failed")


if __name__ == "__main__":
    unittest.main()
