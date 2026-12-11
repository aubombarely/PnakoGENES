#!/usr/bin/env python3
"""Stand-in for agat_convert_sp_gxf2gxf.pl: copies the GFF3 with a marker line.

Exits 5 when FAKEAGAT_FAIL=1. Appends 'agat <output>' to $FAKE_CALLS if set.
Writes fake_agat.agat.log in its working directory, as AGAT writes its own log.
"""

import argparse
import os
from pathlib import Path


def main() -> None:
    """Copy -g to -o behind a '# fake_agat' line."""
    ap = argparse.ArgumentParser()
    ap.add_argument("-g", type=Path, required=True)
    ap.add_argument("-o", type=Path, required=True)
    args = ap.parse_args()
    if os.environ.get("FAKE_CALLS"):
        with open(os.environ["FAKE_CALLS"], "a") as fh:
            fh.write(f"agat {args.o}\n")
    if os.environ.get("FAKEAGAT_FAIL") == "1":
        raise SystemExit(5)
    Path("fake_agat.agat.log").write_text("fake AGAT log\n")
    args.o.write_text("# fake_agat\n" + args.g.read_text())


if __name__ == "__main__":
    main()
