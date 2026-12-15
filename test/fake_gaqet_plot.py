#!/usr/bin/env python3
"""Stand-in for GAQET_PLOT: writes 'rows=<n>' to the figure path.

Exits 5 when FAKEPLOT_FAIL=1; exits 1 on a FAILED cell, like GAQET 1.17.6.
"""

import argparse
import os
from pathlib import Path


def main() -> None:
    """Count the data rows of -i and write them to -o."""
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", type=Path, required=True)
    ap.add_argument("-o", type=Path, required=True)
    args = ap.parse_args()
    if os.environ.get("FAKEPLOT_FAIL") == "1":
        raise SystemExit(5)
    text = args.i.read_text()
    if "\tFAILED" in text:      # GAQET 1.17.6: TypeError in calculate_weighted_score
        print("TypeError: can't multiply sequence by non-int of type 'float'")
        raise SystemExit(1)
    rows = len(text.splitlines()) - 1
    args.o.write_text(f"rows={rows}\n")


if __name__ == "__main__":
    main()
