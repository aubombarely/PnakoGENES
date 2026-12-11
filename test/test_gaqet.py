#!/usr/bin/env python3
"""Tests for GAQET settings, fingerprint, completion marker and table merge."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TEST = Path(__file__).resolve().parent
sys.path.insert(0, str(TEST.parent))

from pnakogenes import gaqet, utils  # noqa: E402

LUCA, SPROT = TEST / "fake_luca.h5", TEST / "fake_sprot.dmnd"


class RecordingLogger:
    """Collects log lines."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def log(self, msg: str) -> None:
        self.lines.append(msg)


def profile(**kw: object) -> dict:
    """A complete settings dict for every analysis, with overrides."""
    base = {"Analysis": list(gaqet.ANALYSES), "BUSCO_lineages": ["a_odb12"],
            "DETENGA_db": "rexdb-plant", "OMARK_db": str(LUCA), "OMARK_taxid": 1,
            "PROTHOMOLOGY_tags": [{"SWISSPROT": str(SPROT)}], "Intron_Threshold": 100}
    return base | kw


def write_config(text: str) -> Path:
    path = Path(tempfile.mkdtemp()) / "g.yaml"
    path.write_text(text)
    return path


class TestSettings(unittest.TestCase):
    """resolve_settings and validate_settings."""

    def resolve(self, prof: dict | None = None, config: Path | None = None, **flags: str) -> dict:
        args = {"taxid": None, "busco_lineages": None, "detenga_db": None, "skip": None} | flags
        self.logger = RecordingLogger()
        return gaqet.resolve_settings(prof, config, logger=self.logger, **args)

    def test_precedence(self) -> None:
        cfg = write_config("BUSCO_lineages: [b]\n")
        prof = profile(BUSCO_lineages=["a"])
        self.assertEqual(self.resolve(prof, cfg, busco_lineages="c,d")["BUSCO_lineages"], ["c", "d"])
        self.assertEqual(self.resolve(prof, cfg)["BUSCO_lineages"], ["b"])
        self.assertEqual(self.resolve(prof)["BUSCO_lineages"], ["a"])
        self.assertEqual(self.resolve(prof, taxid="30461")["OMARK_taxid"], 30461)

    def test_config_per_run_keys_dropped(self) -> None:
        cfg = write_config("Assembly: /x.fa\nAnnotation: /y.gff3\nID: z\nDETENGA_db: rexdb-metazoa\n")
        out = self.resolve(profile(), cfg)
        for key in ("Assembly", "Annotation", "ID"):
            self.assertNotIn(key, out)
        self.assertEqual(out["DETENGA_db"], "rexdb-metazoa")
        self.assertTrue(any("Assembly" in ln for ln in self.logger.lines))

    def test_skip_case_insensitive_and_unknown(self) -> None:
        out = self.resolve(profile(), skip="omark,PROTHOMOLOGY")
        self.assertEqual(out["Analysis"], ["AGAT", "BUSCO", "PSAURON", "DETENGA"])
        with self.assertRaisesRegex(utils.ValidationError, "PSAURON"):
            self.resolve(profile(), skip="BLAST")

    def test_complete_settings_validate(self) -> None:
        gaqet.validate_settings(profile())

    def test_missing_key_names_flag(self) -> None:
        settings = profile()
        del settings["OMARK_taxid"]
        with self.assertRaisesRegex(utils.ValidationError, "--taxid"):
            gaqet.validate_settings(settings)

    def test_missing_key_ignored_when_analysis_skipped(self) -> None:
        settings = profile(Analysis=["AGAT", "BUSCO"])
        del settings["OMARK_taxid"]
        gaqet.validate_settings(settings)

    def test_empty_analysis(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "Analysis"):
            gaqet.validate_settings(profile(Analysis=[]))

    def test_missing_db_path(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "/nope/LUCA.h5"):
            gaqet.validate_settings(profile(OMARK_db="/nope/LUCA.h5"))


class TestFingerprintAndMarker(unittest.TestCase):
    """fingerprint, is_done/mark_done, find_stats, db_checksums."""

    def test_fingerprint_stable_and_sensitive(self) -> None:
        a = profile()
        b = dict(reversed(list(a.items())))
        self.assertEqual(gaqet.fingerprint(a, "1.0"), gaqet.fingerprint(b, "1.0"))
        self.assertNotEqual(gaqet.fingerprint(a, "1.0"),
                            gaqet.fingerprint(profile(Analysis=["AGAT"]), "1.0"))
        self.assertNotEqual(gaqet.fingerprint(a, "1.0"), gaqet.fingerprint(a, "1.1"))

    def test_done_marker(self) -> None:
        d = Path(tempfile.mkdtemp())
        self.assertFalse(gaqet.is_done(d, "abc"))
        gaqet.mark_done(d, "abc")
        self.assertTrue(gaqet.is_done(d, "abc"))
        self.assertFalse(gaqet.is_done(d, "xyz"))

    def test_find_stats(self) -> None:
        d = Path(tempfile.mkdtemp())
        self.assertIsNone(gaqet.find_stats(d, "a.b"))
        (d / "other_GAQET.stats.tsv").write_text("x")
        self.assertEqual(gaqet.find_stats(d, "a.b").name, "other_GAQET.stats.tsv")
        (d / "a.b_GAQET.stats.tsv").write_text("x")
        self.assertEqual(gaqet.find_stats(d, "a.b").name, "a.b_GAQET.stats.tsv")

    def test_write_config(self) -> None:
        d = Path(tempfile.mkdtemp())
        path = gaqet.write_config("x.1.m", profile(), Path("/g.fa"), Path("/a.gff3"), d, 24)
        import yaml
        cfg = yaml.safe_load(path.read_text())
        self.assertEqual((cfg["ID"], cfg["Assembly"], cfg["Annotation"], cfg["Threads"]),
                         ("x.1.m", "/g.fa", "/a.gff3", 24))
        self.assertEqual(cfg["Basedir"], str(d))
        self.assertEqual(cfg["BUSCO_lineages"], ["a_odb12"])

    def test_db_checksum_cache(self) -> None:
        cache = Path(tempfile.mkdtemp()) / "db.json"
        real = utils.file_digest
        with mock.patch.object(gaqet.utils, "file_digest", side_effect=real) as spy:
            first = gaqet.db_checksums(profile(), cache)
            gaqet.db_checksums(profile(), cache)
        self.assertEqual(spy.call_count, 2)
        self.assertEqual(set(first), {str(LUCA), str(SPROT)})


class TestMerge(unittest.TestCase):
    """merge_tables."""

    def test_merge_overwrites_species_and_adds_columns(self) -> None:
        d = Path(tempfile.mkdtemp())
        a, b = d / "a.tsv", d / "b.tsv"
        a.write_text("Species\tAnnotation\tBUSCO_C\nGAQETname\t/a\t95.0\n")
        b.write_text("Species\tAnnotation\tBUSCO_C\tExtra\nGAQETname\t/b\t90.0\tq\n")
        extra = {"n_transcripts": 3, "n_microexon_transcripts": 1, "pct_microexon_transcripts": 33.3}
        out, plot_in = d / "cmp.tsv", d / "plot.tsv"
        n = gaqet.merge_tables([("fakepred.1.0.demo", a, extra), ("reference.v1", b, extra)],
                               out, plot_in)
        self.assertEqual(n, 2)
        rows = [ln.split("\t") for ln in out.read_text().splitlines()]
        self.assertEqual(rows[0], ["Species", "Annotation", "BUSCO_C", "Extra", "n_transcripts",
                                   "n_microexon_transcripts", "pct_microexon_transcripts"])
        self.assertEqual([r[0] for r in rows[1:]], ["fakepred.1.0.demo", "reference.v1"])
        self.assertEqual(rows[1][3], "")
        self.assertNotIn("n_microexon_transcripts", plot_in.read_text())
        self.assertIn("reference.v1", plot_in.read_text())


if __name__ == "__main__":
    unittest.main()
