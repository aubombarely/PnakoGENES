#!/usr/bin/env python3
"""Tests for turning --run, legacy flags and --reference_gff into items."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import unittest
from pathlib import Path

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import plan, registry, utils  # noqa: E402

TEST_REG = TEST / "registry_test.yaml"
GENOME = TEST / "test_pnakogenes.fasta"


def ns(**kw: object) -> argparse.Namespace:
    """Arguments as the parser would produce them, with v0.2.0 defaults."""
    base = {"run": None, "tool": None, "tool_version": None, "model": None,
            "reference_gff": None, "no_postprocess": False}
    return argparse.Namespace(**(base | kw))


class TestPlan(unittest.TestCase):
    """build_items and its parsers."""

    def setUp(self) -> None:
        self.reg = registry.load_registry(TEST_REG)
        self.extras = registry.load_extras(TEST_REG)
        self.tmp = Path(tempfile.mkdtemp())
        self.results, self.workdir = self.tmp / "results", self.tmp / "workdir"

    def build(self, **kw: object) -> list[plan.Item]:
        return plan.build_items(ns(**kw), self.reg, self.extras, GENOME,
                                self.results, self.workdir)

    def ref_file(self, name: str = "a.gff3") -> Path:
        path = self.tmp / name
        path.write_text("##gff-version 3\n")
        return path

    def test_two_runs_in_order(self) -> None:
        items = self.build(run=["fakepred:1.0:demo", "fakepred:1.0:demo_soft"])
        self.assertEqual([i.short for i in items], ["fakepred.1.0.demo", "fakepred.1.0.demo_soft"])
        self.assertEqual(items[0].raw, self.workdir / "predictions" /
                         "test_pnakogenes.fakepred.1.0.demo.raw.gff3")
        self.assertEqual(items[0].final, self.results / "test_pnakogenes.fakepred.1.0.demo.gff3")
        self.assertEqual(items[0].steps[0].name, "fake_agat")
        self.assertEqual(items[0].kind, "prediction")

    def test_legacy_flags_equal_one_run(self) -> None:
        items = self.build(tool="fakepred", tool_version="1.0", model="demo")
        self.assertEqual([i.short for i in items], ["fakepred.1.0.demo"])

    def test_legacy_and_run_exclusive(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "--run"):
            self.build(run=["fakepred:1.0:demo"], tool="fakepred", tool_version="1.0",
                       model="demo")

    def test_partial_legacy_flags(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "--tool_version"):
            self.build(tool="fakepred")

    def test_reference_item(self) -> None:
        ref = self.ref_file()
        (item,) = self.build(reference_gff=[f"v1={ref}"])
        self.assertEqual((item.kind, item.short), ("reference", "reference.v1"))
        self.assertEqual(item.final, self.results / "test_pnakogenes.reference.v1.gff3")
        self.assertEqual(item.raw, ref.resolve())
        self.assertIsNone(item.spec)

    def test_reference_missing_file(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "not found"):
            self.build(reference_gff=[f"v1={self.tmp / 'nope.gff3'}"])

    def test_reference_gz_rejected(self) -> None:
        ref = self.ref_file("a.gff3.gz")
        with self.assertRaisesRegex(utils.ValidationError, "decompress"):
            self.build(reference_gff=[f"v1={ref}"])

    def test_duplicate_items_rejected(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "twice"):
            self.build(run=["fakepred:1.0:demo", "fakepred:v1.0:demo"])
        ref = self.ref_file()
        with self.assertRaisesRegex(utils.ValidationError, "twice"):
            self.build(reference_gff=[f"v1={ref}", f"v1={ref}"])

    def test_bad_reference_label(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "LABEL=FILE"):
            self.build(reference_gff=[f"bad label={self.ref_file()}"])

    def test_no_items(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "--run"):
            self.build()

    def test_no_postprocess_empties_steps(self) -> None:
        (item,) = self.build(run=["fakepred:1.0:demo"], no_postprocess=True)
        self.assertEqual(item.steps, [])

    def test_bad_run_syntax(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "TOOL:VERSION:MODEL"):
            self.build(run=["fakepred:1.0"])

    def test_unknown_model_is_validation_error(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "demo"):
            self.build(run=["fakepred:1.0:nope"])


class TestPartialHelpers(unittest.TestCase):
    """Atomic output helpers."""

    def test_partial_helpers(self) -> None:
        final = Path(tempfile.mkdtemp()) / "x.gff3"
        part = utils.partial_path(final)
        self.assertEqual(part.name, "x.gff3.partial")
        part.write_text("data")
        utils.promote(final)
        self.assertTrue(final.exists())
        self.assertFalse(part.exists())
        part.write_text("left over")
        self.assertTrue(utils.discard_partial(final))
        self.assertFalse(part.exists())
        self.assertFalse(utils.discard_partial(final))


if __name__ == "__main__":
    unittest.main()
