#!/usr/bin/env python3
"""PnakoGENES — thin wrapper; the code lives in the pnakogenes package."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pnakogenes.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
