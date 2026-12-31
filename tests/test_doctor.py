import unittest

from vmstudio import doctor
from vmstudio.runner import RecordingRunner, Result

INTEL = "processor : 0\nflags\t\t: fpu vme vmx sse\n"
AMD = "processor : 0\nflags\t\t: fpu svm sse\n"
NOVMX = "processor : 0\nflags\t\t: fpu vme sse\n"

OSREL = {
    "debian": 'ID=ubuntu\nID_LIKE=debian\n',
    "fedora": 'ID="fedora"\n',
    "arch": 'ID=arch\n',
    "opensuse": 'ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse openSUSE"\n',
}
ALL_BINS = {"virsh", "qemu-img", "qemu-system-x86_64", "swtpm"}
NET = "Name State Autostart Persistent\n---\n default active yes yes\n"


def make_env(family="debian", cpu=INTEL, bins=ALL_BINS, kvm=True, access=True,
             groups=("kvm",), ovmf=True, active="libvirtd", net=NET):
    resp = {}
    for svc in doctor.SERVICES:
        resp[("systemctl", "is-active", svc)] = Result(
            ("x",), 0 if svc == active else 3, "active\n" if svc == active else "inactive\n")
    resp[("virsh", "net-list", "--all")] = Result(("x",), 0, net)
    resp[("virsh", "pool-list", "--all")] = Result(("x",), 0, net)
    runner = RecordingRunner(resp)
    return doctor.DoctorEnv(
        cpuinfo=cpu, os_release=OSREL.get(family, family),
        which=lambda b: "/usr/bin/" + b if b in bins else None,
        dev_kvm_exists=kvm, dev_kvm_access=access, groups=list(groups),
        runner=runner, path_exists=lambda p: ovmf and p.endswith("OVMF_CODE.fd"))


def by_id(rep):
    return {c.id: c for c in rep.checks}


class TestDoctor(unittest.TestCase):
    def test_all_ok_each_family(self):
        for fam in OSREL:
            rep = doctor.run_doctor(make_env(fam))
            self.assertEqual(rep.family, fam)
            self.assertTrue(rep.ok, fam)
            self.assertEqual([c.status for c in rep.checks], ["ok"] * len(rep.checks))
            self.assertEqual(rep.missing, [])

    def test_missing_binaries_fix_per_family(self):
        expected = {
            "debian": "sudo apt-get install -y libvirt-daemon-system libvirt-clients",
            "fedora": "sudo dnf install -y libvirt-daemon-kvm libvirt-client",
            "arch": "sudo pacman -S --needed --noconfirm libvirt",
            "opensuse": "sudo zypper --non-interactive install libvirt-daemon-qemu libvirt-client",
        }
        for fam, cmd in expected.items():
            rep = doctor.run_doctor(make_env(fam, bins={"qemu-img", "qemu-system-x86_64"}))
            c = by_id(rep)["virsh"]
            self.assertEqual(c.status, "fail")
            self.assertEqual(c.fix, cmd)
            self.assertFalse(rep.ok)
            self.assertIn("libvirt", rep.missing)
            self.assertNotIn("network", by_id(rep))  # virsh absent: skipped

    def test_missing_vmx(self):
        rep = doctor.run_doctor(make_env(cpu=NOVMX))
        self.assertEqual(by_id(rep)["cpu"].status, "fail")
        self.assertIsNone(by_id(rep)["cpu"].fix)
        self.assertFalse(rep.ok)
        self.assertEqual(doctor.run_doctor(make_env(cpu=AMD)).checks[0].status, "ok")

    def test_no_dev_kvm(self):
        rep = doctor.run_doctor(make_env(kvm=False, access=False))
        self.assertEqual(by_id(rep)["kvm"].status, "fail")
        self.assertEqual(by_id(rep)["kvm"].fix, "sudo modprobe kvm_intel")

    def test_kvm_denied_and_group_hint(self):
        rep = doctor.run_doctor(make_env(access=False, groups=()))
        self.assertEqual(by_id(rep)["kvm"].status, "fail")
        self.assertIn("usermod", by_id(rep)["kvm"].fix)
        self.assertEqual(by_id(rep)["groups"].status, "warn")

    def test_optional_missing_is_warn(self):
        rep = doctor.run_doctor(make_env("fedora", bins=ALL_BINS - {"swtpm"}, ovmf=False))
        self.assertTrue(rep.ok)
        self.assertEqual(by_id(rep)["swtpm"].status, "warn")
        self.assertEqual(by_id(rep)["ovmf"].fix, "sudo dnf install -y edk2-ovmf")
        self.assertEqual(rep.missing, ["ovmf", "swtpm"])

    def test_service_virtqemud_and_inactive(self):
        self.assertEqual(by_id(doctor.run_doctor(make_env(active="virtqemud")))["service"].status, "ok")
        self.assertEqual(by_id(doctor.run_doctor(make_env(active=None)))["service"].status, "fail")

    def test_network_states(self):
        rep = doctor.run_doctor(make_env(net="Name State\n---\n default inactive\n"))
        self.assertEqual(by_id(rep)["network"].fix, "sudo virsh net-start default")
        rep = doctor.run_doctor(make_env(net="Name State\n---\n"))
        self.assertEqual(by_id(rep)["pool"].status, "warn")

    def test_unknown_family_no_fix(self):
        rep = doctor.run_doctor(make_env("ID=plan9\n", bins=set()))
        self.assertIsNone(rep.family)
        self.assertIsNone(by_id(rep)["virsh"].fix)

    def test_translated(self):
        en = doctor.run_doctor(make_env(cpu=NOVMX), "en").checks[0].message
        es = doctor.run_doctor(make_env(cpu=NOVMX), "es").checks[0].message
        self.assertNotEqual(en, es)


if __name__ == "__main__":
    unittest.main()
