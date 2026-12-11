"""Shared helper for the installer test stubs: log the call to $STUB_CALLS."""

import os
import sys


def log_call(name: str) -> None:
    calls = os.environ.get("STUB_CALLS")
    if calls:
        with open(calls, "a") as fh:
            fh.write(name + " " + " ".join(sys.argv[1:]) + "\n")


def smoke_rc() -> int:
    return int(os.environ.get("STUB_SMOKE_RC", "0"))
