#!/usr/bin/env python3
"""Stand-in for GAQET: reads the YAML and writes one stats row.

Exits 5 when FAKEGAQET_FAIL=1. Appends 'gaqet <label>' to $FAKE_CALLS if set.
The Species column holds 'GAQETname' so tests can check PnakoGENES overwrites it.
"""

import argparse
import os
from pathlib import Path

import yaml


def main() -> None:
    """Write <Basedir>/<label>_GAQET.stats.tsv."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--yaml", "-i", type=Path, required=True)   # as GAQET 1.17.6 / 2.1.0
    ap.add_argument("--species", "-s", required=True)
    args = ap.parse_args()
    if os.environ.get("FAKE_CALLS"):
        with open(os.environ["FAKE_CALLS"], "a") as fh:
            fh.write(f"gaqet {args.species}\n")
            fh.write(f"ipath {os.environ.get('PATH', '').split(os.pathsep)[0]}\n")
    if os.environ.get("FAKEGAQET_FAIL") == "1":
        raise SystemExit(5)
    cfg = yaml.safe_load(args.yaml.read_text())
    out = Path(cfg["Basedir"]) / f"{args.species}_GAQET.stats.tsv"
    psauron = os.environ.get("FAKEGAQET_PSAURON", "0.91")   # 'FAILED' like a broken PSAURON
    only = os.environ.get("FAKEGAQET_PSAURON_ONLY")         # ...for this label only
    if only and only != args.species:
        psauron = "0.91"
    out.write_text("Species\tAnnotation\tBUSCO_C\tPSAURON SCORE\tAnalyses\n"
                   f"GAQETname\t{cfg['Annotation']}\t95.0\t{psauron}\t{','.join(cfg['Analysis'])}\n")


if __name__ == "__main__":
    main()
