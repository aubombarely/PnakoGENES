#!/usr/bin/env python3
"""End-to-end tests of the prediction queue: several runs, references, resume."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import STEM, Workspace  # noqa: E402

DEMO, RAW = "fakepred.1.0.demo", "fakepred_raw.1.0.demo"


class TestPredictionQueue(unittest.TestCase):
    """Several items in one command."""

    def setUp(self) -> None:
        self.ws = Workspace()

    def test_tool_tmpdir_created_in_workdir_and_removed(self) -> None:
        res = self.ws.run("--run", "faketmp:1.0:demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        tmp = Path(self.ws.call_lines("tmp")[0].split(" ", 1)[1])
        self.assertTrue(tmp.is_relative_to(self.ws.out.resolve() / "workdir" / "tmp"), tmp)
        self.assertFalse(tmp.exists())

    def test_two_runs_one_command(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", "--run", "fakepred_raw:1.0:demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.ws.final(DEMO).read_text().startswith("# fake_agat"))
        self.assertFalse(self.ws.final(RAW).read_text().startswith("# fake_agat"))
        for short in (DEMO, RAW):
            micro = self.ws.summary(short)["microexons"]
            self.assertEqual((micro["n_transcripts"], micro["n_microexon_transcripts"]), (3, 1))
        combined = self.ws.combined()
        self.assertEqual([i["short"] for i in combined["items"]], [DEMO, RAW])

    def test_crash_then_resume(self) -> None:
        self.assertEqual(self.ws.run("--run", "fakepred_raw:1.0:demo").returncode, 0)
        both = ("--run", "fakepred:1.0:demo", "--run", "fakepred_raw:1.0:demo")
        res = self.ws.run(*both, env={"FAKEPRED_CRASH": "1"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("fakepred: simulated crash on chr2", res.stderr)
        preds = sorted(p.name for p in (self.ws.out / "workdir" / "predictions").iterdir())
        self.assertIn(f"{STEM}.{DEMO}.raw.partial.gff3", preds)
        self.assertNotIn(f"{STEM}.{DEMO}.raw.gff3", preds)
        self.assertEqual(self.ws.summary(DEMO)["predict_status"], "failed")
        self.assertEqual(self.ws.summary(RAW)["predict_status"], "skipped")
        n_calls = len(self.ws.call_lines("pred"))
        res = self.ws.run(*both)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.ws.summary(DEMO)["predict_status"], "redone")
        self.assertEqual(self.ws.summary(RAW)["predict_status"], "skipped")
        self.assertEqual(len(self.ws.call_lines("pred")), n_calls + 1)

    def test_agat_failure_reruns_only_agat(self) -> None:
        res = self.ws.run("--run", "fakepred:1.0:demo", env={"FAKEAGAT_FAIL": "1"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertFalse(self.ws.final(DEMO).exists())
        self.assertEqual(self.ws.summary(DEMO)["postprocess_status"], "failed")
        res = self.ws.run("--run", "fakepred:1.0:demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        s = self.ws.summary(DEMO)
        self.assertEqual((s["predict_status"], s["postprocess_status"]), ("skipped", "ran"))
        self.assertEqual(len(self.ws.call_lines("pred")), 1)

    def test_postprocess_change_redoes_postprocess_only(self) -> None:
        self.assertEqual(self.ws.run("--run", "fakepred:1.0:demo").returncode, 0)
        res = self.ws.run("--run", "fakepred:1.0:demo", "--no_postprocess")
        self.assertEqual(res.returncode, 0, res.stderr)
        s = self.ws.summary(DEMO)
        self.assertEqual((s["predict_status"], s["postprocess_status"]), ("skipped", "redone"))
        self.assertFalse(self.ws.final(DEMO).read_text().startswith("# fake_agat"))
        self.assertEqual(len(self.ws.call_lines("pred")), 1)

    def test_unchanged_rerun_skips_all(self) -> None:
        self.ws.run("--run", "fakepred:1.0:demo")
        res = self.ws.run("--run", "fakepred:1.0:demo")
        self.assertIn("[checkpoint]", res.stderr)
        s = self.ws.summary(DEMO)
        self.assertEqual((s["predict_status"], s["postprocess_status"]), ("skipped", "skipped"))
        self.assertEqual(len(self.ws.call_lines("agat")), 1)
        self.assertEqual(s["microexons"]["n_microexon_transcripts"], 1)

    def test_force_reruns_everything(self) -> None:
        self.ws.run("--run", "fakepred:1.0:demo")
        res = self.ws.run("--run", "fakepred:1.0:demo", "--force")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.ws.summary(DEMO)["predict_status"], "ran")
        self.assertEqual(len(self.ws.call_lines("pred")), 2)

    def test_two_logs_never_overwrite(self) -> None:
        self.ws.run("--run", "fakepred:1.0:demo")
        self.ws.run("--run", "fakepred:1.0:demo")
        logs = list((self.ws.out / "logs").glob(f"Run_PnakoGENES.{STEM}.*.log"))
        self.assertEqual(len(logs), 2)


class TestReferences(unittest.TestCase):
    """--reference_gff items."""

    def setUp(self) -> None:
        self.ws = Workspace()
        self.ref = self.ws.tmp / "old.gff3"

    def write_ref(self, seqid: str) -> None:
        rows = [f"{seqid}{i}\tx\tgene\t1\t50\t.\t+\t.\tID=g{i}" for i in (1, 2, 3)]
        self.ref.write_text("##gff-version 3\n" + "\n".join(rows) + "\n")

    def test_reference_only(self) -> None:
        self.write_ref("chr")
        res = self.ws.run("--reference_gff", f"v1={self.ref}")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.ws.final("reference.v1").read_text().startswith("# fake_agat"))
        s = self.ws.summary("reference.v1")
        self.assertEqual((s["kind"], s["predict_status"]), ("reference", "n/a"))
        self.assertEqual(len(s["input_sha256"]), 64)

    def test_reference_low_overlap_exit2(self) -> None:
        self.write_ref("scaffold_")
        res = self.ws.run("--reference_gff", f"v1={self.ref}")
        self.assertEqual(res.returncode, 2, res.stderr)
        for text in ("chr1", "scaffold_1", "--min_seqid_overlap 0.0"):
            self.assertIn(text, res.stderr)
        res = self.ws.run("--reference_gff", f"v1={self.ref}", "--min_seqid_overlap", "0.0")
        self.assertEqual(res.returncode, 0, res.stderr)


class TestValidation(unittest.TestCase):
    """Exit code 2 before anything runs."""

    def test_validation_exit_code_2(self) -> None:
        ws = Workspace()
        self.assertEqual(ws.run("--run", "fakepred:1.0:nope").returncode, 2)
        res = ws.run("--run", "fakepred:1.0:demo", "--tool", "fakepred")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(ws.call_lines("pred"), [])

    def test_disk_stop_exit2(self) -> None:
        ws = Workspace()
        reg = ws.tmp / "reg.yaml"
        text = (Path(__file__).resolve().parent / "registry_test.yaml").read_text()
        reg.write_text(text.replace("      output_format: gff3",
                                    "      output_format: gff3\n      disk_factor: 1.0e12", 1))
        res = ws.run("--run", "fakepred:1.0:demo", registry=reg)
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("--skip_disk_check", res.stderr)
        res = ws.run("--run", "fakepred:1.0:demo", "--skip_disk_check", registry=reg)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
