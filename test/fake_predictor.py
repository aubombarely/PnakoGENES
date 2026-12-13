#!/usr/bin/env python3
"""Stand-in for a gene predictor: writes one gene per contig as GFF3.

Used by test/registry_test.yaml so the whole PnakoGENES run can be tested
without a GPU, containers or model files.
- --fail exits 3 without output.
- FAKEPRED_CRASH=1 writes part of the output, then exits 4 (a crash mid-run).
- --tmpdir DIR must exist (as Helixer's --temporary-dir); a file is written there.
- $FAKE_CALLS, if set, gets one line 'pred <model>' per call.
The chr1 transcript has a 5-nt internal exon (a micro-exon).
"""

import argparse
import os
import sys
from pathlib import Path


def gene_lines(sid: str, i: int, model: str) -> list[str]:
    """GFF3 lines for one gene: three exons on chr1, one elsewhere."""
    exons = [(100, 400), (500, 504), (600, 900)] if sid == "chr1" else [(100, 900)]
    lines = [f"{sid}\tfake\tgene\t100\t900\t.\t+\t.\tID=g{i};model={model}",
             f"{sid}\tfake\tmRNA\t100\t900\t.\t+\t.\tID=g{i}.t1;Parent=g{i}"]
    for n, (s, e) in enumerate(exons, 1):
        lines.append(f"{sid}\tfake\texon\t{s}\t{e}\t.\t+\t.\tID=g{i}.t1.e{n};Parent=g{i}.t1")
        lines.append(f"{sid}\tfake\tCDS\t{s}\t{e}\t.\t+\t0\tID=g{i}.t1.c{n};Parent=g{i}.t1")
    return lines


def main() -> None:
    """Parse args and write the fake annotation."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--genome", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--fail", action="store_true")
    ap.add_argument("--tmpdir", type=Path, help="must exist, like Helixer's --temporary-dir")
    args = ap.parse_args()
    if args.tmpdir is not None:
        if not args.tmpdir.is_dir():
            print(f"temporary dir {args.tmpdir} must exist", file=sys.stderr)
            sys.exit(5)
        (args.tmpdir / "tmp_predictions.h5").write_bytes(b"x" * 1000)
        if os.environ.get("FAKE_CALLS"):
            with open(os.environ["FAKE_CALLS"], "a") as fh:
                fh.write(f"tmp {args.tmpdir}\n")
    if os.environ.get("FAKE_CALLS"):
        with open(os.environ["FAKE_CALLS"], "a") as fh:
            fh.write(f"pred {args.model}\n")
    if args.fail:
        raise SystemExit(3)
    ids = [ln[1:].split()[0] for ln in open(args.genome) if ln.startswith(">")]
    lines = ["##gff-version 3"] + [ln for i, sid in enumerate(ids, 1)
                                   for ln in gene_lines(sid, i, args.model)]
    if os.environ.get("FAKEPRED_CRASH") == "1":
        args.out.write_text("\n".join(lines[:2]) + "\n")
        print("fakepred: simulated crash on chr2", file=sys.stderr)
        raise SystemExit(4)
    args.out.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
