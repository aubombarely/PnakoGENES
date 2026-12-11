#!/usr/bin/env python3
"""Fake smoke check: exits 3 printing 'fake check failed' when FAKECHECK_FAIL=1, else 0."""

import os
import sys

if os.environ.get("FAKECHECK_FAIL") == "1":
    print("fake check failed", file=sys.stderr)
    raise SystemExit(3)
print("fake check ok")
