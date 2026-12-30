import string
import unittest

from vmstudio import i18n


class TestI18n(unittest.TestCase):
    def test_parity(self):
        self.assertEqual(set(i18n.ES), set(i18n.EN))

    def test_non_empty(self):
        for lang, table in i18n.STRINGS.items():
            for k, v in table.items():
                self.assertTrue(v.strip(), (lang, k))

    def test_same_placeholders(self):
        f = string.Formatter()
        for k in i18n.EN:
            a = {n for _, n, _, _ in f.parse(i18n.EN[k]) if n}
            b = {n for _, n, _, _ in f.parse(i18n.ES[k]) if n}
            self.assertEqual(a, b, k)

    def test_t(self):
        self.assertIn("5", i18n.t("limits.disk_under", "en", value=5, min=8))
        self.assertEqual(i18n.t("missing.key", "es"), "missing.key")
        self.assertEqual(i18n.t("limits.ok", "xx"), i18n.EN["limits.ok"])


if __name__ == "__main__":
    unittest.main()
