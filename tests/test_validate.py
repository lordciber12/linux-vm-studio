import unittest

from vmstudio import validate as v


class TestValidate(unittest.TestCase):
    def test_names_ok(self):
        for n in ("vm1", "a-b_c.d", "_x", "A" * 40):
            self.assertEqual(v.vm_name(n), n)

    def test_names_bad(self):
        for n in ("", "-vm", "a" * 41, "a b", "a/b", "vm;rm", "ñandú", "a\n"):
            with self.assertRaises(ValueError, msg=repr(n)):
                v.vm_name(n)

    def test_paths(self):
        self.assertEqual(v.local_path("/tmp/a.iso"), "/tmp/a.iso")
        self.assertEqual(v.local_path("a..b/c"), "a..b/c")
        for p in ("", "-x", "../x", "a/../b", "a\x00b", "a\tb", "a\x7fb", ".."):
            with self.assertRaises(ValueError, msg=repr(p)):
                v.local_path(p)

    def test_positive_int(self):
        self.assertEqual(v.positive_int("4"), 4)
        for x in (0, -1, "x", "", None, True, 1.5):
            with self.assertRaises(ValueError, msg=repr(x)):
                v.positive_int(x)


if __name__ == "__main__":
    unittest.main()
