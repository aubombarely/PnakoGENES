#!/usr/bin/env python3
"""Tests for the post-processing step chain and the logged runner."""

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

from pnakogenes import postprocess, registry, runner, utils  # noqa: E402
from pnakogenes.log import Logger  # noqa: E402
from pnakogenes.plan import Item  # noqa: E402

TEST_REG = TEST / "registry_test.yaml"
RAW_TEXT = "##gff-version 3\nchr1\tt\tgene\t1\t9\t.\t+\t.\tID=g1\n"


class TestPostprocess(unittest.TestCase):
    """run_steps from raw to final."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.workdir, self.logs = self.tmp / "workdir", self.tmp / "logs"
        for d in (self.workdir, self.logs, self.tmp / "results"):
            d.mkdir()
        self.raw = self.tmp / "in.raw.gff3"
        self.raw.write_text(RAW_TEXT)
        self.step = registry.load_extras(TEST_REG).steps["fake_agat"]

    def item(self, steps: list) -> Item:
        return Item("prediction", "x.1.m", "g.x.1.m", self.tmp / "results" / "g.x.1.m.gff3",
                    self.raw, None, None, steps)

    def run_steps(self, item: Item) -> dict:
        return postprocess.run_steps(item, self.workdir, self.logs, "singularity",
                                     Logger(), threads=2)

    def test_steps_write_final(self) -> None:
        item = self.item([self.step])
        res = self.run_steps(item)
        self.assertEqual(res["status"], "ran")
        self.assertTrue(item.final.read_text().startswith("# fake_agat"))
        self.assertFalse(utils.partial_path(item.final).exists())
        self.assertTrue((self.logs / "g.x.1.m.fake_agat.fake_agat.agat.log").exists())
        self.assertTrue((self.logs / "g.x.1.m.fake_agat.log").exists())
        self.assertEqual(res["steps"][0]["exit_code"], 0)

    def test_step_failure_leaves_no_final(self) -> None:
        item = self.item([self.step])
        with mock.patch.dict(os.environ, {"FAKEAGAT_FAIL": "1"}):
            res = self.run_steps(item)
        self.assertEqual((res["status"], res["failed_step"]), ("failed", "fake_agat"))
        self.assertFalse(item.final.exists())
        self.assertEqual(self.raw.read_text(), RAW_TEXT)

    def test_no_steps_copies_raw(self) -> None:
        item = self.item([])
        self.assertEqual(self.run_steps(item)["status"], "ran")
        self.assertEqual(item.final.read_text(), RAW_TEXT)


class TestLogTail(unittest.TestCase):
    """tail_lines shows the end of a failed tool's log."""

    def test_tail_lines(self) -> None:
        log = Path(tempfile.mkdtemp()) / "t.log"
        self.assertEqual(utils.tail_lines(log), [])
        log.write_text("".join(f"line {i}\n" for i in range(30)) + "\n\n")
        self.assertEqual(utils.tail_lines(log, 3), ["line 27", "line 28", "line 29"])


class TestRunLogged(unittest.TestCase):
    """CUDA_VISIBLE_DEVICES handling."""

    def run_cuda(self, cuda: str | None) -> str:
        tmp = Path(tempfile.mkdtemp())
        log = tmp / "x.log"
        cmd = [sys.executable, "-c",
               "import os;print('CUDA=' + os.environ.get('CUDA_VISIBLE_DEVICES', 'UNSET'))"]
        env = {k: v for k, v in os.environ.items() if k != "CUDA_VISIBLE_DEVICES"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(runner.run_logged(cmd, log, tmp, cuda), 0)
        return log.read_text()

    def test_containers_ignore_user_site_packages(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        log = tmp / "x.log"
        cmd = [sys.executable, "-c", "import os;print(sorted(k + '=' + v for k, v in "
               "os.environ.items() if k.endswith('ENV_PYTHONNOUSERSITE')))"]
        self.assertEqual(runner.run_logged(cmd, log, tmp, None), 0)
        text = log.read_text()
        self.assertIn("APPTAINERENV_PYTHONNOUSERSITE=1", text)
        self.assertIn("SINGULARITYENV_PYTHONNOUSERSITE=1", text)

    def test_run_logged_cuda(self) -> None:
        self.assertIn("CUDA=\n", self.run_cuda(""))
        self.assertIn("CUDA=UNSET", self.run_cuda(None))
        self.assertIn("CUDA=1\n", self.run_cuda("1"))

    def run_container_cuda(self, cuda: str | None) -> str:
        tmp = Path(tempfile.mkdtemp())
        log = tmp / "x.log"
        cmd = [sys.executable, "-c", "import os;print(sorted(k + '=' + v for k, v in "
               "os.environ.items() if k.endswith('ENV_CUDA_VISIBLE_DEVICES')))"]
        env = {k: v for k, v in os.environ.items() if not k.endswith("CUDA_VISIBLE_DEVICES")}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(runner.run_logged(cmd, log, tmp, cuda), 0)
        return log.read_text()

    def test_gpu_choice_survives_cleanenv(self) -> None:
        """singularity --cleanenv drops CUDA_VISIBLE_DEVICES; the *ENV_ forms reach the container.

        Without them, Tiberius (run with --cleanenv) saw every GPU and used GPU 0 whatever
        --gpu said (P54 pilot, 2026-12-19: OOM on a GPU already used by another run).
        """
        text = self.run_container_cuda("2")
        self.assertIn("SINGULARITYENV_CUDA_VISIBLE_DEVICES=2", text)
        self.assertIn("APPTAINERENV_CUDA_VISIBLE_DEVICES=2", text)
        self.assertIn("[]", self.run_container_cuda(None))


if __name__ == "__main__":
    unittest.main()
