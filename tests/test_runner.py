import sys
import unittest

from vmstudio.runner import RecordingRunner, Result, Runner


class TestRunner(unittest.TestCase):
    def test_real_run(self):
        r = Runner().run([sys.executable, "-c", "print('hi')"])
        self.assertTrue(r.ok)
        self.assertEqual(r.stdout.strip(), "hi")

    def test_no_shell_string(self):
        with self.assertRaises(TypeError):
            Runner().run("echo hi")

    def test_missing_binary(self):
        self.assertEqual(Runner().run(["/nonexistent/bin"]).returncode, 127)

    def test_recording(self):
        rr = RecordingRunner({("a", "b"): Result(("a", "b"), 0, "out")})
        self.assertEqual(rr.run(["a", "b"]).stdout, "out")
        self.assertEqual(rr.run(["c"]).returncode, 127)
        self.assertEqual(rr.calls, [("a", "b"), ("c",)])


if __name__ == "__main__":
    unittest.main()
