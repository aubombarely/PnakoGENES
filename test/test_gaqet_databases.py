#!/usr/bin/env python3
"""Tests for the user-filled GAQET databases file (v0.3.0)."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import gaqet, utils  # noqa: E402
from helpers import Workspace  # noqa: E402

TEMPLATE = ROOT / "install" / "gaqet_databases.template.yaml"
LUCA, SPROT = TEST / "fake_luca.h5", TEST / "fake_sprot.dmnd"


class Log:
    def log(self, msg: str) -> None:
        pass


def write(text: str) -> Path:
    path = Path(tempfile.mkdtemp()) / "db.yaml"
    path.write_text(text)
    return path


def resolve(databases: Path | None, config: Path | None = None) -> dict:
    return gaqet.resolve_settings({"Analysis": ["OMARK"], "OMARK_taxid": 1}, config, None,
                                  None, None, None, Log(), databases=databases)


class TestDatabases(unittest.TestCase):
    """Merge, precedence, path-only rule, InterProScan."""

    def test_precedence_with_databases(self) -> None:
        dbs = write(f"OMARK_db: {LUCA}\n")
        self.assertEqual(resolve(dbs)["OMARK_db"], str(LUCA))
        cfg = write("OMARK_db: /other/LUCA.h5\n")
        self.assertEqual(resolve(dbs, cfg)["OMARK_db"], "/other/LUCA.h5")

    def test_template_parses(self) -> None:
        data = yaml.safe_load(TEMPLATE.read_text())
        self.assertEqual(set(data), set(gaqet.DB_KEYS))
        self.assertTrue(all(v in (None, "", []) for v in data.values()))
        self.assertNotIn("OMARK_db", resolve(TEMPLATE))

    def test_name_key_rejected(self) -> None:
        with self.assertRaisesRegex(utils.ValidationError, "BUSCO_lineages"):
            resolve(write("BUSCO_lineages: [x]\n"))

    def test_empty_template_ignored_but_reported(self) -> None:
        home = Path(tempfile.mkdtemp())
        shutil.copy(TEMPLATE, home / "gaqet_databases.yaml")
        ws = Workspace()
        res = ws.run("--run", "fakepred:1.0:demo", "--gaqet_profile", "testprofile_nopaths",
                     "--taxid", "1", env={"PNAKOGENES_HOME": str(home)})
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("OMARK_db", res.stderr)
        self.assertIn(str(home / "gaqet_databases.yaml"), res.stderr)
        self.assertEqual(ws.call_lines("pred"), [])

    def test_interproscan_dropped_and_on_path(self) -> None:
        home = Path(tempfile.mkdtemp())
        ipr = home / "ipr" / "interproscan.sh"
        ipr.parent.mkdir()
        ipr.write_text("#!/bin/sh\n")
        (home / "gaqet_databases.yaml").write_text(f"OMARK_db: {LUCA}\nINTERPROSCAN: {ipr}\n")
        ws = Workspace()
        res = ws.run("--run", "fakepred:1.0:demo", "--gaqet_profile", "testprofile_nopaths",
                     "--taxid", "1", env={"PNAKOGENES_HOME": str(home)})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(ws.call_lines("ipath"), [f"ipath {ipr.parent}"])
        cfgs = list((ws.out / "workdir" / "gaqet").glob("*/gaqet.yaml"))
        self.assertTrue(cfgs)
        self.assertNotIn("INTERPROSCAN", yaml.safe_load(cfgs[0].read_text()))


if __name__ == "__main__":
    unittest.main()
