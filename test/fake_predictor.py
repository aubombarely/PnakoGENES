#!/usr/bin/env python3
"""Stand-in for a gene predictor: writes one gene per contig as GFF3.

Used by test/registry_test.yaml so the whole PnakoGENES run can be tested
without a GPU, containers or model files. --fail makes it exit with an error.
"""

import argparse
from pathlib import Path


def main() -> None:
    """Parse args and write the fake annotation."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--genome", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--fail", action="store_true")
    args = ap.parse_args()
    if args.fail:
        raise SystemExit(3)
    ids = [ln[1:].split()[0] for ln in open(args.genome) if ln.startswith(">")]
    with open(args.out, "w") as fh:
        fh.write("##gff-version 3\n")
        for i, sid in enumerate(ids, 1):
            fh.write(f"{sid}\tfake\tgene\t100\t900\t.\t+\t.\tID=g{i};model={args.model}\n")
            fh.write(f"{sid}\tfake\tmRNA\t100\t900\t.\t+\t.\tID=g{i}.t1;Parent=g{i}\n")
            fh.write(f"{sid}\tfake\tCDS\t100\t900\t.\t+\t0\tID=g{i}.t1.cds;Parent=g{i}.t1\n")


if __name__ == "__main__":
    main()
