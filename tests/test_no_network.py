import ast
import os
import unittest

BANNED = {"socket", "urllib", "http"}
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "vmstudio")


class TestNoNetwork(unittest.TestCase):
    def test_no_network_imports(self):
        found = []
        count = 0
        for dp, _, files in os.walk(ROOT):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                count += 1
                path = os.path.join(dp, fn)
                with open(path, encoding="utf-8") as f:
                    tree = ast.parse(f.read(), path)
                for node in ast.walk(tree):
                    names = []
                    if isinstance(node, ast.Import):
                        names = [a.name for a in node.names]
                    elif isinstance(node, ast.ImportFrom) and node.level == 0:
                        names = [node.module or ""]
                    for n in names:
                        if n.split(".")[0] in BANNED:
                            found.append((path, n))
        self.assertGreater(count, 0)
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
