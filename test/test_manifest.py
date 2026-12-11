#!/usr/bin/env python3
"""Tests for install_manifest.json and its use in provenance (v0.3.0)."""

from __future__ import annotations

import json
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

from pnakogenes import manifest, utils  # noqa: E402
from helpers import Workspace  # noqa: E402


class TestManifest(unittest.TestCase):
    """record, entry, CLI and provenance."""

    def test_record_upsert_and_entry(self) -> None:
        home = Path(tempfile.mkdtemp())
        manifest.record(home, "annevo", "2.3.3", commit="42c920f")
        manifest.record(home, "gaqet", "1.17.6", env="/h/envs/x")
        manifest.record(home, "annevo", "2.3.3", commit="abc")
        data = json.loads((home / "install_manifest.json").read_text())
        self.assertEqual(set(data), {"annevo", "gaqet"})
        self.assertEqual(manifest.entry(home, "annevo", "2.3.3")["commit"], "abc")
        self.assertIn("installed", manifest.entry(home, "gaqet", "1.17.6"))
        self.assertIsNone(manifest.entry(home, "helixer", "0.3.8"))

    def test_cli_sha256(self) -> None:
        home = Path(tempfile.mkdtemp())
        f = home / "img.sif"
        f.write_text("image")
        res = subprocess.run([sys.executable, "-m", "pnakogenes.manifest", "record", "--home",
                              str(home), "--tool", "helixer", "--version", "0.3.8",
                              "--field", "image=" + str(f), "--sha256-of", str(f)],
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        got = manifest.entry(home, "helixer", "0.3.8")
        self.assertEqual(got["sha256"], utils.file_digest(f))
        self.assertEqual(got["image"], str(f))

    def test_provenance_has_install(self) -> None:
        home = Path(tempfile.mkdtemp())
        manifest.record(home, "fakepred", "1.0", commit="c0ffee")
        ws = Workspace()
        res = ws.run("--run", "fakepred:1.0:demo", env={"PNAKOGENES_HOME": str(home)})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(ws.summary("fakepred.1.0.demo")["install"]["commit"], "c0ffee")


if __name__ == "__main__":
    unittest.main()
