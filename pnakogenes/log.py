"""Logging: run log written to stderr and to logs/Run_PnakoGENES.log at once."""

from __future__ import annotations

import getpass
import os
import platform
import sys
from datetime import datetime
from pathlib import Path

# ── Lovecraft quote banner ───────────────────────────────────────────────────
# Verified against the Wikisource text of "The Other Gods" (written 14 Aug 1921).
QUOTE_LINES = [
    "\"...a man deeply learned in the seven cryptical",
    " books of earth, and familiar with the Pnakotic",
    " Manuscripts of distant and frozen Lomar.\"",
    "          — H.P. Lovecraft, The Other Gods (1921)",
]


def _timestamped(msg: str) -> str:
    """Return msg prefixed with the [HH:MM:SS] stamp."""
    return f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"


def print_quote() -> None:
    """Print the framed Lovecraft quote to stderr (before any log file exists)."""
    width = max(len(line) for line in QUOTE_LINES) + 4
    border = "─" * width
    print(_timestamped(f"┌{border}┐"), file=sys.stderr)
    for line in QUOTE_LINES:
        padding = width - len(line) - 1
        print(_timestamped(f"│ {line}{' ' * padding}│"), file=sys.stderr)
    print(_timestamped(f"└{border}┘"), file=sys.stderr)


# ── Logger ───────────────────────────────────────────────────────────────────
class Logger:
    """Write [HH:MM:SS] lines to stderr and, once opened, to a log file."""

    def __init__(self, log_path: Path | None = None) -> None:
        self._fh = open(log_path, "w") if log_path is not None else None

    def log(self, msg: str) -> None:
        """Log one line."""
        line = _timestamped(msg)
        print(line, file=sys.stderr)
        if self._fh is not None:
            print(line, file=self._fh, flush=True)

    def banner(self, title: str) -> None:
        """Log a boxed section title."""
        bar = "─" * (len(title) + 4)
        self.log(f"┌{bar}┐")
        self.log(f"│  {title}  │")
        self.log(f"└{bar}┘")

    def write_header(self, version: str) -> None:
        """Write the standard run-log header (file only)."""
        if self._fh is None:
            return
        sep = "=" * 62
        self._fh.write(f"{sep}\n  PnakoGENES {version}  —  Run Log\n{sep}\n")
        self._fh.write(f"Date      : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        self._fh.write(f"User      : {getpass.getuser()}\n")
        self._fh.write(f"Server    : {platform.node()}\n")
        self._fh.write(f"OS        : {platform.system()} {platform.release()} "
                       f"({platform.machine()})\n")
        self._fh.write(f"Directory : {os.getcwd()}\n")
        self._fh.write(f"Command   : {' '.join(sys.argv)}\n")
        self._fh.write(f"{sep}\n\n")
        self._fh.flush()

    def close(self) -> None:
        """Close the log file."""
        if self._fh is not None:
            self._fh.close()
            self._fh = None


def open_log(logs_dir: Path, version: str, run_label: str) -> Logger:
    """Open logs/Run_PnakoGENES.<run_label>.log and write the header.

    One log per prediction, so several genomes/tools can share one --output.
    """
    logger = Logger(logs_dir / f"Run_PnakoGENES.{run_label}.log")
    logger.write_header(version)
    return logger
