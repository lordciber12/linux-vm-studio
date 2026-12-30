import io
import json
import unittest
from contextlib import redirect_stderr

from vmstudio import limits
from vmstudio.cli import main

H = limits.HostInfo(threads=8, ram_mib=16384, disk_free_gib=500)


def run(argv, host=H):
    buf = io.StringIO()
    code = main(argv, host=host, out=buf)
    return code, buf.getvalue()


class TestCli(unittest.TestCase):
    def test_json_ok(self):
        code, out = run(["limits", "--vcpus", "2", "--ram-mib", "4096",
                         "--disk-gib", "32", "--json"])
        d = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(d["ok"])
        self.assertEqual(d["errors"], [])
        self.assertEqual(d["max"], {"vcpus": 7, "ram_mib": 12288, "disk_gib": 450})
        self.assertEqual(set(d["profiles"]), {"light", "balanced", "performance"})

    def test_json_refused_es(self):
        code, out = run(["limits", "--vcpus", "9", "--ram-mib", "4096",
                         "--disk-gib", "32", "--json", "--lang", "es"])
        d = json.loads(out)
        self.assertEqual(code, 1)
        self.assertFalse(d["ok"])
        self.assertEqual(len(d["errors"]), 1)
        self.assertIn("vCPU", d["errors"][0])

    def test_text(self):
        code, out = run(["limits", "--vcpus", "1", "--ram-mib", "1024", "--disk-gib", "8"])
        self.assertEqual(code, 0)
        self.assertIn("within", out)

    def test_bad_args(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                run(["limits", "--vcpus", "0", "--ram-mib", "1", "--disk-gib", "8"])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
