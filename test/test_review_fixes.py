#!/usr/bin/env python3
"""Regression tests for the final-review findings (v0.2.0)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

TEST = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST))
sys.path.insert(0, str(TEST.parent))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from helpers import STEM, Workspace  # noqa: E402
from pnakogenes import postprocess, registry, utils  # noqa: E402
from pnakogenes.log import Logger  # noqa: E402
from pnakogenes.plan import Item  # noqa: E402

DEMO = "fakepred.1.0.demo"
GAQET = ("--gaqet_profile", "testprofile", "--taxid", "1")


class TestReviewFixes(unittest.TestCase):
    """Findings #1–#5."""

    def setUp(self) -> None:
        self.ws = Workspace()

    def test_annotation_changed_in_earlier_run_redoes_gaqet(self) -> None:  # 1
        self.ws.run("--run", "fakepred:1.0:demo", *GAQET)
        self.ws.run("--run", "fakepred:1.0:demo", "--no_postprocess", "--no_gaqet")
        res = self.ws.run("--run", "fakepred:1.0:demo", "--no_postprocess", *GAQET)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.ws.call_lines("gaqet")), 2)

    def test_missing_results_copy_is_restored(self) -> None:  # 2
        self.ws.run("--run", "fakepred:1.0:demo", *GAQET)
        copy = self.ws.out / "results" / f"{STEM}.{DEMO}.GAQET.stats.tsv"
        copy.unlink()
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(copy.exists())

    def test_bad_inputs_exit2(self) -> None:  # 3
        bad_yaml = self.ws.tmp / "bad.yaml"
        bad_yaml.write_text("Analysis: [AGAT\n")
        list_yaml = self.ws.tmp / "list.yaml"
        list_yaml.write_text("- a\n- b\n")
        for cfg in (bad_yaml, list_yaml):
            res = self.ws.run("--run", "fakepred:1.0:demo", "--gaqet_config", str(cfg),
                              "--taxid", "1")
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertNotIn("Traceback", res.stderr)
        not_fasta = self.ws.tmp / "x.fa"
        not_fasta.write_text("hello\n")
        gz = self.ws.tmp / "x.fa.gz"
        gz.write_bytes(b"\x1f\x8b\x08\x00\xff\xfe\x00\x01")
        for genome in (not_fasta, gz):
            res = self.ws.run("--run", "fakepred:1.0:demo", "--genome", str(genome))
            self.assertEqual(res.returncode, 2, res.stderr)
            self.assertNotIn("Traceback", res.stderr)

    def test_bad_registry_exit2(self) -> None:  # 3
        reg = self.ws.tmp / "reg.yaml"
        reg.write_text("tools: {}\n")
        self.assertEqual(self.ws.run("--run", "a:1:b", registry=reg).returncode, 2)

    def test_reference_edited_in_place_is_redone(self) -> None:  # 4
        ref = self.ws.tmp / "old.gff3"
        ref.write_text("##gff-version 3\nchr1\tx\tgene\t1\t50\t.\t+\t.\tID=g1\n")
        self.ws.run("--reference_gff", f"v1={ref}")
        ref.write_text("##gff-version 3\nchr2\tx\tgene\t1\t50\t.\t+\t.\tID=g2\n")
        res = self.ws.run("--reference_gff", f"v1={ref}")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("chr2", self.ws.final("reference.v1").read_text())
        self.assertIn("input changed", res.stderr)

    def test_leftover_final_partial_never_promoted(self) -> None:  # 5
        tmp = Path(tempfile.mkdtemp())
        for d in ("workdir", "logs", "results"):
            (tmp / d).mkdir()
        raw = tmp / "in.raw.gff3"
        raw.write_text("##gff-version 3\n")
        noop = registry.StepSpec("noop", "0", "local", [sys.executable, "-c", "pass"],
                                 None, [], None, "")
        item = Item("prediction", "x.1.m", "g.x.1.m", tmp / "results" / "g.x.1.m.gff3",
                    raw, None, None, [noop])
        utils.partial_path(item.final).write_text("stale from an interrupted run\n")
        res = postprocess.run_steps(item, tmp / "workdir", tmp / "logs", "singularity", Logger())
        self.assertEqual(res["status"], "failed")
        self.assertFalse(item.final.exists())


if __name__ == "__main__":
    unittest.main()
