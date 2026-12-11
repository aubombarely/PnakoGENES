<p align="center"><img src="assets/PnakoGENES_logo.svg" width="260"/></p>

<p align="center">
<img src="https://img.shields.io/badge/version-v0.1.0-teal"/>
<img src="https://img.shields.io/badge/python-3.10%2B-blue"/>
<img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS-lightgrey"/>
· <a href="CHANGELOG.md">Changelog</a>
</p>

**PnakoGENES** runs a deep-learning *ab initio* gene predictor (Helixer,
Tiberius, ANNEVO, …) on a genome, chosen by **tool, version and model** from a
registry, on the GPU you name, and records everything needed to write the
Methods: exact command, image and model checksums, genome checksum, GPU,
runtime and output feature counts.

*Name:* the **Pnakotic Manuscripts**, Lovecraft's oldest record of lost
knowledge, + **GENES**. The registry is the manuscript: every installed tool,
version and model, written down once and read by every run.

## Overview

| Module | What | Output |
|---|---|---|
| Registry | resolve tool / version / model; check paths | `--list`, `--check_registry` |
| Pre-flight | genome scan, soft-masking check, GPU free? | log |
| Module 1 | run the predictor (container, conda or local) | `results/<genome>.<tool>.<version>.<model>.gff3` |
| Provenance | checksums, versions, counts, resources | `results/<…>.run_summary.json` |

## Requirements

```bash
conda env create -f envs/pnakogenes.yaml
conda activate pnakogenes
```

| Dependency | Version | Why |
|---|---|---|
| Python | ≥ 3.10 | |
| pyyaml | 6.0.3 | read the registry |
| codecarbon | 3.3.2 (optional) | carbon footprint |
| singularity / apptainer | — | container tools (Helixer, Tiberius) |
| conda | — | conda tools (ANNEVO) |
| nvidia-smi | — | GPU checks |

The predictors are **not** installed by this environment: they run from the
images and environments in the registry (on Salvia: `/data/shared_dbs/genemodels`,
set up by `sysadmin/annotation_beglab`).

## Usage

```bash
python3 scripts/PnakoGENES.py --list                 # what is installed
python3 scripts/PnakoGENES.py --check_registry       # do all registry paths exist here?

python3 scripts/PnakoGENES.py \
    --genome Bubo_bubo_B46v1_genome.fasta \
    --tool tiberius --tool_version 2.0.9 --model vertebrates \
    --gpu 1 --output bubo_abinitio/
```

`--tool_version` is used instead of `--version`, which prints PnakoGENES's own
version. Several runs (genomes × tools) can share one `--output`.

## Options

| Option | Default | Description |
|---|---|---|
| `--genome` | — | Genome FASTA (plain text) |
| `--tool` | — | Predictor, e.g. `helixer`, `tiberius`, `annevo` |
| `--tool_version` | — | Version as shown by `--list` (`v` prefix optional) |
| `--model` | — | Model as shown by `--list` |
| `--gpu` | — | GPU index, or `none` |
| `--output` | — | Output directory |
| `--species` | genome stem | Species name (Helixer writes it into the GFF3) |
| `--threads` | 8 | CPU threads for tools that use them (ANNEVO decoding) |
| `--registry` | `$PNAKOGENES_REGISTRY` or `registry/salvia.yaml` | Registry YAML |
| `--container_exe` | `singularity` | Container executable |
| `--list` | | List tools, versions, models and exit |
| `--check_registry` | | Report registry paths missing on this machine and exit |
| `--allow_busy_gpu` | | Run even if the GPU already has load |
| `--skip_softmask_check` | | Allow a soft-masking model on an unmasked genome |
| `--force` | | Rerun even if the output exists |
| `--dry_run` | | Validate, print the command, exit |
| `--disable_co2_tracking` | | Turn off codecarbon |
| `--version` | | PnakoGENES version |

## Output

```
{output}/
├── results/
│   ├── <genome>.<tool>.<version>.<model>.gff3
│   └── <genome>.<tool>.<version>.<model>.run_summary.json
├── workdir/        working directory of the predictor (side files)
└── logs/
    ├── Run_PnakoGENES.<genome>.<tool>.<version>.<model>.log
    ├── <genome>.<tool>.<version>.<model>.tool.log      predictor stdout/stderr
    └── <…>.emissions.csv                               codecarbon
```

## Run log, run summary and carbon footprint

- **Run log** — one per prediction (so runs can share `--output`): header with
  date, user, server, command; then each step.
- **Run summary** (`*.run_summary.json`) — the provenance record: tool, version,
  runtime, image + sha256, conda env, model + parameters + file md5, genome +
  sha256 + soft-masked fraction, GPU (name, driver, memory), threads, the exact
  command, start/end, exit code, feature counts, seqIDs not in the genome,
  citation, wall clock, peak memory and CO₂.
- **Carbon footprint** — codecarbon, on by default when installed.

## Recommended workflow

1. `--list` to pick the tool, version and model for your clade.
2. `--check_registry` once on a new machine or after editing the registry.
3. `--dry_run` to see the exact command.
4. Run inside `screen`; one GPU per run (Salvia: 3 × T4, check `nvidia-smi`).
5. Use `results/*.run_summary.json` for the Methods and for comparisons (GAQET).

Adding a tool, version or model: edit the registry — see [registry/README.md](registry/README.md).

### Quick test (no GPU needed)

```bash
conda activate pnakogenes
python3 test/make_test_data.py
python3 -m unittest discover -s test -v
PNAKOGENES_TEST=$PWD/test python3 scripts/PnakoGENES.py \
    --registry test/registry_test.yaml --genome test/test_pnakogenes.fasta \
    --tool fakepred --tool_version 1.0 --model demo --gpu none --output test_run/
```

## Third-party tools and citations

Citations checked on Crossref (2026-12-11).

| Tool | Citation |
|---|---|
| Helixer | Holst, F., Bolger, A., Kindel, F. et al., 2025. Helixer: ab initio prediction of primary eukaryotic gene models combining deep learning and a hidden Markov model. *Nature Methods*, 23(4), 732–739. [doi:10.1038/s41592-025-02939-1](https://doi.org/10.1038/s41592-025-02939-1) |
| Tiberius | Gabriel, L., Becker, F., Hoff, K.J. and Stanke, M., 2024. Tiberius: end-to-end deep learning with an HMM for gene prediction. *Bioinformatics*, 40(12), btae685. [doi:10.1093/bioinformatics/btae685](https://doi.org/10.1093/bioinformatics/btae685) |
| ANNEVO | Zhang, P., Xu, T., Wang, S., Yang, X. et al., 2026. Highly accurate ab initio gene annotation with ANNEVO. *Nature Methods*, 23(4), 740–748. [doi:10.1038/s41592-026-03036-7](https://doi.org/10.1038/s41592-026-03036-7) |
| codecarbon | https://github.com/mlco2/codecarbon |
