import os
import tempfile
import unittest
from collections import namedtuple

from vmstudio import limits as L

H = L.HostInfo(threads=8, ram_mib=16384, disk_free_gib=500)


class TestLimits(unittest.TestCase):
    def keys(self, *a, host=H):
        return [r.key for r in L.check_request(*a, host).refusals]

    def test_caps(self):
        self.assertEqual(L.max_vcpus(H), 7)
        self.assertEqual(L.max_ram_mib(H), 12288)
        self.assertEqual(L.max_disk_gib(H), 450)

    def test_ok_at_caps(self):
        self.assertEqual(self.keys(7, 12288, 450), [])
        self.assertEqual(self.keys(1, 512, 8), [])

    def test_above_caps(self):
        self.assertEqual(self.keys(8, 12289, 451),
                         ["limits.vcpus_over", "limits.ram_over", "limits.disk_over"])

    def test_disk_min(self):
        self.assertEqual(self.keys(1, 1024, 7), ["limits.disk_under"])

    def test_small_host(self):
        h = L.HostInfo(threads=1, ram_mib=2048, disk_free_gib=8)
        self.assertEqual(L.max_vcpus(h), 1)
        self.assertEqual(L.max_ram_mib(h), 0)
        self.assertEqual(self.keys(1, 512, 8, host=h),
                         ["limits.ram_no_host", "limits.disk_no_host"])

    def test_ram_reserve_floor(self):
        h = L.HostInfo(threads=4, ram_mib=4096, disk_free_gib=100)
        self.assertEqual(L.max_ram_mib(h), 2048)  # 25% < 2048, so 2048 kept

    def test_low_disk(self):
        h = L.HostInfo(threads=4, ram_mib=16384, disk_free_gib=20)
        self.assertEqual(L.max_disk_gib(h), 18)
        self.assertEqual(self.keys(1, 1024, 19, host=h), ["limits.disk_over"])
        h2 = L.HostInfo(threads=4, ram_mib=16384, disk_free_gib=8)
        self.assertEqual(self.keys(1, 1024, 8, host=h2), ["limits.disk_no_host"])

    def test_messages_have_number_cause_fix(self):
        res = L.check_request(8, 12289, 451, H)
        for lang in ("en", "es"):
            msgs = res.messages(lang)
            self.assertEqual(len(msgs), 3)
            self.assertIn("7", msgs[0])
            self.assertIn("12288", msgs[1])
            self.assertIn("450", msgs[2])
            self.assertTrue(all("{" not in m for m in msgs))

    def test_profiles_within_caps(self):
        hosts = [H, L.HostInfo(2, 8192, 40), L.HostInfo(64, 262144, 5000)]
        for h in hosts:
            for p in L.PROFILES:
                s = L.suggest(p, h)
                self.assertTrue(L.check_request(s["vcpus"], s["ram_mib"],
                                                s["disk_gib"], h).ok, (p, h, s))
        with self.assertRaises(ValueError):
            L.suggest("nope", H)

    def test_read_host_info(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "meminfo")
            with open(p, "w") as f:
                f.write("MemTotal:       8388608 kB\nMemFree: 1 kB\n")
            du = namedtuple("du", "total used free")
            h = L.read_host_info(p, "/x", cpu_count=lambda: 6,
                                 disk_usage=lambda _p: du(0, 0, 100 * 1024 ** 3 + 5))
            self.assertEqual(h, L.HostInfo(6, 8192, 100))
            with open(p, "w") as f:
                f.write("nothing\n")
            with self.assertRaises(ValueError):
                L.read_host_info(p)


if __name__ == "__main__":
    unittest.main()
