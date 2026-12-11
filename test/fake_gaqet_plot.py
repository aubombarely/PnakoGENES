#!/usr/bin/env python3
"""Stand-in for GAQET_PLOT: writes 'rows=<n>' to the figure path.

Exits 5 when FAKEPLOT_FAIL=1.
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
    rows = len(args.i.read_text().splitlines()) - 1
    args.o.write_text(f"rows={rows}\n")


if __name__ == "__main__":
    main()
