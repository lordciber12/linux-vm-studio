import unittest
import xml.etree.ElementTree as ET

from vmstudio import validate, xmlgen


def gen(**kw):
    args = dict(name="vm1", vcpus=2, ram_mib=2048, disk_path="/var/lib/libvirt/images/vm1.qcow2")
    args.update(kw)
    return ET.fromstring(xmlgen.build_domain_xml(**args))


class TestXml(unittest.TestCase):
    def test_basic(self):
        d = gen()
        self.assertEqual(d.get("type"), "kvm")
        self.assertEqual(d.findtext("name"), "vm1")
        self.assertEqual(d.findtext("vcpu"), "2")
        self.assertEqual((d.findtext("memory"), d.find("memory").get("unit")), ("2048", "MiB"))
        self.assertIsNone(d.find("os").get("firmware"))
        disks = d.findall("devices/disk")
        self.assertEqual(len(disks), 1)
        self.assertEqual(disks[0].find("target").get("bus"), "virtio")
        self.assertEqual(disks[0].find("source").get("file"), "/var/lib/libvirt/images/vm1.qcow2")
        nic = d.find("devices/interface")
        self.assertEqual((nic.get("type"), nic.find("source").get("network")), ("network", "default"))

    def test_iso_and_uefi(self):
        d = gen(iso_path="/tmp/a.iso", uefi=True)
        self.assertEqual(d.find("os").get("firmware"), "efi")
        cd = [x for x in d.findall("devices/disk") if x.get("device") == "cdrom"]
        self.assertEqual(len(cd), 1)
        self.assertEqual(cd[0].find("source").get("file"), "/tmp/a.iso")
        self.assertEqual([b.get("dev") for b in d.findall("os/boot")], ["cdrom", "hd"])

    def test_graphics_localhost_only(self):
        for g in xmlgen.GRAPHICS:
            d = gen(graphics=g)
            gfx = d.find("devices/graphics")
            self.assertEqual(gfx.get("type"), g)
            self.assertEqual(gfx.get("listen"), "127.0.0.1")
            self.assertEqual(gfx.find("listen").get("address"), "127.0.0.1")

    def test_session_uses_user_net(self):
        d = gen(uri_kind="session")
        self.assertEqual(d.find("devices/interface").get("type"), "user")

    def test_bad_args(self):
        for kw in ({"uri_kind": "x"}, {"graphics": "rdp"}, {"vcpus": 0}):
            with self.assertRaises(ValueError):
                gen(**kw)

    def test_hostile_name(self):
        hostile = "<x>&\"'"
        with self.assertRaises(ValueError):
            validate.vm_name(hostile)
        raw = xmlgen.build_domain_xml(hostile, 1, 512, "/d/<&>.img", iso_path='/i"\'.iso')
        d = ET.fromstring(raw)  # still well-formed
        self.assertEqual(d.findtext("name"), hostile)
        self.assertNotIn("<x>", raw)
        self.assertEqual(d.find("devices/disk/source").get("file"), "/d/<&>.img")


if __name__ == "__main__":
    unittest.main()
