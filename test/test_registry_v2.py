#!/usr/bin/env python3
"""Tests for the v0.2.0 registry sections: post-processing, GAQET, profiles."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import registry  # noqa: E402

SALVIA = ROOT / "registry" / "salvia.yaml"
TEST_REG = TEST / "registry_test.yaml"


def temp_registry(text: str) -> Path:
    """Write a registry YAML to a temporary file and return its path."""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        fh.write(text)
    return Path(fh.name)


MINIMAL_TOOL = ("tools:\n  x:\n    '1':\n      runtime: local\n      command: [a]\n"
                "      models: {m: {}}\n")


class TestExtras(unittest.TestCase):
    """load_extras and its helpers."""

    def test_salvia_extras_parse(self) -> None:
        extras = registry.load_extras(SALVIA)
        self.assertEqual(extras.postprocess_default, ["agat_gxf2gxf"])
        self.assertIn("1.17.6", extras.gaqet)
        prof = extras.profiles["embryophyta"]
        self.assertEqual(prof["Analysis"],
                         ["AGAT", "BUSCO", "PSAURON", "DETENGA", "OMARK", "PROTHOMOLOGY"])
        self.assertEqual(len(prof["PROTHOMOLOGY_tags"]), 1)
        self.assertIn("SWISSPROT", prof["PROTHOMOLOGY_tags"][0])

    def test_steps_default_and_override(self) -> None:
        reg = registry.load_registry(TEST_REG)
        extras = registry.load_extras(TEST_REG)
        default = registry.steps_for(reg["fakepred"]["1.0"], extras)
        self.assertEqual([s.name for s in default], ["fake_agat"])
        self.assertEqual(registry.steps_for(reg["fakepred_raw"]["1.0"], extras), [])

    def test_unknown_step_rejected(self) -> None:
        path = temp_registry(MINIMAL_TOOL.replace("models:", "postprocess: [nope]\n      models:"))
        with self.assertRaisesRegex(registry.RegistryError, "nope"):
            registry.load_extras(path)

    def test_latest_gaqet(self) -> None:
        qc = ("qc:\n  gaqet:\n"
              "    '1.9.0': {runtime: local, command: [g], plot_command: [p]}\n"
              "    '1.17.6': {runtime: local, command: [g], plot_command: [p]}\n")
        extras = registry.load_extras(temp_registry(MINIMAL_TOOL + qc))
        self.assertEqual(registry.latest_gaqet(extras, None).version, "1.17.6")
        with self.assertRaisesRegex(registry.RegistryError, "1.17.6"):
            registry.latest_gaqet(extras, "2.0")

    def test_tool_dir_normalised(self) -> None:
        text = MINIMAL_TOOL.replace("runtime: local", "runtime: local\n      tool_dir: $PNK_HOME/sw")
        with mock.patch.dict(os.environ, {"PNK_HOME": "/home/u/"}):
            reg = registry.load_registry(temp_registry(text))
        self.assertEqual(reg["x"]["1"].tool_dir, "/home/u/sw")

    def test_disk_factor_parsed(self) -> None:
        reg = registry.load_registry(SALVIA)
        self.assertEqual(reg["helixer"]["0.3.8"].disk_factor, 3.0)
        self.assertEqual(reg["tiberius"]["2.0.9"].disk_factor, 1.0)

    def test_list_shows_extras(self) -> None:
        res = subprocess.run([sys.executable, str(ROOT / "scripts" / "PnakoGENES.py"),
                              "--registry", str(TEST_REG), "--list"],
                             capture_output=True, text=True, env=dict(os.environ))
        self.assertIn("fake_agat", res.stdout)
        self.assertIn("gaqet 1.0", res.stdout)
        self.assertIn("testprofile", res.stdout)


if __name__ == "__main__":
    unittest.main()
