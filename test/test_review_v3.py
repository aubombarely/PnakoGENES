#!/usr/bin/env python3
"""Regression tests for the v0.3.0 final-review findings."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import gaqet, preflight, registry, runner, utils  # noqa: E402
from pnakogenes.log import Logger  # noqa: E402

LUCA = TEST / "fake_luca.h5"
QC = registry.QcSpec(version="1.17.6", runtime="conda", command=["GAQET", "--YAML", "{config}"],
                     plot_command=["p"], image=None, container_args=[],
                     conda_env="/h/envs/pnakogenes_gaqet_v1.17.6", citation="", disk_factor=1.0,
                     check=["GAQET", "-v"])


class TestReviewFixes(unittest.TestCase):
    """Important findings 2, 4, 5, 7 and the re-graded minors."""

    def test_conda_runs_get_no_user_site(self) -> None:          # finding 2
        tmp = Path(tempfile.mkdtemp())
        log = tmp / "x.log"
        cmd = [sys.executable, "-c", "import os;print('NUS=' + os.environ.get('PYTHONNOUSERSITE', ''))"]
        env = {k: v for k, v in os.environ.items() if k != "PYTHONNOUSERSITE"}
        with mock.patch.dict(os.environ, env, clear=True):
            runner.run_logged(cmd, log, tmp, None)
        self.assertIn("NUS=1", log.read_text())

    def test_detenga_needs_interproscan_with_databases_file(self) -> None:   # finding 4
        dbs = Path(tempfile.mkdtemp()) / "gaqet_databases.yaml"
        dbs.write_text("INTERPROSCAN:\n")
        settings = {"Analysis": ["DETENGA"], "DETENGA_db": "rexdb-plant"}
        with self.assertRaisesRegex(utils.ValidationError, "INTERPROSCAN.*gaqet_databases.yaml"):
            gaqet.validate_settings(settings, dbs)
        gaqet.validate_settings(settings)          # salvia-style: InterProScan already on PATH

    def test_interproscan_put_first_inside_the_env(self) -> None:   # finding 5
        cmd = gaqet.command(QC, Path("/c.yaml"), "x", "apptainer", (), ipr_dir="/ipr")
        i = cmd.index('PATH="$0:$PATH"; exec "$@"') - 2   # after the env-bin-first wrapper
        self.assertEqual(cmd[i:i + 4], ["sh", "-c", 'PATH="$0:$PATH"; exec "$@"', "/ipr"])
        self.assertLess(cmd.index("-p"), i)
        self.assertEqual(cmd[i + 4], "GAQET")

    def test_missing_env_check_names_installer(self) -> None:   # finding 7
        home = Path(tempfile.mkdtemp())
        spec = registry.QcSpec(**{**QC.__dict__, "conda_env": str(home / "envs" / "pnakogenes_gaqet_v1.17.6")})
        with mock.patch.dict(os.environ, {"PNAKOGENES_HOME": str(home)}):
            with self.assertRaisesRegex(utils.ValidationError, "pnakogenes_install.sh --gaqet 1.17.6"):
                preflight.run_checks([("gaqet 1.17.6", spec)], "apptainer", [], Logger())

    def test_prothomology_mapping_is_a_validation_error(self) -> None:   # minor 5 (re-graded)
        settings = {"Analysis": ["PROTHOMOLOGY"], "PROTHOMOLOGY_tags": {"SWISSPROT": "/x.dmnd"}}
        with self.assertRaisesRegex(utils.ValidationError, "PROTHOMOLOGY_tags.*list"):
            gaqet.validate_settings(settings)

    def test_home_resolves_symlinks(self) -> None:   # minor 1 (re-graded)
        real = Path(tempfile.mkdtemp()).resolve()
        link = Path(tempfile.mkdtemp()) / "link"
        link.symlink_to(real)
        with mock.patch.dict(os.environ, {"PNAKOGENES_HOME": str(link)}):
            self.assertEqual(registry.pnakogenes_home(), real)


if __name__ == "__main__":
    unittest.main()
