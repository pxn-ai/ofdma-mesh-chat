"""requirements.txt lists every package the app imports, so an install by the README can
start it."""

import ast
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PACKAGE = {"zmq": "pyzmq", "shiboken6": "PySide6"}  # import name -> package, where they differ
OPTIONAL = {"msgpack"}  # used when it is there


def imports(path):
    """The top-level names of the modules a file imports, the app's own left out."""
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            yield node.module.split(".")[0]


class Requirements(unittest.TestCase):
    def test_every_import_is_listed(self):
        with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
            lines = [line.split("#")[0].strip() for line in f]
        listed = {re.match(r"[\w.-]+", line).group() for line in lines if line}
        used = set()
        for folder, _, files in os.walk(os.path.join(ROOT, "ofdma_chat")):
            for name in files:
                if name.endswith(".py"):
                    used |= set(imports(os.path.join(folder, name)))
        used -= set(sys.stdlib_module_names) | OPTIONAL
        self.assertEqual({PACKAGE.get(name, name) for name in used}, listed)


if __name__ == "__main__":
    unittest.main()
