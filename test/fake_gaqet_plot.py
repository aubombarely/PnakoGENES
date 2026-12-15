#!/usr/bin/env python3
"""Stand-in for GAQET_PLOT: writes 'rows=<n>' to the figure.

1.17.6 style: -i TABLE -o FIGURE; exits 1 on a FAILED cell (TypeError in 1.17.6).
2.x style:    -i TABLE -p PREFIX -f png|jpeg|svg; writes PREFIX_plot.FORMAT and exits 1
              when a column has values for some annotations but not others (2.1.0 stops).
Exits 5 when FAKEPLOT_FAIL=1.
"""

import argparse
import csv
import os
from pathlib import Path


def main() -> None:
    """Count the data rows of -i and write them to the figure."""
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", type=Path, required=True)
    ap.add_argument("-o", type=Path)
    ap.add_argument("-p")
    ap.add_argument("-f", choices=("png", "jpeg", "svg"), default="png")
    args = ap.parse_args()
    if os.environ.get("FAKEPLOT_FAIL") == "1":
        raise SystemExit(5)
    text = args.i.read_text()
    if args.o is not None:
        if "\tFAILED" in text:      # GAQET 1.17.6: TypeError in calculate_weighted_score
            print("TypeError: can't multiply sequence by non-int of type 'float'")
            raise SystemExit(1)
        figure = args.o
    else:
        rows = list(csv.DictReader(text.splitlines(), delimiter="\t"))
        for col in rows[0] if rows else []:
            empty = {(r[col] or "").strip().upper() in ("", "FAILED") for r in rows}
            if len(empty) == 2:
                print(f"ERROR: missing values in '{col}'")
                raise SystemExit(1)
        figure = Path(f"{args.p}_plot.{args.f}")
    figure.write_text(f"rows={len(text.splitlines()) - 1}\n")


if __name__ == "__main__":
    main()
