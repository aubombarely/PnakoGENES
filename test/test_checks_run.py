#!/usr/bin/env python3
"""Tests for smoke checks before a run, --check_tools and the not-installed hint."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import registry, runner  # noqa: E402
from helpers import GENOME, Workspace  # noqa: E402

SCRIPT = ROOT / "scripts" / "PnakoGENES.py"
TEST_REG = TEST / "registry_test.yaml"


def cli(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                          env=dict(os.environ) | (env or {}))


class TestChecks(unittest.TestCase):
    """Smoke checks stop a run early and can be called on their own."""

    def test_failed_check_stops_before_prediction(self) -> None:
        ws = Workspace()
        res = ws.run("--run", "fakepred:1.0:demo", env={"FAKECHECK_FAIL": "1"})
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("fake check failed", res.stderr)
        self.assertIn("fakepred 1.0", res.stderr)
        self.assertEqual(ws.call_lines("pred"), [])

    def test_check_tools_cli(self) -> None:
        res = cli("--registry", str(TEST_REG), "--check_tools", "fakepred:1.0")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("fakepred 1.0: OK", res.stdout)
        res = cli("--registry", str(TEST_REG), "--check_tools", "fakepred:1.0",
                  env={"FAKECHECK_FAIL": "1"})
        self.assertEqual(res.returncode, 2)
        res = cli("--registry", str(TEST_REG), "--check_tools", "nope:1")
        self.assertEqual(res.returncode, 2)
        self.assertIn("fakepred:1.0", res.stdout + res.stderr)

    def test_check_tools_reports_missing_paths(self) -> None:
        home = tempfile.mkdtemp()
        res = cli("--registry", str(ROOT / "registry" / "default.yaml"), "--check_tools",
                  "helixer:0.3.8", env={"PNAKOGENES_HOME": home})
        self.assertEqual(res.returncode, 2)
        self.assertIn("helixer 0.3.8: FAILED", res.stdout)
        self.assertIn("not found", res.stdout)

    def test_not_installed_hint(self) -> None:
        home = tempfile.mkdtemp()
        out = Path(tempfile.mkdtemp()) / "out"
        res = cli("--registry", str(ROOT / "registry" / "default.yaml"), "--genome", str(GENOME),
                  "--run", "annevo:2.3.3:Magnoliopsida", "--gpu", "none", "--output", str(out),
                  "--disable_co2_tracking", env={"PNAKOGENES_HOME": home})
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("pnakogenes_install.sh --annevo 2.3.3", res.stderr)

    def test_salvia_unchanged(self) -> None:
        spec = registry.load_registry(ROOT / "registry" / "salvia.yaml")["helixer"]["0.3.8"]
        self.assertIsNone(spec.check)
        cmd = runner.wrap_runtime(spec, ["Helixer.py"], "singularity")
        self.assertEqual(cmd[:5], ["singularity", "exec", "--nv", "--bind", "/data"])
        self.assertEqual(cmd[5], spec.image)


if __name__ == "__main__":
    unittest.main()
