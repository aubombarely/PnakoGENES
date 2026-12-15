#!/usr/bin/env python3
"""Tests for v0.3.0 registry features: $PNAKOGENES_HOME, envs by path, check commands."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TEST = Path(__file__).resolve().parent
ROOT = TEST.parent
sys.path.insert(0, str(ROOT))
os.environ["PNAKOGENES_TEST"] = str(TEST)

from pnakogenes import registry, runner  # noqa: E402

DEFAULT = ROOT / "registry" / "default.yaml"
TOOL = ("tools:\n  x:\n    '1':\n      runtime: local\n      command: [a]\n"
        "      models: {m: {}}\n")


def temp_registry(text: str) -> Path:
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        fh.write(text)
    return Path(fh.name)


def no_home() -> dict:
    return {k: v for k, v in os.environ.items() if k != "PNAKOGENES_HOME"}


class TestHome(unittest.TestCase):
    """pnakogenes_home and its expansion in registry values."""

    def test_home_default_and_env(self) -> None:
        with mock.patch.dict(os.environ, no_home(), clear=True):
            self.assertEqual(registry.pnakogenes_home(),
                             Path("~/pnakogenes_tools").expanduser())
            reg = registry.load_registry(temp_registry(
                TOOL.replace("runtime: local", "runtime: local\n      tool_dir: $PNAKOGENES_HOME/sw/X")))
            self.assertEqual(reg["x"]["1"].tool_dir, str(registry.pnakogenes_home() / "sw" / "X"))
        with mock.patch.dict(os.environ, {"PNAKOGENES_HOME": "rel/dir/"}):
            self.assertEqual(registry.pnakogenes_home(), Path.cwd() / "rel" / "dir")


class TestRuntime(unittest.TestCase):
    """Conda envs by path and check commands."""

    def spec(self, env: str) -> registry.ToolSpec:
        text = TOOL.replace("runtime: local", f"runtime: conda\n      conda_env: {env}")
        return registry.load_registry(temp_registry(text))["x"]["1"]

    def test_conda_env_by_path(self) -> None:
        cmd = runner.wrap_runtime(self.spec("/h/envs/pnakogenes_annevo_v2.3.3"), ["a"], "apptainer")
        self.assertEqual(cmd[:5], ["conda", "run", "--no-capture-output", "-p",
                                   "/h/envs/pnakogenes_annevo_v2.3.3"])
        self.assertEqual(cmd[-1], "a")
        self.assertEqual(runner.wrap_runtime(self.spec("GAQET"), ["a"], "apptainer")[3:5],
                         ["-n", "GAQET"])

    def test_env_bin_comes_before_user_path(self) -> None:
        """~/.local/bin ahead of the env in PATH ran an old pip psauron (Salvia, 2026-12-15)."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for d in ("local_bin", "env/bin"):
                (tmp / d).mkdir(parents=True)
                tool = tmp / d / "psauron"
                tool.write_text(f"#!/bin/sh\necho {d}\n")
                tool.chmod(0o755)
            cmd = runner.wrap_runtime(self.spec(str(tmp / "env")), ["psauron"], "apptainer")
            inner = cmd[5:]          # what `conda run -p ENV` would execute
            env = {"PATH": f"{tmp / 'local_bin'}:{tmp / 'env/bin'}:/usr/bin:/bin",
                   "CONDA_PREFIX": str(tmp / "env")}
            out = subprocess.run(inner, env=env, capture_output=True, text=True, check=True)
            self.assertEqual(out.stdout.strip(), "env/bin")

    def test_check_field_parsed(self) -> None:
        text = TOOL.replace("runtime: local", "runtime: local\n      check: [python, -c, 'import numba']")
        self.assertEqual(registry.load_registry(temp_registry(text))["x"]["1"].check,
                         ["python", "-c", "import numba"])
        self.assertIsNone(registry.load_registry(temp_registry(TOOL))["x"]["1"].check)


class TestDefaultYaml(unittest.TestCase):
    """The shipped default registry follows the installer layout."""

    def test_default_registry_is_default_yaml(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != registry.ENV_VAR}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(registry.default_registry_path(ROOT), DEFAULT)

    def test_default_yaml_layout(self) -> None:
        with mock.patch.dict(os.environ, {"PNAKOGENES_HOME": "/h"}):
            reg = registry.load_registry(DEFAULT)
            extras = registry.load_extras(DEFAULT)
        self.assertEqual(reg["annevo"]["2.3.3"].conda_env, "/h/envs/pnakogenes_annevo_v2.3.3")
        self.assertEqual(reg["helixer"]["0.3.8"].image, "/h/images/helixer_v0.3.8.sif")
        self.assertEqual(extras.steps["agat_gxf2gxf"].conda_env, "/h/envs/pnakogenes_agat_v1.7.0")
        self.assertEqual(extras.gaqet["1.17.6"].conda_env, "/h/envs/pnakogenes_gaqet_v1.17.6")
        specs = [s for v in reg.values() for s in v.values()]
        for s in specs + list(extras.steps.values()) + list(extras.gaqet.values()):
            self.assertTrue(s.check, s)
            self.assertNotIn("/data", s.container_args)
        for prof in extras.profiles.values():
            self.assertFalse({"OMARK_db", "PROTHOMOLOGY_tags"} & set(prof))


    def test_helixer_batch_size_fits_a_16gb_gpu(self) -> None:
        """Vertebrate/invertebrate subsequences are 2× land_plant's: batch 8 (T4 OOM at 32)."""
        for path in (DEFAULT, ROOT / "registry" / "salvia.yaml"):
            spec = registry.load_registry(path)["helixer"]["0.3.8"]
            for model, batch in (("vertebrate", "8"), ("invertebrate", "8"),
                                 ("land_plant", "32"), ("fungi", "32")):
                values = runner.substitutions(spec, spec.models[model], Path("/g.fa"),
                                              Path("/o.gff3"), "sp", 4)
                cmd = runner.fill_template(spec.command, values)
                self.assertEqual(cmd[cmd.index("--batch-size") + 1], batch, (path.name, model))

    def test_helixer_temporary_dir_is_the_runs_tmpdir(self) -> None:
        """Helixer's temporary .h5 files go to {tmpdir}, not the system /tmp (filled on Salvia)."""
        for path in (DEFAULT, ROOT / "registry" / "salvia.yaml"):
            spec = registry.load_registry(path)["helixer"]["0.3.8"]
            values = runner.substitutions(spec, spec.models["vertebrate"], Path("/g.fa"),
                                          Path("/o.gff3"), "sp", 4, tmpdir=Path("/w/tmp/x"))
            cmd = runner.fill_template(spec.command, values)
            self.assertEqual(cmd[cmd.index("--temporary-dir") + 1], "/w/tmp/x", path.name)

    def test_aves_gaqet_profile(self) -> None:
        """Bird settings: BUSCO vertebrata + aves odb12 and the metazoan REXdb for DeTEnGA."""
        for path in (DEFAULT, ROOT / "registry" / "salvia.yaml"):
            prof = registry.load_extras(path).profiles["aves"]
            self.assertEqual(prof["BUSCO_lineages"], ["vertebrata_odb12", "aves_odb12"], path.name)
            self.assertEqual(prof["DETENGA_db"], "rexdb-metazoa", path.name)
            self.assertIn("OMARK", prof["Analysis"])

    def test_gaqet_takes_lowercase_yaml(self) -> None:
        """GAQET 1.17.6 rejects --YAML (README spelling); it needs --yaml/-i (Salvia, 2026-12-14)."""
        for path in (DEFAULT, ROOT / "registry" / "salvia.yaml"):
            cmd = registry.load_extras(path).gaqet["1.17.6"].command
            self.assertIn("--yaml", cmd, path.name)
            self.assertNotIn("--YAML", cmd, path.name)

    def test_gaqet_check_needs_psauron(self) -> None:
        """GAQET 1.17.6's conda package lacks PSAURON; the smoke test must catch that."""
        for path in (DEFAULT, ROOT / "registry" / "salvia.yaml"):
            check = " ".join(registry.load_extras(path).gaqet["1.17.6"].check)
            self.assertIn("GAQET -v", check, path.name)
            self.assertIn("import psauron", check, path.name)


class TestDigest(unittest.TestCase):
    """Model 'files' can be folders (Tiberius weights)."""

    def test_folder_digest_is_stable_and_content_based(self) -> None:
        from pnakogenes import utils
        d = Path(tempfile.mkdtemp())
        (d / "variables").mkdir()
        (d / "variables" / "v.data").write_bytes(b"abc")
        (d / "saved_model.pb").write_bytes(b"xyz")
        first = utils.path_digest(d, "md5")
        self.assertEqual(first, utils.path_digest(d, "md5"))
        (d / "saved_model.pb").write_bytes(b"xyZ")
        self.assertNotEqual(first, utils.path_digest(d, "md5"))
        f = d / "saved_model.pb"
        self.assertEqual(utils.path_digest(f, "md5"), utils.file_digest(f, "md5"))


if __name__ == "__main__":
    unittest.main()
