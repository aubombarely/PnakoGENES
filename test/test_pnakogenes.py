#!/usr/bin/env python3
"""Tests for PnakoGENES (stdlib unittest; no GPU or containers needed).

Run from the repo root:  python3 -m unittest discover -s test -v
"""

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

from pnakogenes import checks, registry, runner  # noqa: E402

GENOME = TEST / "test_pnakogenes.fasta"
GENOME_SOFT = TEST / "test_pnakogenes_softmasked.fasta"
TEST_REG = TEST / "registry_test.yaml"
SCRIPT = ROOT / "scripts" / "PnakoGENES.py"


def run_cli(*args: str) -> subprocess.CompletedProcess:
    """Run the CLI with the test registry."""
    cmd = [sys.executable, str(SCRIPT), "--registry", str(TEST_REG),
           "--disable_co2_tracking", *args]
    return subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ))


class TestRegistry(unittest.TestCase):
    """Loading and resolving registries."""

    def test_salvia_registry_parses(self) -> None:
        reg = registry.load_registry(ROOT / "registry" / "salvia.yaml")
        self.assertEqual(set(reg), {"helixer", "tiberius", "annevo"})
        spec, model = registry.resolve(reg, "Tiberius", "v2.0.9", "vertebrates")
        self.assertEqual(model.params["model_cfg"], "vertebrates")
        self.assertEqual(spec.output_format, "gff3")

    def test_yaml_anchor_inherits(self) -> None:
        reg = registry.load_registry(ROOT / "registry" / "salvia.yaml")
        old = reg["helixer"]["0.3.4"]
        self.assertIn("0.3.4", old.image)
        self.assertEqual(set(old.models), set(reg["helixer"]["0.3.8"].models))

    def test_unknown_choices_list_alternatives(self) -> None:
        reg = registry.load_registry(TEST_REG)
        for args, hint in ((("nope", "1.0", "demo"), "fakepred"),
                           (("fakepred", "9", "demo"), "1.0"),
                           (("fakepred", "1.0", "nope"), "demo")):
            with self.assertRaisesRegex(registry.RegistryError, hint):
                registry.resolve(reg, *args)

    def test_invalid_runtime_rejected(self) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
            fh.write("tools:\n  x:\n    '1':\n      runtime: docker\n"
                     "      command: [a]\n      models: {m: {}}\n")
        with self.assertRaisesRegex(registry.RegistryError, "runtime"):
            registry.load_registry(Path(fh.name))


class TestRunner(unittest.TestCase):
    """Naming and command templates."""

    def test_output_name(self) -> None:
        reg = registry.load_registry(ROOT / "registry" / "salvia.yaml")
        spec, model = registry.resolve(reg, "helixer", "0.3.8", "vertebrate")
        name = runner.output_name(Path("/x/Bubo_bubo_B46v1_genome.fasta"), spec, model)
        self.assertEqual(name, "Bubo_bubo_B46v1_genome.helixer.0.3.8.vertebrate.gff3")

    def test_undefined_placeholder(self) -> None:
        with self.assertRaisesRegex(KeyError, "missing_one"):
            runner.fill_template(["--x", "{missing_one}"], {"genome": "g"})

    def test_container_wrap(self) -> None:
        reg = registry.load_registry(ROOT / "registry" / "salvia.yaml")
        spec, _ = registry.resolve(reg, "tiberius", "2.0.9", "vertebrates")
        cmd = runner.wrap_runtime(spec, ["tool"], "singularity")
        self.assertEqual(cmd[:3], ["singularity", "run", "--nv"])
        self.assertEqual(cmd[-2:], [spec.image, "tool"])


class TestChecks(unittest.TestCase):
    """Genome scanning and soft-masking."""

    def test_scan_and_softmask(self) -> None:
        plain, soft = checks.scan_genome(GENOME), checks.scan_genome(GENOME_SOFT)
        self.assertEqual(plain.seqids, frozenset({"chr1", "chr2", "chr3"}))
        self.assertEqual(plain.softmask_frac, 0.0)
        self.assertAlmostEqual(soft.softmask_frac, 0.3, places=2)
        self.assertIsNotNone(checks.softmask_problem(plain, True))
        self.assertIsNone(checks.softmask_problem(soft, True))
        self.assertIsNone(checks.softmask_problem(plain, False))


class TestEndToEnd(unittest.TestCase):
    """Full CLI runs with the fake predictor."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())

    def _run(self, model: str, genome: Path = GENOME, *extra: str) -> subprocess.CompletedProcess:
        return run_cli("--genome", str(genome), "--tool", "fakepred", "--tool_version", "1.0",
                       "--model", model, "--gpu", "none", "--output", str(self.tmp), *extra)

    def test_run_writes_gff3_and_summary(self) -> None:
        res = self._run("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = self.tmp / "results" / "test_pnakogenes.fakepred.1.0.demo.gff3"
        self.assertTrue(out.exists())
        summary = json.loads(
            (self.tmp / "results" / "test_pnakogenes.fakepred.1.0.demo.run_summary.json").read_text())
        self.assertEqual(summary["result"]["status"], "ok")
        self.assertEqual(summary["result"]["feature_counts"]["gene"], 3)
        self.assertEqual(summary["model"], "demo")
        self.assertEqual(len(summary["genome_sha256"]), 64)
        logs = list((self.tmp / "logs").glob("Run_PnakoGENES.test_pnakogenes.*.log"))
        self.assertEqual(len(logs), 1)

    def test_checkpoint_skips_second_run(self) -> None:
        self._run("demo")
        res = self._run("demo")
        self.assertIn("[checkpoint]", res.stderr)

    def test_softmask_model_refuses_unmasked(self) -> None:
        self.assertNotEqual(self._run("demo_soft").returncode, 0)
        self.assertEqual(self._run("demo_soft", GENOME_SOFT).returncode, 0)

    def test_failed_tool_reports_failure(self) -> None:
        res = self._run("broken")
        self.assertEqual(res.returncode, 1)
        summary = json.loads(
            (self.tmp / "results" / "test_pnakogenes.fakepred.1.0.broken.run_summary.json").read_text())
        self.assertEqual(summary["result"]["status"], "failed")
        self.assertEqual(summary["result"]["exit_code"], 3)

    def test_dry_run_executes_nothing(self) -> None:
        res = self._run("demo", GENOME, "--dry_run")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Dry run", res.stderr)
        self.assertFalse((self.tmp / "results" / "test_pnakogenes.fakepred.1.0.demo.gff3").exists())

    def test_list(self) -> None:
        res = run_cli("--list")
        self.assertIn("fakepred", res.stdout)
        self.assertIn("demo_soft", res.stdout)


if __name__ == "__main__":
    unittest.main()
