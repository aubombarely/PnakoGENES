#!/usr/bin/env python3
"""Stand-in for GAQET2AHRD.py: writes <prefix>_AHRD.tsv and its summary.

The prefix comes from the *_GAQET.stats.tsv next to --gaqet_log, like the real script.
Appends 'ahrd <prefix> <xmx> <goa>' to $FAKE_CALLS. Exits 1 when FAKEAHRD_FAIL=1.
"""

import argparse
import os
from pathlib import Path


def main() -> None:
    """Write a two-line AHRD table for the GAQET run next to --gaqet_log."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--gaqet_log", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--java_xmx", required=True)
    ap.add_argument("--gene_ontology_result", type=Path, required=True)
    args = ap.parse_args()
    stats = sorted(args.gaqet_log.parent.glob("*_GAQET.stats.tsv"))
    prefix = stats[0].name[:-len("_GAQET.stats.tsv")] if stats else "AHRD"
    if os.environ.get("FAKE_CALLS"):
        with open(os.environ["FAKE_CALLS"], "a") as fh:
            fh.write(f"ahrd {prefix} {args.java_xmx} {args.gene_ontology_result}\n")
    if os.environ.get("FAKEAHRD_FAIL") == "1":
        raise SystemExit(1)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / f"{prefix}_AHRD.tsv").write_text(
        "Protein-Accession\tHuman-Readable-Description\tGene-Ontology-Term\n"
        "t1\tKinase\tGO:0016301\n")
    (args.output / f"{prefix}_AHRD.summary.txt").write_text("1 of 1 with a description\n")


if __name__ == "__main__":
    main()
