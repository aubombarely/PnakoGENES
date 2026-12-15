#!/usr/bin/env python3
"""End-to-end tests of the GAQET queue, comparison table, plot and dry run."""

from __future__ import annotations

import sys
import json
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import STEM, Workspace  # noqa: E402

DEMO, RAW = "fakepred.1.0.demo", "fakepred_raw.1.0.demo"
GAQET = ("--gaqet_profile", "testprofile", "--taxid", "1")
RUNS = ("--run", "fakepred:1.0:demo", "--run", "fakepred_raw:1.0:demo")


class TestGaqetQueue(unittest.TestCase):
    """GAQET after the predictions."""

    def setUp(self) -> None:
        self.ws = Workspace()
        self.ref = self.ws.tmp / "old.gff3"
        rows = [f"chr{i}\tx\texon\t1\t50\t.\t+\t.\tParent=t{i}" for i in (1, 2, 3)]
        self.ref.write_text("##gff-version 3\n" + "\n".join(rows) + "\n")

    def comparison(self) -> list[list[str]]:
        path = self.ws.out / "results" / f"{STEM}.GAQET.comparison.tsv"
        return [ln.split("\t") for ln in path.read_text().splitlines()]

    def statuses(self) -> list[str]:
        return [i["gaqet"]["status"] for i in self.ws.combined()["items"]]

    def test_full_run_two_items_and_reference(self) -> None:
        res = self.ws.run(*RUNS, "--reference_gff", f"v1={self.ref}", *GAQET)
        self.assertEqual(res.returncode, 0, res.stderr)
        rows = self.comparison()
        self.assertEqual([r[0] for r in rows[1:]], [DEMO, RAW, "reference.v1"])
        self.assertIn("n_microexon_transcripts", rows[0])
        plot = self.ws.out / "results" / f"{STEM}.GAQET_plot.pdf"
        self.assertEqual(plot.read_text().strip(), "rows=3")
        combined = self.ws.combined()
        self.assertTrue(combined["gaqet"]["enabled"])
        self.assertEqual(len(combined["gaqet"]["db_md5"]), 2)
        self.assertTrue((self.ws.out / "results" / f"{STEM}.{DEMO}.GAQET.stats.tsv").exists())
        self.assertEqual(self.statuses(), ["ran", "ran", "ran"])

    def test_gaqet_resume_and_settings_change(self) -> None:
        args = (*RUNS, "--reference_gff", f"v1={self.ref}", *GAQET)
        self.assertEqual(self.ws.run(*args).returncode, 0)
        self.assertEqual(len(self.ws.call_lines("gaqet")), 3)
        self.assertEqual(self.ws.run(*args).returncode, 0)
        self.assertEqual(len(self.ws.call_lines("gaqet")), 3)
        self.assertEqual(self.statuses(), ["skipped"] * 3)
        res = self.ws.run(*args, "--skip_gaqet", "OMARK")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.ws.call_lines("gaqet")), 6)
        self.assertEqual(self.statuses(), ["redone"] * 3)
        reasons = {i["gaqet"]["reason"] for i in self.ws.combined()["items"]}
        self.assertEqual(reasons, {"settings changed"})

    def test_redone_prediction_redoes_assessment(self) -> None:
        self.ws.run("--run", "fakepred:1.0:demo", *GAQET)
        self.ws.run("--run", "fakepred:1.0:demo", "--no_postprocess", *GAQET)
        self.assertEqual(len(self.ws.call_lines("gaqet")), 2)
        self.assertEqual(self.ws.combined()["items"][0]["gaqet"]["reason"], "annotation changed")

    def test_gaqet_failure_keeps_others(self) -> None:
        res = self.ws.run(*RUNS, *GAQET, env={"FAKEGAQET_FAIL": "1"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(self.statuses(), ["failed", "failed"])
        self.assertTrue(self.ws.final(DEMO).exists())
        res = self.ws.run(*RUNS, *GAQET)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.statuses(), ["redone", "redone"])
        reasons = {i["gaqet"]["reason"] for i in self.ws.combined()["items"]}
        self.assertEqual(reasons, {"incomplete"})

    def test_all_failed_no_gaqet(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:broken", *GAQET)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(self.ws.call_lines("gaqet"), [])
        self.assertFalse((self.ws.out / "results" / f"{STEM}.GAQET.comparison.tsv").exists())
        self.assertEqual(self.statuses(), ["not_run"])

    def test_plot_failure_exit1(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET, env={"FAKEPLOT_FAIL": "1"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(self.ws.combined()["gaqet"]["plot_status"], "failed")

    def test_plot_formats(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET, "--plot_format", "pdf,.png")
        self.assertEqual(res.returncode, 0, res.stderr)
        for ext in ("pdf", "png"):
            self.assertTrue((self.ws.out / "results" / f"{STEM}.GAQET_plot.{ext}").exists())

    def test_failed_analysis_does_not_break_the_plot(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET,
                          env={"FAKEGAQET_PSAURON": "FAILED"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.ws.out / "results" / f"{STEM}.GAQET_plot.pdf").exists())
        self.assertRegex(res.stderr, r"PSAURON SCORE.*FAILED")
        table = (self.ws.out / "results" / f"{STEM}.GAQET.comparison.tsv").read_text()
        self.assertIn("\tFAILED", table)          # the record keeps the failure

    def test_failed_analysis_is_redone_next_run(self) -> None:
        self.ws.run("--run", "fakepred:1.0:demo", *GAQET, env={"FAKEGAQET_PSAURON": "FAILED"})
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.ws.call_lines("gaqet ")), 2)
        self.assertIn("GAQET again: an analysis FAILED last time (PSAURON SCORE)", res.stderr)
        table = (self.ws.out / "results" / f"{STEM}.GAQET.comparison.tsv").read_text()
        self.assertNotIn("\tFAILED", table)

    def test_failed_analysis_redone_even_if_marked_done(self) -> None:
        """Runs made by v0.5.1 marked GAQET done although PSAURON FAILED (Salvia, Bubo)."""
        self.ws.run("--run", "fakepred:1.0:demo", *GAQET, env={"FAKEGAQET_PSAURON": "FAILED"})
        fp = self.ws.combined()["gaqet"]["fingerprint"]
        basedir = self.ws.out / "workdir" / "gaqet" / f"{STEM}.fakepred.1.0.demo"
        (basedir / "gaqet.done").write_text(json.dumps({"fingerprint": fp}))
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.ws.call_lines("gaqet ")), 2)
        self.assertIn("GAQET again: an analysis FAILED last time (PSAURON SCORE)", res.stderr)

    def test_no_gaqet(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", *GAQET, "--no_gaqet")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.ws.call_lines("gaqet"), [])
        self.assertFalse(self.ws.combined()["gaqet"]["enabled"])


class TestGaqetValidation(unittest.TestCase):
    """GAQET problems are found before any prediction runs."""

    def setUp(self) -> None:
        self.ws = Workspace()

    def test_flags_without_profile_exit2(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", "--taxid", "1")
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("--gaqet_profile", res.stderr)

    def test_missing_taxid_exit2_before_predicting(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", "--gaqet_profile", "testprofile")
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("--taxid", res.stderr)
        self.assertEqual(self.ws.call_lines("pred"), [])

    def test_unknown_profile_exit2(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", "--gaqet_profile", "nope")
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("testprofile", res.stderr)

    def test_dry_run_multi(self) -> None:
        res = self.ws.run(*RUNS, *GAQET, "--dry_run")
        self.assertEqual(res.returncode, 0, res.stderr)
        for text in (DEMO, RAW, "fingerprint"):
            self.assertIn(text, res.stderr)
        self.assertEqual(self.ws.call_lines("pred"), [])
        self.assertFalse(self.ws.final(DEMO).exists())


if __name__ == "__main__":
    unittest.main()
