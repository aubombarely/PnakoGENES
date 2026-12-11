#!/usr/bin/env python3
"""Tests for micro-exon statistics, seqID overlap and the disk-space estimate."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pnakogenes import checks  # noqa: E402


def gff(lines: list[tuple[str, int, int, str]]) -> Path:
    """Write (type, start, end, attributes) rows on chr1 as a GFF3 file."""
    path = Path(tempfile.mkdtemp()) / "a.gff3"
    rows = ["##gff-version 3"] + [f"chr1\tt\t{t}\t{s}\t{e}\t.\t+\t.\t{a}"
                                  for t, s, e, a in lines]
    path.write_text("\n".join(rows) + "\n")
    return path


THREE = [("mRNA", 1, 2000, "ID=t1"),
         ("exon", 1, 300, "Parent=t1"), ("exon", 401, 405, "Parent=t1"),
         ("exon", 501, 800, "Parent=t1"),
         ("exon", 1001, 1004, "Parent=t2"), ("exon", 1101, 1400, "Parent=t2"),
         ("exon", 1501, 1800, "Parent=t3")]


class TestMicroexons(unittest.TestCase):
    """Transcripts with a short internal exon."""

    def test_microexon_internal_only(self) -> None:
        stats = checks.microexon_stats(gff(THREE))
        self.assertEqual(stats, checks.MicroexonStats(3, 1, "exon"))
        self.assertAlmostEqual(stats.pct, 100 / 3)

    def test_microexon_threshold(self) -> None:
        self.assertEqual(checks.microexon_stats(gff(THREE), max_len=4).n_microexon_transcripts, 0)

    def test_microexon_multi_parent_and_unsorted(self) -> None:
        rows = [("exon", 501, 800, "Parent=t4,t5"), ("exon", 401, 403, "Parent=t4,t5"),
                ("exon", 1, 300, "Parent=t4,t5")]
        self.assertEqual(checks.microexon_stats(gff(rows)), checks.MicroexonStats(2, 2, "exon"))

    def test_microexon_cds_fallback(self) -> None:
        rows = [("CDS", 1, 300, "Parent=t1"), ("CDS", 401, 402, "Parent=t1"),
                ("CDS", 501, 800, "Parent=t1")]
        self.assertEqual(checks.microexon_stats(gff(rows)), checks.MicroexonStats(1, 1, "CDS"))

    def test_microexon_empty(self) -> None:
        stats = checks.microexon_stats(gff([("gene", 1, 10, "ID=g")]))
        self.assertEqual(stats, checks.MicroexonStats(0, 0, "none"))
        self.assertEqual(stats.pct, 0.0)


class TestOverlapAndDisk(unittest.TestCase):
    """SeqID overlap fraction and disk verdict."""

    def test_seqid_overlap(self) -> None:
        self.assertEqual(checks.seqid_overlap({"chr1", "x"}, frozenset({"chr1", "chr2"})), 0.5)
        self.assertEqual(checks.seqid_overlap(set(), frozenset({"chr1"})), 0.0)

    def test_disk_verdict(self) -> None:
        self.assertEqual(checks.disk_verdict(100, 99), "stop")
        self.assertEqual(checks.disk_verdict(100, 110), "warn")
        self.assertEqual(checks.disk_verdict(100, 121), "ok")
        self.assertEqual(checks.estimate_disk_bytes(1000, [3.0, 1.0, 2.0]), 6000)


if __name__ == "__main__":
    unittest.main()
