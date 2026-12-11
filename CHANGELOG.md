# Changelog

## [v0.1.0] — 2026-12-11

### Added
- `scripts/PnakoGENES.py` + `pnakogenes` package: run an ab initio gene predictor
  chosen by `--tool`, `--tool_version`, `--model` and `--gpu`.
- YAML registry (`registry/salvia.yaml`) with Helixer 0.3.8 / 0.3.4, Tiberius 2.0.9
  and ANNEVO 2.3.3 and their models; container, conda and local runtimes.
- Output `<genome>.<tool>.<version>.<model>.gff3` and a provenance
  `run_summary.json` (command, image/model/genome checksums, GPU, counts, resources).
- Pre-flight checks: registry paths, soft-masking vs model, GPU free.
- `--list`, `--check_registry`, `--dry_run`, `--force`, checkpointing, codecarbon.
- Tests with a fake predictor (`test/`), no GPU needed.
