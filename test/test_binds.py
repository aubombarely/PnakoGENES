#!/usr/bin/env python3
"""Tests for container binds added at run time (v0.3.0)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import preflight, registry, runner  # noqa: E402
from helpers import GENOME, Workspace  # noqa: E402

TEST_REG = TEST / "registry_test.yaml"


class TestBinds(unittest.TestCase):
    """container_binds and wrap_runtime."""

    def test_binds_dedup_nested_missing(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        a = tmp / "a"
        (a / "b").mkdir(parents=True)
        link = tmp / "link"
        link.symlink_to(a)
        got = preflight.container_binds([a, a / "b", tmp / "missing", link])
        self.assertEqual(got, [str(a.resolve())])

    def test_wrap_runtime_binds(self) -> None:
        spec = registry.load_registry(TEST_REG)["fakecont"]["1.0"]
        cmd = runner.wrap_runtime(spec, ["x"], "apptainer", ["/x", "/y"])
        self.assertEqual(cmd, ["apptainer", "exec", "--nv", "--bind", "/x,/y", spec.image, "x"])
        self.assertEqual(runner.wrap_runtime(spec, ["x"], "apptainer"),
                         ["apptainer", "exec", "--nv", spec.image, "x"])

    def test_dry_run_shows_binds(self) -> None:
        ws = Workspace()
        res = ws.run("--run", "fakecont:1.0:demo", "--dry_run")
        self.assertEqual(res.returncode, 0, res.stderr)
        line = next(ln for ln in res.stderr.splitlines() if "predict :" in ln)
        binds = line.split("--bind ", 1)[1].split(" ", 1)[0].split(",")
        self.assertIn(str(GENOME.parent.resolve()), binds)
        self.assertIn(str(ws.out.resolve()), binds)


if __name__ == "__main__":
    unittest.main()
