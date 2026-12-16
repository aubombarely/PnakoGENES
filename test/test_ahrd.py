#!/usr/bin/env python3
"""AHRD functional annotation from GAQET's SwissProt/TrEMBL searches (--ahrd)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import ROOT, STEM, Workspace  # noqa: E402

sys.path.insert(0, str(ROOT))
from pnakogenes import registry  # noqa: E402

DEMO = "fakepred.1.0.demo"
RUN = ("--run", "fakepred:1.0:demo")


class AhrdCase(unittest.TestCase):
    """A workspace with SwissProt/TrEMBL databases, their FASTAs and the GO GAF."""

    def setUp(self) -> None:
        self.ws = Workspace()
        self.db = self.ws.tmp / "db"
        self.db.mkdir()
        for name in ("sprot", "trembl"):
            (self.db / f"{name}.dmnd").write_text("dmnd")
            (self.db / f"{name}.fasta").write_text(">sp|P1|X Kinase OS=x\nMK\n")
        (self.db / "goa_uniprot_all.gaf").write_text("!gaf-version: 2.2\n")
        self.config = self.write_config()

    def write_config(self, **extra: object) -> Path:
        tags = [{"SWISSPROT": str(self.db / "sprot.dmnd")},
                {"TREMBL": str(self.db / "trembl.dmnd")}]
        path = self.ws.tmp / "gaqet_config.yaml"
        path.write_text(yaml.safe_dump({"PROTHOMOLOGY_tags": tags, **extra}))
        return path

    def run_ahrd(self, *extra: str, env: dict | None = None):
        return self.ws.run(*RUN, "--gaqet_profile", "testprofile", "--taxid", "1",
                           "--gaqet_config", str(self.config), "--ahrd", *extra, env=env)

    def item(self) -> dict:
        return self.ws.combined()["items"][0]


class TestAhrdRun(AhrdCase):
    """Runs after GAQET, resumes, and is redone with GAQET."""

    def test_runs_after_gaqet(self) -> None:
        res = self.run_ahrd()
        self.assertEqual(res.returncode, 0, res.stderr)
        results = self.ws.out / "results"
        self.assertIn("Kinase", (results / f"{STEM}.{DEMO}.AHRD.tsv").read_text())
        self.assertTrue((results / f"{STEM}.{DEMO}.AHRD.summary.txt").exists())
        self.assertEqual(self.item()["ahrd"]["status"], "ran")
        self.assertEqual(self.ws.combined()["ahrd"]["version"], "1.0")
        self.assertEqual(self.ws.call_lines("ahrd"),
                         [f"ahrd {DEMO} 16g {self.db / 'goa_uniprot_all.gaf'}"])

    def test_resume_skips(self) -> None:
        self.assertEqual(self.run_ahrd().returncode, 0)
        res = self.run_ahrd()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.ws.call_lines("ahrd")), 1)
        self.assertEqual(self.item()["ahrd"]["status"], "skipped")
        self.assertTrue((self.ws.out / "results" / f"{STEM}.{DEMO}.AHRD.tsv").exists())

    def test_redone_when_gaqet_redone(self) -> None:
        self.assertEqual(self.run_ahrd().returncode, 0)
        res = self.run_ahrd("--skip_gaqet", "OMARK")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self.ws.call_lines("ahrd")), 2)
        self.assertEqual(self.item()["ahrd"]["status"], "redone")

    def test_xmx_and_goa_gaf_options(self) -> None:
        gaf = self.ws.tmp / "elsewhere.gaf"
        gaf.write_text("!gaf-version: 2.2\n")
        (self.db / "goa_uniprot_all.gaf").unlink()
        self.config = self.write_config(GOA_GAF=str(gaf))
        res = self.run_ahrd("--ahrd_xmx", "64g")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.ws.call_lines("ahrd"), [f"ahrd {DEMO} 64g {gaf}"])
        cfg = self.ws.out / "workdir" / "gaqet" / f"{STEM}.{DEMO}" / "gaqet.yaml"
        self.assertNotIn("GOA_GAF", cfg.read_text())       # not a GAQET key

    def test_failure_keeps_gaqet_results(self) -> None:
        res = self.run_ahrd(env={"FAKEAHRD_FAIL": "1"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(self.item()["ahrd"]["status"], "failed")
        self.assertEqual(self.item()["gaqet"]["status"], "ran")
        res = self.run_ahrd()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.item()["ahrd"]["status"], "redone")
        self.assertEqual(self.item()["ahrd"]["reason"], "incomplete")

    def test_off_without_flag(self) -> None:
        res = self.ws.run(*RUN, "--gaqet_profile", "testprofile", "--taxid", "1",
                          "--gaqet_config", str(self.config))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.item()["ahrd"]["status"], "off")
        self.assertEqual(self.ws.call_lines("ahrd"), [])


class TestAhrdInputs(AhrdCase):
    """Every input is checked before anything runs (exit 2, nothing predicted)."""

    def assert_refused(self, res, *needles: str) -> None:
        self.assertEqual(res.returncode, 2, res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        self.assertEqual(self.ws.call_lines("pred"), [])

    def test_needs_gaqet(self) -> None:
        res = self.ws.run(*RUN, "--no_gaqet", "--ahrd")
        self.assert_refused(res, "--ahrd needs GAQET")

    def test_needs_trembl(self) -> None:
        tags = [{"SWISSPROT": str(self.db / "sprot.dmnd")}]
        self.config.write_text(yaml.safe_dump({"PROTHOMOLOGY_tags": tags}))
        self.assert_refused(self.run_ahrd(), "TREMBL")

    def test_needs_prothomology(self) -> None:
        self.assert_refused(self.run_ahrd("--skip_gaqet", "PROTHOMOLOGY"), "PROTHOMOLOGY")

    def test_needs_database_fasta(self) -> None:
        (self.db / "trembl.fasta").unlink()
        self.assert_refused(self.run_ahrd(), str(self.db / "trembl.fasta"))

    def test_needs_go_gaf(self) -> None:
        (self.db / "goa_uniprot_all.gaf").unlink()
        self.assert_refused(self.run_ahrd(), "goa_uniprot_all.gaf", "GOA_GAF")


class TestAhrdRegistry(unittest.TestCase):
    """AHRD in the shipped registries and --check_tools."""

    def test_registries_pin_ahrd_and_gaqet2ahrd(self) -> None:
        for name in ("default.yaml", "salvia.yaml"):
            spec = registry.latest_ahrd(registry.load_extras(ROOT / "registry" / name), None)
            self.assertEqual(spec.version, "3.3.3", name)
            text = " ".join(spec.command)
            self.assertIn("GAQET2AHRD.py", text)
            for placeholder in ("{gaqet_log}", "{outdir}", "{java_xmx}", "{goa_gaf}"):
                self.assertIn(placeholder, spec.command, name)
            self.assertTrue(str(spec.conda_env).endswith("pnakogenes_ahrd_v3.3.3"), name)

    def test_check_tools_knows_ahrd(self) -> None:
        ws = Workspace()
        res = ws.run("--check_tools", "ahrd:1.0")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("ahrd 1.0", res.stdout)


if __name__ == "__main__":
    unittest.main()
