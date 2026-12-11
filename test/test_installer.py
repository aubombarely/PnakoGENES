#!/usr/bin/env python3
"""Tests for scripts/pnakogenes_install.sh against stub conda/apptainer/git/curl (v0.3.0)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
INSTALLER = ROOT / "scripts" / "pnakogenes_install.sh"
RECIPES = ROOT / "install" / "recipes.sh"
STUBS = TEST / "stubs"


class Install:
    """One installer home (with a space in its path) and its stub call log."""

    def __init__(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "my tools"
        self.calls = self.tmp / "calls.txt"

    def run(self, *args: str, env: dict | None = None, cwd: Path | None = None,
            home: str | None = None) -> subprocess.CompletedProcess:
        full = dict(os.environ) | {"PATH": f"{STUBS}{os.pathsep}{os.environ['PATH']}",
                                   "PNAKOGENES_HOME": home or str(self.home),
                                   "STUB_CALLS": str(self.calls)} | (env or {})
        return subprocess.run(["bash", str(INSTALLER), *args], capture_output=True, text=True,
                              env=full, cwd=cwd or self.tmp)

    def call_lines(self, prefix: str) -> list[str]:
        if not self.calls.exists():
            return []
        return [ln for ln in self.calls.read_text().splitlines() if ln.startswith(prefix)]


class TestInstaller(unittest.TestCase):
    """Installs, skips, forces, fails and never overwrites the user's file."""

    def test_unknown_version(self) -> None:
        inst = Install()
        res = inst.run("--annevo", "9.9")
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("annevo:2.3.3", res.stderr)
        self.assertEqual(inst.call_lines("conda create"), [])

    def test_install_then_skip(self) -> None:
        inst = Install()
        res = inst.run("--annevo", "2.3.3", "--gaqet", "1.17.6")
        self.assertEqual(res.returncode, 0, res.stderr)
        for env in ("annevo_v2.3.3", "gaqet_v1.17.6", "agat_v1.7.0"):
            self.assertTrue((inst.home / "envs" / f"pnakogenes_{env}").is_dir(), env)
        data = json.loads((inst.home / "install_manifest.json").read_text())
        self.assertEqual(set(data), {"annevo", "gaqet", "agat"})
        self.assertTrue((inst.home / "gaqet_databases.yaml").exists())
        self.assertTrue((inst.home / "models" / "annevo" / "2.3.3" / "ANNEVO_Magnoliopsida.pt").exists())
        n_create = len(inst.call_lines("conda create"))
        res = inst.run("--annevo", "2.3.3", "--gaqet", "1.17.6")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(inst.call_lines("conda create")), n_create)
        self.assertRegex(res.stderr, r"annevo\s+2\.3\.3\s+skipped")

    def test_containers_and_weights(self) -> None:
        inst = Install()
        res = inst.run("--helixer", "0.3.8", "--tiberius", "2.0.9",
                       "--helixer_models", "land_plant", "--tiberius_models", "angiosperms")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((inst.home / "images" / "helixer_v0.3.8.sif").exists())
        self.assertTrue((inst.home / "models" / "helixer" / "land_plant"
                         / "land_plant_v0.3_a_0080.h5").exists())
        self.assertTrue((inst.home / "models" / "tiberius" / "2.0.9" / "angiosperms").is_dir())
        self.assertFalse(list((inst.home / "models" / "tiberius" / "2.0.9").glob("*.tar.gz")))
        pulls = inst.call_lines("apptainer pull")
        self.assertTrue(any("helixer-docker:helixer_v0.3.8_cuda_12.2.2-cudnn8" in p for p in pulls))
        self.assertTrue(any("gaiusaugustus/tiberius:2.0.9" in p for p in pulls))

    def test_force_reinstalls(self) -> None:
        inst = Install()
        inst.run("--gaqet", "1.17.6")
        n = len(inst.call_lines("conda create"))
        res = inst.run("--gaqet", "1.17.6", "--force")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertGreater(len(inst.call_lines("conda create")), n)

    def test_smoke_failure(self) -> None:
        inst = Install()
        res = inst.run("--gaqet", "1.17.6", env={"STUB_SMOKE_RC": "1"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertRegex(res.stderr, r"gaqet\s+1\.17\.6\s+failed")

    def test_template_not_overwritten(self) -> None:
        inst = Install()
        inst.home.mkdir(parents=True)
        (inst.home / "gaqet_databases.yaml").write_text("OMARK_db: /mine/LUCA.h5\n")
        inst.run("--gaqet", "1.17.6")
        self.assertEqual((inst.home / "gaqet_databases.yaml").read_text(),
                         "OMARK_db: /mine/LUCA.h5\n")

    def test_partial_image_redone(self) -> None:
        inst = Install()
        (inst.home / "images").mkdir(parents=True)
        (inst.home / "images" / "helixer_v0.3.8.sif.partial").write_text("half")
        res = inst.run("--helixer", "0.3.8", "--helixer_models", "fungi")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((inst.home / "images" / "helixer_v0.3.8.sif").exists())
        self.assertFalse((inst.home / "images" / "helixer_v0.3.8.sif.partial").exists())

    def test_half_made_env_redone(self) -> None:
        inst = Install()
        env = inst.home / "envs" / "pnakogenes_gaqet_v1.17.6"
        env.mkdir(parents=True)                  # interrupted create: no conda-meta
        res = inst.run("--gaqet", "1.17.6", env={"STUB_SMOKE_RC": "0"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(any("pnakogenes_gaqet_v1.17.6" in c for c in inst.call_lines("conda create")))

    def test_recipes_match_default_yaml(self) -> None:
        line = next(ln for ln in RECIPES.read_text().splitlines()
                    if ln.startswith("RECIPE_VERSIONS="))
        recipes = set(re.findall(r"[a-z]+:[0-9.]+", line))
        reg = yaml.safe_load((ROOT / "registry" / "default.yaml").read_text())
        expected = {f"{t}:{v}" for t, vs in reg["tools"].items() for v in vs}
        expected |= {f"gaqet:{v}" for v in reg["qc"]["gaqet"]}
        expected |= {f"agat:{reg['postprocess']['agat_gxf2gxf']['version']}"}
        self.assertEqual(recipes, expected)

    def test_relative_home(self) -> None:
        inst = Install()
        res = inst.run("--gaqet", "1.17.6", home="rel")
        self.assertEqual(res.returncode, 0, res.stderr)
        home = inst.tmp / "rel"
        self.assertTrue((home / "envs" / "pnakogenes_gaqet_v1.17.6").is_dir())
        check = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "PnakoGENES.py"), "--check_tools", "gaqet:1.17.6"],
            capture_output=True, text=True, cwd=ROOT,
            env=dict(os.environ) | {"PATH": f"{STUBS}{os.pathsep}{os.environ['PATH']}",
                                    "PNAKOGENES_HOME": str(home)})
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_dry_run_installs_nothing(self) -> None:
        inst = Install()
        res = inst.run("--annevo", "2.3.3", "--helixer", "0.3.8", "--dry_run")
        self.assertEqual(res.returncode, 0, res.stderr)
        for prefix in ("conda create", "apptainer pull", "git clone"):
            self.assertEqual(inst.call_lines(prefix), [], prefix)

    def test_list(self) -> None:
        res = Install().run("--list")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("annevo:2.3.3", res.stdout)


if __name__ == "__main__":
    unittest.main()
