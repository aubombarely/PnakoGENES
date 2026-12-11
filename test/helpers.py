"""Shared helpers for the end-to-end tests (CLI subprocess with fake tools)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
GENOME = TEST / "test_pnakogenes.fasta"
TEST_REG = TEST / "registry_test.yaml"
SCRIPT = ROOT / "scripts" / "PnakoGENES.py"
STEM = "test_pnakogenes"


class Workspace:
    """A temporary output directory plus a call log for the fake tools."""

    def __init__(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "out"
        self.calls = self.tmp / "calls.txt"

    def run(self, *args: str, env: dict[str, str] | None = None,
            registry: Path = TEST_REG) -> subprocess.CompletedProcess:
        """Run PnakoGENES on the test genome with --gpu none."""
        full_env = dict(os.environ, PNAKOGENES_TEST=str(TEST), FAKE_CALLS=str(self.calls))
        full_env.update(env or {})
        cmd = [sys.executable, str(SCRIPT), "--registry", str(registry),
               "--disable_co2_tracking", "--genome", str(GENOME), "--gpu", "none",
               "--output", str(self.out), *args]
        return subprocess.run(cmd, capture_output=True, text=True, env=full_env)

    def call_lines(self, prefix: str) -> list[str]:
        """Calls of one fake tool so far ('pred', 'agat', 'gaqet')."""
        if not self.calls.exists():
            return []
        return [ln for ln in self.calls.read_text().splitlines() if ln.startswith(prefix)]

    def summary(self, short: str) -> dict:
        """Per-item run summary."""
        return json.loads((self.out / "results" / f"{STEM}.{short}.run_summary.json").read_text())

    def combined(self) -> dict:
        """Combined run summary."""
        return json.loads((self.out / "results" / f"{STEM}.pnakogenes.run_summary.json").read_text())

    def final(self, short: str) -> Path:
        """Final GFF3 of an item."""
        return self.out / "results" / f"{STEM}.{short}.gff3"
