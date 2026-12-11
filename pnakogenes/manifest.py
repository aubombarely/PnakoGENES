"""install_manifest.json: what pnakogenes_install.sh installed, when, with which checksums.

Written by the installer through `python3 -m pnakogenes.manifest record ...`; read by the
runner to put each tool's install record in the provenance of every annotation.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

from . import utils

FILE = "install_manifest.json"


def _load(home: Path) -> dict:
    path = home / FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def record(home: Path, tool: str, version: str, **fields: str) -> None:
    """Add or replace the entry for tool/version, stamped with the install time."""
    data = _load(home)
    data.setdefault(tool, {})[version] = {
        **fields, "installed": datetime.now().isoformat(timespec="seconds")}
    home.mkdir(parents=True, exist_ok=True)
    part = home / f"{FILE}.partial"
    part.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    os.replace(part, home / FILE)


def entry(home: Path, tool: str, version: str) -> dict | None:
    """The install record of tool/version, or None."""
    found = _load(home).get(tool, {}).get(version)
    return found if isinstance(found, dict) else None


def main(argv: list[str] | None = None) -> None:
    """CLI for the installer: record --home H --tool T --version V [--field k=v] [--sha256-of P]."""
    ap = argparse.ArgumentParser(prog="python3 -m pnakogenes.manifest")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("--home", type=Path, required=True)
    rec.add_argument("--tool", required=True)
    rec.add_argument("--version", required=True)
    rec.add_argument("--field", action="append", default=[], metavar="KEY=VALUE")
    rec.add_argument("--sha256-of", type=Path, dest="sha256_of")
    args = ap.parse_args(argv)
    fields = dict(f.split("=", 1) for f in args.field)
    if args.sha256_of is not None:
        fields["sha256"] = utils.file_digest(args.sha256_of)
    record(args.home, args.tool, args.version, **fields)


if __name__ == "__main__":
    main()
