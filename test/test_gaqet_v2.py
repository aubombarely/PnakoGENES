#!/usr/bin/env python3
"""GAQET 2.x: GAQET_PLOT with -p/-f, no PDF, stops on partly missing analyses."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers import ROOT, STEM, Workspace  # noqa: E402

sys.path.insert(0, str(ROOT))
from pnakogenes import registry  # noqa: E402

DEMO, RAW = "fakepred.1.0.demo", "fakepred_raw.1.0.demo"
GAQET = ("--gaqet_profile", "testprofile", "--taxid", "1", "--gaqet_version", "0.9")
RUNS = ("--run", "fakepred:1.0:demo", "--run", "fakepred_raw:1.0:demo")


class TestGaqetPlot2(unittest.TestCase):
    """The 2.x plot command through the whole pipeline."""

    def setUp(self) -> None:
        self.ws = Workspace()

    def plot(self, fmt: str) -> Path:
        return self.ws.out / "results" / f"{STEM}.GAQET_plot.{fmt}"

    def test_plot_written_from_prefix_and_format(self) -> None:
        res = self.ws.run(*RUNS, *GAQET, "--plot_format", "png,svg")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.plot("png").read_text().strip(), "rows=2")
        self.assertTrue(self.plot("svg").exists())

    def test_pdf_falls_back_to_png(self) -> None:
        res = self.ws.run(*RUNS, *GAQET)                 # --plot_format default: pdf
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.plot("png").exists())
        self.assertFalse(self.plot("pdf").exists())
        self.assertIn("GAQET_PLOT 0.9 cannot draw pdf", res.stderr)
        self.assertEqual(self.ws.combined()["gaqet"]["plot_status"], "ok")

    def test_failed_analysis_left_out_for_every_annotation(self) -> None:
        res = self.ws.run(*RUNS, *GAQET, "--plot_format", "png",
                          env={"FAKEGAQET_PSAURON": "FAILED", "FAKEGAQET_PSAURON_ONLY": DEMO})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.plot("png").exists())
        self.assertIn("left out of the plot for every annotation", res.stderr)
        table = (self.ws.out / "results" / f"{STEM}.GAQET.comparison.tsv").read_text()
        self.assertIn("\tFAILED", table)               # the record keeps the failure


class TestRegistry210(unittest.TestCase):
    """GAQET 2.1.0 in the shipped registries."""

    def test_both_registries_have_2_1_0_as_default(self) -> None:
        for name in ("default.yaml", "salvia.yaml"):
            extras = registry.load_extras(ROOT / "registry" / name)
            qc = registry.latest_gaqet(extras, None)
            self.assertEqual(qc.version, "2.1.0", name)
            self.assertEqual(qc.plot_command[-4:], ["-p", "{prefix}", "-f", "{format}"])
            self.assertEqual(qc.plot_formats, ["png", "jpeg", "svg"])
            self.assertTrue(str(qc.conda_env).endswith("pnakogenes_gaqet_v2.1.0"))
            self.assertEqual(registry.latest_gaqet(extras, "1.17.6").plot_formats, None)


class TestBuscoPairs(unittest.TestCase):
    """Profiles run a broad and a clade BUSCO dataset, as usual for plants."""

    def test_profiles_have_broad_and_clade_lineages(self) -> None:
        expected = {"embryophyta": ["viridiplantae_odb12", "embryophyta_odb12"],
                    "aves": ["vertebrata_odb12", "aves_odb12"]}
        for name in ("default.yaml", "salvia.yaml"):
            profiles = registry.load_extras(ROOT / "registry" / name).profiles
            for profile, lineages in expected.items():
                self.assertEqual(profiles[profile]["BUSCO_lineages"], lineages, f"{name} {profile}")


if __name__ == "__main__":
    unittest.main()
