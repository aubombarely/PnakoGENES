# PnakoGENES v0.2.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run several predictors (and existing annotations) on one genome in one command, normalise every GFF3 with AGAT, count micro-exons, assess each with GAQET, and return one comparison table, the GAQET_PLOT figure and a combined provenance summary — resumable after any failure.

**Architecture:** The v0.1.0 single-prediction path becomes one *item* in a queue. `plan.py` turns arguments into items; `pipeline.py` runs the prediction queue (predict → raw, post-process → final, both atomic via `.partial`) and then the GAQET queue (`gaqet.py`, fingerprint marker); `cli.py` only parses, validates (exit 2) and hands over. Everything external (predictors, AGAT, GAQET, GAQET_PLOT) is a registry entry run through the same runtime wrapper.

**Tech Stack:** Python ≥ 3.10, PyYAML 6.0.3, codecarbon 3.3.2 (optional), stdlib `unittest`. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-11-multirun-gaqet-design.md` (read it first; this plan argues from it).

## Global Constraints

- Blueprint (`../../CLAUDE.md`) and Python quality rules apply: package layout, functions ≤ 50 lines, no module-level mutable state, type hints, docstrings, one commit per task.
- Strictly sequential: all predictions first on the one `--gpu`, then GAQET items one after another. Nothing overlaps.
- Exit codes: `0` all items (predictions, post-processing, GAQET, plot) OK · `1` at least one failed, others kept · `2` validation error before anything ran.
- Every validation (registry, files, keys, GPU, soft-masking, disk, seqID overlap, GAQET settings) happens **before** the first item runs.
- Output names: prediction final `results/<genome>.<tool>.<version>.<model>.gff3`; reference final `results/<genome>.reference.<LABEL>.gff3`; raw `workdir/predictions/<label>.raw.gff3`; comparison `results/<genome>.GAQET.comparison.tsv`; plot `results/<genome>.GAQET_plot.<fmt>`; combined summary `results/<genome>.pnakogenes.run_summary.json`; per-item `results/<label>.run_summary.json`; per-item GAQET copy `results/<label>.GAQET.stats.tsv`.
- `short` name of an item = `<tool>.<version>.<model>` or `reference.<LABEL>`; `label` = `<genome_stem>.<short>`. GAQET `ID` and `-s` are both `short`; the merge writes `short` into `Species`.
- Statuses: `ran`, `skipped`, `redone`, `failed` (plus `not_run` when an upstream step failed).
- Defaults: `--gaqet_threads 24`, `--plot_format pdf`, `--microexon_max 6`, `--min_seqid_overlap 0.01`, disk warn margin 20 %.
- GAQET profile `embryophyta` only; SwissProt only. Paths not checked on Salvia stay marked `# VERIFY`.
- Citations go in only after a Crossref/DataCite check (CLAUDE.md "Scientific citations"). GAQET is unpublished: cite the repository URL.
- Version `v0.2.0` in `pnakogenes/__init__.py`, README badge, CHANGELOG, CITATION.cff.
- Tests: `python3 -m unittest discover -s test -v` from the repo root; a single test with `-k <name>`.

## Review Focus

1. **Gzipped reference** (`--reference_gff v1=ann.gff3.gz`): expect a validation error (exit 2) saying to decompress, not an AGAT crash hours later. → Task 3 `test_reference_gz_rejected`.
2. **Same `--run` given twice**, or two references with the same LABEL: expect exit 2 naming the duplicate, never two runs writing one file. → Task 3 `test_duplicate_items_rejected`.
3. **User's existing GAQET YAML as `--gaqet_config`** contains `Assembly`/`Annotation`/`ID`/`Basedir`/`Threads`: these must be dropped with a warning, never used (they would assess the wrong file). → Task 6 `test_config_per_run_keys_dropped`.
4. **Post-processing changed between runs** (`--no_postprocess` added/removed, or registry steps edited): expect the post-processing (only) to be redone from the kept raw file, not a silent skip. → Task 5 `test_postprocess_change_redoes_postprocess_only`.
5. **Every prediction fails**: expect no GAQET or plot attempt, a combined summary still written, exit 1. → Task 7 `test_all_failed_no_gaqet`.

---

### Task 1: Registry extensions (post-processing, GAQET, profiles, disk factors)

**Files:**
- Modify: `pnakogenes/registry.py`, `pnakogenes/cli.py` (`--list`, `--check_registry` only), `registry/salvia.yaml`, `registry/README.md`, `test/registry_test.yaml`
- Create: `test/fake_agat.py`, `test/fake_gaqet.py`, `test/fake_gaqet_plot.py`, `test/fake_luca.h5` (a few bytes), `test/fake_sprot.dmnd` (a few bytes)
- Test: `test/test_registry_v2.py`

**Interfaces:**
- Produces:
  - `ToolSpec` gains `postprocess: list[str] | None = None` (None = use the default) and `disk_factor: float = 1.0`.
  - `@dataclass(frozen=True) class StepSpec: name, version, runtime, command: list[str], image, container_args, conda_env, citation` — one post-processing step. Has the same runtime attributes as `ToolSpec`, so `runner.wrap_runtime` accepts it unchanged.
  - `@dataclass(frozen=True) class QcSpec: version, runtime, command, plot_command, image, container_args, conda_env, citation, disk_factor: float`.
  - `@dataclass(frozen=True) class Extras: steps: dict[str, StepSpec]; postprocess_default: list[str]; gaqet: dict[str, QcSpec]; profiles: dict[str, dict]`.
  - `load_extras(path: Path) -> Extras` — raises `RegistryError` if a tool's or the default's step name is not defined, or a step/qc entry has an invalid runtime (reuse the runtime validation of `_parse_tool`).
  - `steps_for(spec: ToolSpec, extras: Extras) -> list[StepSpec]` (tool override, else default).
  - `latest_gaqet(extras: Extras, version: str | None) -> QcSpec` — the named version, or the highest by numeric tuple; `RegistryError` listing choices.
  - `extra_missing_paths(extras: Extras) -> list[str]` — images, and existing-path values inside profiles (`OMARK_db`, every `PROTHOMOLOGY_tags` path).

- [ ] **Step 1: Write the failing tests** in `test/test_registry_v2.py`:
  - `test_salvia_extras_parse`: `load_extras(salvia.yaml)` → `postprocess_default == ["agat_gxf2gxf"]`, `"1.17.6" in extras.gaqet`, `"embryophyta" in extras.profiles`, profile `Analysis == ["AGAT","BUSCO","PSAURON","DETENGA","OMARK","PROTHOMOLOGY"]`, `PROTHOMOLOGY_tags` has one entry with key `SWISSPROT`.
  - `test_steps_default_and_override`: in `registry_test.yaml` `fakepred` uses the default (`["fake_agat"]`), `fakepred_raw` (new tool with `postprocess: []`) gets `[]`.
  - `test_unknown_step_rejected`: a temp registry whose tool names step `nope` → `RegistryError` matching `nope`.
  - `test_latest_gaqet`: temp registry with versions `1.9.0` and `1.17.6` → `latest_gaqet(x, None).version == "1.17.6"`; `latest_gaqet(x, "2.0")` raises with `1.17.6` in the message.
  - `test_list_shows_extras`: `--list` stdout contains `fake_agat`, `gaqet 1.0` and profile `testprofile`.

- [ ] **Step 2: Run** `python3 -m unittest discover -s test -k registry_v2 -v` → FAIL (`load_extras` undefined).

- [ ] **Step 3: Implement** in `registry.py`. `load_registry` keeps its return type; `_parse_tool` reads `postprocess` and `disk_factor`. YAML layout (top level, beside `tools:`):
  ```yaml
  postprocess:
    agat_gxf2gxf:
      version: "bundled with GAQET 1.17.6"   # VERIFY exact AGAT version on Salvia
      runtime: conda
      conda_env: GAQET                        # VERIFY AGAT is in this env
      command: [agat_convert_sp_gxf2gxf.pl, -g, "{raw}", -o, "{output}"]
      citation: "<filled in Task 8 after a DataCite check>"
  postprocess_default: [agat_gxf2gxf]
  qc:
    gaqet:
      "1.17.6":
        runtime: conda
        conda_env: GAQET
        command: [GAQET, --YAML, "{config}", -s, "{label}"]
        plot_command: [GAQET_PLOT, -i, "{table}", -o, "{figure}"]
        disk_factor: 2.0                      # VERIFY after a real run
        citation: "GAQET, https://github.com/victorgcb1987/GAQET2"
  gaqet_profiles:
    embryophyta: { ...exactly as in the spec "Registry additions"... }
  ```
  `disk_factor` per tool in `salvia.yaml` (all `# VERIFY`): helixer 3.0, tiberius 1.0, annevo 1.0.
  `cli.check_registry` also reports `extra_missing_paths`; `format_listing` gets a second block listing steps, GAQET versions and profiles.
  Test registry: `fake_agat` (local, `[python3, $PNAKOGENES_TEST/fake_agat.py, -g, "{raw}", -o, "{output}"]`), tool `fakepred_raw` (copy of `fakepred` with `postprocess: []`), `qc.gaqet."1.0"` local with the fake scripts (`disk_factor: 0.0`), profile `testprofile: {Analysis: [AGAT, BUSCO, OMARK, PROTHOMOLOGY], BUSCO_lineages: [test_odb12], OMARK_db: $PNAKOGENES_TEST/fake_luca.h5, PROTHOMOLOGY_tags: [{SWISSPROT: $PNAKOGENES_TEST/fake_sprot.dmnd}], Intron_Threshold: 100}`. Expand `$VARS`/`~` in profile string values (reuse `_expand`).
  Fake scripts (all stdlib, each fails with exit 5 when env `FAKE<NAME>_FAIL=1`, and appends one line to the file in env `FAKE_CALLS` if set, e.g. `agat <output>`):
  - `fake_agat.py -g RAW -o OUT`: copies RAW to OUT with a first line `# fake_agat`, writes `fake_agat.agat.log` in its cwd.
  - `fake_gaqet.py --YAML CFG -s LABEL`: reads CFG (PyYAML), writes `<Basedir>/<LABEL>_GAQET.stats.tsv` with header `Species\tAnnotation\tBUSCO_C\tAnalyses` and one row `GAQETname\t<Annotation>\t95.0\t<comma-joined Analysis>`.
  - `fake_gaqet_plot.py -i TSV -o FIG`: writes FIG containing `rows=<n data rows>`.
  `registry/README.md`: document the four new top-level keys, `{raw}`/`{config}`/`{label}`/`{table}`/`{figure}` placeholders and `disk_factor`.

- [ ] **Step 4: Run** `python3 -m unittest discover -s test -v` → all PASS (old 14 included).

- [ ] **Step 5: Commit** `git add -A pnakogenes registry test && git commit -m "Registry: post-processing steps, GAQET entries, profiles, disk factors"`

---

### Task 2: Annotation and resource checks

**Files:**
- Modify: `pnakogenes/checks.py`
- Test: `test/test_checks_v2.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class MicroexonStats: n_transcripts: int; n_microexon_transcripts: int; feature_used: str` (`"exon"` or `"CDS"`, or `"none"`); property `pct -> float` (0.0 when no transcripts).
  - `microexon_stats(path: Path, max_len: int = 6) -> MicroexonStats`.
  - `seqid_overlap(gff_seqids: set[str], genome_seqids: frozenset[str]) -> float` — fraction of the GFF's seqIDs present in the genome (0.0 for an empty set).
  - `estimate_disk_bytes(genome_bytes: int, factors: list[float]) -> int` = `int(genome_bytes * sum(factors))`.
  - `disk_verdict(needed: int, free: int, margin: float = 0.2) -> str` → `"stop"` if `free < needed`, `"warn"` if `free < needed * (1 + margin)`, else `"ok"`.

- [ ] **Step 1: Write the failing tests** (write small GFF3 strings to a temp dir):
  - `test_microexon_internal_only`: transcript `t1` exons of length 300, **5**, 300 (counted); `t2` exons 4, 300 (first exon short → not counted); `t3` single exon → `MicroexonStats(3, 1, "exon")`, `pct == 100/3`.
  - `test_microexon_threshold`: same file with `max_len=4` → `n_microexon_transcripts == 0`.
  - `test_microexon_multi_parent_and_unsorted`: exon lines out of coordinate order and one exon with `Parent=t4,t5` → both transcripts counted correctly.
  - `test_microexon_cds_fallback`: file with CDS but no exon → `feature_used == "CDS"`.
  - `test_seqid_overlap`: `{"chr1","x"}` vs `{"chr1","chr2"}` → 0.5; empty → 0.0.
  - `test_disk_verdict`: `(100, 99) → stop`, `(100, 110) → warn`, `(100, 121) → ok`; `estimate_disk_bytes(1000, [3.0, 1.0, 2.0]) == 6000`.

- [ ] **Step 2: Run** `-k checks_v2` → FAIL.

- [ ] **Step 3: Implement** in `checks.py`. Micro-exon: collect `(start, end)` of `exon` features per Parent ID (split `Parent=` on `,`); if none, use `CDS`. Sort each transcript's segments by start; internal = all but first and last; counted if any internal has `end - start + 1 <= max_len`.

- [ ] **Step 4: Run** full suite → PASS.

- [ ] **Step 5: Commit** `"Checks: micro-exon stats, seqID overlap, disk estimate"`

---

### Task 3: Plan — items from arguments

**Files:**
- Create: `pnakogenes/plan.py`
- Modify: `pnakogenes/utils.py` (validation error + atomic helpers)
- Test: `test/test_plan.py`

**Interfaces:**
- Consumes: `registry.resolve`, `registry.steps_for`, `Extras`, `StepSpec` (Task 1); `runner.output_name`, `runner.genome_stem`.
- Produces:
  - `utils.ValidationError(Exception)` — anything raising it before the first item runs ends in exit 2 (caught in `cli.main`).
  - `utils.partial_path(final: Path) -> Path` (`final` + `.partial`), `utils.promote(final: Path) -> None` (atomic `os.replace` of the partial onto final), `utils.discard_partial(final: Path) -> bool` (delete a leftover partial; True if one existed).
  - `@dataclass class Item: kind: str ("prediction"|"reference"); short: str; label: str; final: Path; raw: Path; spec: ToolSpec | None; model: ModelSpec | None; steps: list[StepSpec]`. For a reference, `raw` is the user's file (resolved) and `spec`/`model` are None.
  - `parse_run(text: str) -> tuple[str, str, str]` — split `TOOL:VERSION:MODEL` on `:` (exactly three non-empty parts) else `ValidationError`.
  - `parse_reference(text: str) -> tuple[str, Path]` — `LABEL=FILE`; LABEL matches `[A-Za-z0-9_.-]+`.
  - `build_items(args, reg, extras, genome: Path, results: Path, workdir: Path) -> list[Item]` — `--run`s in order, then legacy flags as one run, then references in order.

- [ ] **Step 1: Write the failing tests** (use the test registry; `args` built with `cli.build_parser().parse_args([...])` — parser flags arrive in Task 5, so build an `argparse.Namespace` with `run`, `tool`, `tool_version`, `model`, `reference_gff`, `no_postprocess` directly):
  - `test_two_runs_in_order`: `run=["fakepred:1.0:demo","fakepred:1.0:demo_soft"]` → shorts `["fakepred.1.0.demo","fakepred.1.0.demo_soft"]`, `items[0].raw == workdir/"predictions"/"test_pnakogenes.fakepred.1.0.demo.raw.gff3"`, `items[0].steps[0].name == "fake_agat"`.
  - `test_legacy_flags_equal_one_run`: tool/tool_version/model set, no `run` → one item, same short.
  - `test_legacy_and_run_exclusive`: both given → `ValidationError` matching `--run`.
  - `test_partial_legacy_flags`: only `--tool` → `ValidationError` naming `--tool_version`.
  - `test_reference_item`: `reference_gff=["v1=<tmp>/a.gff3"]` → kind `reference`, short `reference.v1`, final `results/test_pnakogenes.reference.v1.gff3`, raw is the given file.
  - `test_reference_gz_rejected` (Review Focus 1): `v1=a.gff3.gz` → `ValidationError` matching `decompress`.
  - `test_duplicate_items_rejected` (Review Focus 2): same run twice → `ValidationError` matching `twice`; two references `v1=` → same.
  - `test_no_items`: nothing given → `ValidationError` matching `--run`.
  - `test_no_postprocess_empties_steps`: `no_postprocess=True` → `steps == []`.
  - `test_bad_run_syntax`: `"fakepred:1.0"` → `ValidationError` matching `TOOL:VERSION:MODEL`.
  - `test_partial_helpers`: create `x.gff3.partial`, `promote` → `x.gff3` exists, partial gone; `discard_partial` on a fresh partial → True and gone; on none → False.

- [ ] **Step 2: Run** `-k plan` → FAIL.
- [ ] **Step 3: Implement** `plan.py` and the `utils` helpers. Missing reference file → `ValidationError` (`--reference_gff v1 not found: <path>`). `RegistryError` from `resolve` is re-raised as `ValidationError`.
- [ ] **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `"Plan: items from --run, legacy flags and --reference_gff"`

---

### Task 4: Runner and post-processing steps

**Files:**
- Modify: `pnakogenes/runner.py`
- Create: `pnakogenes/postprocess.py`
- Test: `test/test_postprocess.py`

**Interfaces:**
- Consumes: `StepSpec` (Task 1), `Item`, `utils.partial_path/promote/discard_partial` (Task 3).
- Produces:
  - `runner.run_logged(cmd: list[str], log: Path, cwd: Path, cuda: str | None) -> int` — `cuda=None` leaves `CUDA_VISIBLE_DEVICES` untouched, `""` sets it empty, `"0"` sets it. `run_predictor` becomes a thin call to it (`cuda=None if gpu is None else str(gpu)`).
  - `postprocess.run_steps(item: Item, workdir: Path, logs: Path, container_exe: str, logger: Logger) -> dict` — runs `item.steps` in order from `item.raw` to `partial_path(item.final)`, intermediate outputs `workdir/postprocess/<label>/step<i>.<name>.gff3`, `cwd` = `workdir/postprocess/<label>/`, each step's console to `logs/<label>.<name>.log`, then copies any `*.log` the tool wrote in its cwd to `logs/<label>.<name>.<original name>`. On success `promote(item.final)`. With no steps, copies raw to the partial and promotes. Returns `{"status": "ran"|"failed", "steps": [{"name","version","command","exit_code"}], "failed_step": str|None}`.

- [ ] **Step 1: Write the failing tests** (fake_agat from Task 1; `Item` built by hand):
  - `test_steps_write_final`: one `fake_agat` step → final exists, first line `# fake_agat`, no `.partial` left, `logs/<label>.fake_agat.fake_agat.agat.log` exists, status `ran`.
  - `test_step_failure_leaves_no_final`: env `FAKEAGAT_FAIL=1` → status `failed`, `failed_step == "fake_agat"`, final absent, raw untouched.
  - `test_no_steps_copies_raw`: `steps=[]` → final byte-identical to raw.
  - `test_run_logged_cuda`: command `[python3, -c, "import os;print(os.environ.get('CUDA_VISIBLE_DEVICES','UNSET'))"]` with `cuda=""` → log contains an empty value line, with `None` → `UNSET` (when unset in the test env).

- [ ] **Step 2: Run** `-k postprocess` → FAIL.
- [ ] **Step 3: Implement.** Placeholders for steps: `{raw}` (step input), `{output}` (step output), `{threads}`; fill with `runner.fill_template`, wrap with `runner.wrap_runtime`.
- [ ] **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `"Post-processing: atomic step chain (AGAT) with per-step logs"`

---

### Task 5: Prediction queue with resume, references and CLI wiring

**Files:**
- Create: `pnakogenes/pipeline.py`
- Modify: `pnakogenes/cli.py`, `test/fake_predictor.py`, `test/test_pnakogenes.py` (log-name test only)
- Test: `test/test_pipeline.py`

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces:
  - `@dataclass class Context: args; genome: Path; info: checks.GenomeInfo; results: Path; workdir: Path; logs: Path; gpu: int | None; extras: Extras; logger: Logger`.
  - `pipeline.predict_item(item: Item, ctx: Context) -> dict` → per-item record with keys `short`, `label`, `kind`, `final`, `predict_status`, `postprocess_status`, `annotation_changed: bool`, `microexons` (`n_transcripts`, `n_microexon_transcripts`, `pct`, `max_len`, `feature_used`), `feature_counts_raw`, `feature_counts_final`, `provenance`; also writes `results/<label>.run_summary.json` (same content as v0.1.0 plus the new keys).
  - `pipeline.prediction_queue(items: list[Item], ctx: Context) -> list[dict]`.
  - New CLI flags: `--run` (append), `--reference_gff LABEL=FILE` (append), `--no_postprocess`, `--microexon_max` (6), `--min_seqid_overlap` (0.01), `--skip_disk_check`. (GAQET flags come in Task 7.)
  - `cli.main` catches `utils.ValidationError` → `ERROR: <msg>` on stderr, exit 2. Existing `sys.exit("ERROR: …")` validation calls in `prepare_run`/`preflight` raise `ValidationError` instead.
  - Run log: `logs/Run_PnakoGENES.<genome_stem>.<YYYYmmdd-HHMMSS>.log` (one per invocation, so a resume never overwrites the log of the run that failed). Tool console logs stay per item.

**Resume rules (from the spec, exact):**
- `--force`: delete the item's final, raw (predictions only) and any partials; everything reruns.
- Final exists and recorded `postprocess` step names in its `run_summary.json` equal the current ones → `predict_status = postprocess_status = "skipped"`, log `[checkpoint]`, provenance recomputed from files (spec call 5).
- Final exists but step names differ (or the per-item summary is missing) → keep raw, rerun post-processing only (`postprocess_status = "redone"`, reason logged). If raw is gone too, treat as below.
- Prediction raw: `discard_partial(raw)` True → `predict_status = "redone"` (reason "incomplete previous run"); raw exists → `"skipped"`; else run the tool writing to `partial_path(raw)`, `promote` on exit 0 + non-empty → `"ran"`, otherwise `"failed"` and `postprocess_status = "not_run"`.
- Foreign seqIDs in a prediction stay a warning (v0.1.0 behaviour).
- References: no predict step (`predict_status = "n/a"`); before anything runs, `seqid_overlap(ref seqids, genome seqids) < --min_seqid_overlap` → `ValidationError` showing the first 3 IDs of each and naming `--min_seqid_overlap 0.0`.
- `annotation_changed` = post-processing ran or was redone in this invocation.
- Preflight (all before the first item): registry paths for every prediction item's model and steps; soft-masking per model; GPU once; reference overlap; disk check — `needed = estimate_disk_bytes(genome size, [spec.disk_factor for predictions whose final does not exist or --force])` (GAQET factors added in Task 7); `stop` → `ValidationError` with both numbers in GB and `--skip_disk_check`; `warn` → log warning. Free space from `shutil.disk_usage(output)`.

- [ ] **Step 1: Extend `fake_predictor.py`:** each contig gets gene/mRNA plus exons; on `chr1` the mRNA has three exons `100–400`, `500–504` (5 nt), `600–900`; on others one exon `100–900`. Env `FAKEPRED_CRASH=1` → write the first two lines of output then exit 4. Append `pred <model>` to `$FAKE_CALLS` when set.

- [ ] **Step 2: Write the failing tests** in `test/test_pipeline.py` (CLI subprocess like `run_cli` in `test_pnakogenes.py`; `--gpu none`, `--no_gaqet` once Task 7 exists — until then no GAQET flags exist, so omit):
  - `test_two_runs_one_command`: `--run fakepred:1.0:demo --run fakepred_raw:1.0:demo` → exit 0, both finals exist, `fakepred` final starts with `# fake_agat`, `fakepred_raw` final does not; both per-item summaries have `microexons.n_microexon_transcripts == 1`, `n_transcripts == 3`.
  - `test_crash_then_resume` (spec test): first run `fakepred_raw:1.0:demo` alone (succeeds). Then run `--run fakepred:1.0:demo --run fakepred_raw:1.0:demo` with `FAKEPRED_CRASH=1` → exit 1, for `fakepred` only `….raw.gff3.partial` exists in `workdir/predictions` and `predict_status == "failed"`; `fakepred_raw` is `skipped`. Run the same command without the crash env → `fakepred` `predict_status == "redone"`, `fakepred_raw` `"skipped"`; `FAKE_CALLS` shows exactly one new `pred` call.
  - `test_agat_failure_reruns_only_agat`: run 1 with `FAKEAGAT_FAIL=1` → exit 1, raw exists, final absent; run 2 → `predict_status == "skipped"`, `postprocess_status == "ran"`, no new `pred` line in `FAKE_CALLS`.
  - `test_postprocess_change_redoes_postprocess_only` (Review Focus 4): run 1 default; run 2 with `--no_postprocess` → `postprocess_status == "redone"`, `predict_status == "skipped"`, final no longer starts with `# fake_agat`.
  - `test_force_reruns_everything`: second run with `--force` → `predict_status == "ran"`, one new `pred` call.
  - `test_reference_only`: `--reference_gff v1=<fake output copied to tmp>` and no `--run` → exit 0, `results/test_pnakogenes.reference.v1.gff3` exists, summary kind `reference`.
  - `test_reference_low_overlap_exit2`: reference whose seqIDs are `scaffold_1..3` → exit 2, stderr contains `chr1` and `scaffold_1` and `--min_seqid_overlap 0.0`; with `--min_seqid_overlap 0.0` → exit 0.
  - `test_validation_exit_code_2`: unknown model → exit 2; `--run` plus `--tool` → exit 2.
  - Update `test_run_writes_gff3_and_summary` in `test_pnakogenes.py`: the log is now one file matching `logs/Run_PnakoGENES.test_pnakogenes.*.log`.

- [ ] **Step 3: Run** `-k pipeline` → FAIL.
- [ ] **Step 4: Implement** `pipeline.py` and the `cli.py` changes. `cli.py` keeps parsing, registry commands, validation/preflight and `main`; the per-item `execute`/`provenance`/`finish` logic moves to `pipeline.py` (keep function sizes ≤ 50 lines). The combined summary is written here without GAQET keys (Task 7 adds them): `date, version, genome, genome_sha256, items (list of per-item records without provenance blobs, plus each per-item summary path), disk {needed_bytes, free_bytes, verdict}, resource_usage, emissions`. One codecarbon tracker for the whole invocation, file `logs/<genome_stem>.emissions.csv`, `gpu_ids` as in v0.1.0. Final log table: one line per item with its statuses.
- [ ] **Step 5: Run** full suite → PASS (all old tests included).
- [ ] **Step 6: Commit** `"Pipeline: multi-item prediction queue, references, atomic resume, exit 2"`

---

### Task 6: GAQET module

**Files:**
- Create: `pnakogenes/gaqet.py`
- Test: `test/test_gaqet.py`

**Interfaces:**
- Consumes: `QcSpec`, `Extras` (Task 1); `runner.run_logged`, `runner.fill_template`, `runner.wrap_runtime` (Task 4); `utils.ValidationError`, `utils.file_digest`.
- Produces:
  - `ANALYSES = ("AGAT","BUSCO","PSAURON","DETENGA","OMARK","PROTHOMOLOGY")`; `PER_RUN_KEYS = ("ID","Assembly","Annotation","Basedir","Threads")`.
  - `resolve_settings(profile: dict | None, config_path: Path | None, taxid: str | None, busco_lineages: str | None, detenga_db: str | None, skip: str | None, logger: Logger) -> dict` — precedence profile < config < flags; per-run keys in the config dropped with a warning naming them; `skip` (comma list, case-insensitive) removes analyses; unknown analysis name → `ValidationError` listing `ANALYSES`.
  - `validate_settings(settings: dict) -> None` — `ValidationError` naming the missing key **and its flag**: BUSCO→`BUSCO_lineages` (`--busco_lineages`), OMARK→`OMARK_db` (`--gaqet_config`) and `OMARK_taxid` (`--taxid`), DETENGA→`DETENGA_db` (`--detenga_db`), PROTHOMOLOGY→`PROTHOMOLOGY_tags` (`--gaqet_config`); empty `Analysis` → error; `OMARK_db` and every `PROTHOMOLOGY_tags` path must exist.
  - `fingerprint(settings: dict, gaqet_version: str) -> str` — sha256 of `json.dumps({"version": v, "settings": settings}, sort_keys=True)`.
  - `db_checksums(settings: dict, cache: Path) -> dict[str, str]` — md5 per database path; cache JSON keyed by `path|size|mtime` so a resume does not re-hash large files.
  - `write_config(item_short: str, settings: dict, genome: Path, annotation: Path, basedir: Path, threads: int) -> Path` — `basedir/gaqet.yaml`.
  - `is_done(basedir: Path, fp: str) -> bool`; `mark_done(basedir: Path, fp: str) -> None` (`gaqet.done` = JSON `{"fingerprint", "finished"}`).
  - `find_stats(basedir: Path, short: str) -> Path | None` — `basedir/<short>_GAQET.stats.tsv`, else the single `*_GAQET.stats.tsv` in basedir, else None.
  - `merge_tables(rows: list[tuple[str, Path, dict[str, object]]], out: Path, plot_input: Path) -> int` — each tuple `(short, stats_path, extra_columns)`; writes `out` with GAQET's columns (union in first-seen order, blanks where missing), `Species` set to `short`, then the extra columns; writes `plot_input` with GAQET's columns only (GAQET_PLOT never sees the extra columns — Claude's call); rows in the given order (spec order, overriding the blueprint's sort rule); returns the row count.

- [ ] **Step 1: Write the failing tests:**
  - `test_precedence`: profile `BUSCO_lineages: [a]`, config `[b]`, flag `"c,d"` → `["c","d"]`; without the flag → `["b"]`.
  - `test_config_per_run_keys_dropped` (Review Focus 3): config with `Assembly: /x.fa`, `Annotation: /y.gff3`, `ID: z` → none of these keys in the result; the logger received a warning naming `Assembly`.
  - `test_skip_case_insensitive_and_unknown`: `skip="omark,PROTHOMOLOGY"` removes both; `skip="BLAST"` → `ValidationError` listing `PSAURON`.
  - `test_missing_key_names_flag`: OMARK on, no `OMARK_taxid` → `ValidationError` matching `--taxid`.
  - `test_missing_db_path`: `OMARK_db: /nope/LUCA.h5` → `ValidationError` matching `/nope/LUCA.h5`.
  - `test_fingerprint_stable_and_sensitive`: same dict with keys in another order → same; `Analysis` changed → different; version changed → different.
  - `test_done_marker`: `mark_done(d, "abc")` → `is_done(d,"abc")` True, `is_done(d,"xyz")` False; no file → False.
  - `test_merge_overwrites_species_and_adds_columns`: two fake stats files (Species `GAQETname`) → `out` has Species `fakepred.1.0.demo`, `reference.v1`, column `n_microexon_transcripts` last; `plot_input` lacks it; return 2.
  - `test_db_checksum_cache`: second call with a cache does not re-read the file (patch `utils.file_digest` to count calls).

- [ ] **Step 2: Run** `-k gaqet` → FAIL.
- [ ] **Step 3: Implement** `gaqet.py` (YAML via `yaml.safe_dump(sort_keys=False)`).
- [ ] **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `"GAQET: settings merge, validation, fingerprint, marker, table merge"`

---

### Task 7: GAQET queue, plot, combined summary, dry run

**Files:**
- Modify: `pnakogenes/pipeline.py`, `pnakogenes/cli.py`
- Test: `test/test_pipeline_gaqet.py`

**Interfaces:**
- Consumes: Tasks 5–6.
- Produces:
  - CLI flags (spec table): `--no_gaqet`, `--gaqet_profile`, `--gaqet_config`, `--taxid`, `--busco_lineages`, `--detenga_db`, `--skip_gaqet`, `--gaqet_threads` (24), `--gaqet_version`, `--plot_format` (pdf).
  - GAQET is on when `--gaqet_profile` or `--gaqet_config` is given and `--no_gaqet` is not. Any of `--taxid/--busco_lineages/--detenga_db/--skip_gaqet` without a profile or config → `ValidationError` ("add --gaqet_profile or --gaqet_config"). GAQET off → log one line saying so.
  - `pipeline.gaqet_queue(records: list[dict], items: list[Item], ctx: Context, settings: dict, qc: QcSpec) -> list[dict]` — adds `gaqet: {status, reason, stats, runtime_s, fingerprint, log}` to each record. For items whose `postprocess_status` is `failed`/`not_run`: `gaqet.status = "not_run"`.
  - `pipeline.merge_and_plot(records, ctx, plot_formats: list[str], qc: QcSpec) -> dict` → `{comparison, plot_input, plots: [paths], plot_status}`.

**Rules:**
- Before the queue: GPU recheck (`checks.gpu_status`), busy → warning, continue. GAQET runs with `cuda = str(gpu)` or `""` for `--gpu none`.
- Per item, basedir `workdir/gaqet/<label>/`: skip only if `is_done(basedir, fp)` **and** `not record["annotation_changed"]` and not `--force` → `"skipped"`; otherwise clear basedir, write config, run (`{config}`, `{label}` = short), log `logs/<label>.GAQET.log`, `"ran"` if no previous marker or `"redone"` with reason (`settings changed` / `incomplete` / `annotation changed`); success = exit 0 and `find_stats` not None, then `mark_done`; copy stats to `results/<label>.GAQET.stats.tsv`.
- Merge + plot after the queue whenever ≥ 1 assessment exists on disk with the current fingerprint; extra columns = `n_transcripts`, `n_microexon_transcripts`, `pct_microexon_transcripts`. Plot: one GAQET_PLOT call per format to `results/<genome>.GAQET_plot.<fmt>` (formats parsed as the blueprint: comma list, strip leading dots). Plot failure → `plot_status = "failed"`, exit 1.
- Disk preflight adds `qc.disk_factor` once per item whose GAQET will run.
- Combined summary adds: `gaqet: {enabled, version, conda_env, settings, fingerprint, db_md5, comparison, plots, plot_status}`.
- Exit code: 1 if any item has a `failed` status anywhere or the plot failed; else 0.
- `--dry_run`: after all validation, log every item (short, command or reference path, steps), the GAQET settings and fingerprint (or "GAQET off"), the disk estimate, then exit 0 without creating outputs beyond the directories.

- [ ] **Step 1: Write the failing tests** (`--gaqet_profile testprofile --taxid 1 --gpu none`):
  - `test_full_run_two_items_and_reference`: two `--run`s + one `--reference_gff` → exit 0; comparison has 3 rows with Species `fakepred.1.0.demo`, `fakepred_raw.1.0.demo`, `reference.v1` in that order and a `n_microexon_transcripts` column; `results/test_pnakogenes.GAQET_plot.pdf` contains `rows=3`; combined summary `gaqet.enabled` true and `gaqet.db_md5` has 2 entries.
  - `test_gaqet_resume_and_settings_change` (spec test): run 1 → 3 `gaqet` calls in `FAKE_CALLS`; run 2 same command → 0 new calls, statuses `skipped`; run 3 with `--skip_gaqet OMARK` → 3 new calls, statuses `redone`, reason `settings changed`.
  - `test_gaqet_failure_keeps_others`: `FAKEGAQET_FAIL=1` for the whole run → exit 1, every item's `gaqet.status == "failed"`, predictions' finals still present; rerun without the env → `ran` for all (no marker existed).
  - `test_all_failed_no_gaqet` (Review Focus 5): only the `broken` model → exit 1, no `gaqet` call, no comparison file, combined summary exists with `gaqet.status` `not_run` for the item.
  - `test_flags_without_profile_exit2`: `--taxid 1` alone → exit 2 matching `--gaqet_profile`.
  - `test_missing_taxid_exit2_before_predicting`: profile with OMARK, no `--taxid` → exit 2 and no `pred` call.
  - `test_no_gaqet`: `--no_gaqet` with the profile → no `gaqet` call, exit 0.
  - `test_dry_run_multi`: `--dry_run` with two runs and the profile → exit 0, stderr lists both shorts and `fingerprint`, no `pred` call, no GFF3 written.
  - `test_disk_stop_exit2`: temporary registry copy with `disk_factor: 1.0e12` for `fakepred` → exit 2 matching `--skip_disk_check`; with `--skip_disk_check` → exit 0.

- [ ] **Step 2: Run** `-k pipeline_gaqet` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** full suite → PASS.
- [ ] **Step 5: Commit** `"Pipeline: GAQET queue, comparison table, GAQET_PLOT, combined summary"`

---

### Task 8: Release v0.2.0 — docs, citations, blueprint check

**Files:**
- Modify: `pnakogenes/__init__.py`, `README.md`, `CHANGELOG.md`, `CITATION.cff`, `registry/salvia.yaml` (citations), `test/README.md`, `assets/PnakoGENES_logo.svg` (subtitle: `ab initio gene prediction · compared with GAQET`)

- [ ] **Step 1: Verify citations.** Look up AGAT on DataCite/Crossref (Zenodo concept DOI) and confirm authors, year, title, DOI; write the Harvard citation into `postprocess.agat_gxf2gxf.citation`. GAQET: confirm there is no published article (Crossref search for "GAQET"); keep the repository URL. If AGAT cannot be verified, leave the citation as the repository URL and say so in the report.
- [ ] **Step 2: Docs.** `VERSION = "v0.2.0"`; README badge; README sections updated per the blueprint order: overview table (prediction → AGAT → micro-exons → GAQET → plot), options table with every new flag (incl. `--skip_disk_check`, `--no_postprocess`), output tree with the new files, a "Resume after failure" subsection (statuses and the `.partial`/`gaqet.done` rules), recommended workflow example: `--run helixer:0.3.8:land_plant --run tiberius:2.0.9:angiosperms --run annevo:2.3.3:Magnoliopsida --reference_gff v1=old.gff3 --gaqet_profile embryophyta --taxid <species taxid> --gpu 0`; third-party tools section adds AGAT and GAQET. Quicktest block uses the fake registry and `--no_gaqet`-free test profile. CHANGELOG `## [v0.2.0] — <release date>` with Added (multi-run, references, AGAT post-processing, micro-exon stats, GAQET queue + plot, disk preflight, atomic resume), Fixed (a crashed predictor's partial output counted as done), Changed (exit code 2 for validation errors; one timestamped run log per invocation; per-item tool logs). `CITATION.cff` version/date.
- [ ] **Step 3: Audits.** Dependency audit command from CLAUDE.md on `pnakogenes/*.py` (expect only `yaml`, `codecarbon`) against `envs/pnakogenes.yaml`; secret-scan grep from CLAUDE.md (expect no hits); `wc -l` / quick scan that no function exceeds 50 lines.
- [ ] **Step 4: Run** `python3 -m unittest discover -s test -v` → all PASS; `python3 scripts/PnakoGENES.py --list` shows tools, steps, GAQET and the profile.
- [ ] **Step 5: Commit** `"Release v0.2.0: docs, citations, changelog"` (the user pushes).
