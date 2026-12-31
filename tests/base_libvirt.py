"""Common fixtures for the LibvirtBackend tests."""

import json
import os
import shutil
import tempfile
import unittest

from vmstudio.backend import LibvirtBackend
from tests.helpers import HOST, ScriptRunner, ok

GIB = 1024 ** 3


def qinfo(fmt="qcow2", vsize=10 * GIB, **extra):
    d = {"format": fmt, "virtual-size": vsize, "actual-size": 4096, "filename": "x"}
    d.update(extra)
    return ok(json.dumps(d))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = os.path.join(self.tmp, "disks")
        self.iso = os.path.join(self.tmp, "inst.iso")
        with open(self.iso, "wb") as f:
            f.write(b"not really an iso")

    def make(self, runner=None, **kw):
        self.r = runner or ScriptRunner()
        return LibvirtBackend(self.r, storage_dir=self.store, host=HOST, **kw)

    def disk(self, name="vm"):
        return os.path.join(self.store, name + ".qcow2")

    def touch_disk(self, name="vm", store=None):
        d = store or self.store
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name + ".qcow2")
        with open(p, "wb") as f:
            f.write(b"x")
        return p
