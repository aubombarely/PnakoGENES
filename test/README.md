# PnakoGENES tests

No GPU, container, model file or database is needed: `registry_test.yaml`
registers `local` fakes — `fake_predictor.py` (one gene per contig; the chr1
transcript has a 5-nt internal exon), `fake_agat.py`, `fake_gaqet.py` and
`fake_gaqet_plot.py` — plus the profile `testprofile` pointing at the dummy
databases `fake_luca.h5` and `fake_sprot.dmnd`. Environment switches for
failure tests: `FAKEPRED_CRASH=1`, `FAKEAGAT_FAIL=1`, `FAKEGAQET_FAIL=1`,
`FAKEPLOT_FAIL=1`; `FAKE_CALLS=<file>` records each fake call.

```bash
python3 test/make_test_data.py              # regenerate inputs (random.seed(42))
python3 -m unittest discover -s test -v     # 88 tests, < 10 s
```

Inputs: `test_pnakogenes.fasta` (3 × 10 kb, unmasked) and
`test_pnakogenes_softmasked.fasta` (same, first 3 kb of each contig lower-case
→ 30 % soft-masked).

Expected outputs with model `demo`:
- `results/test_pnakogenes.fakepred.1.0.demo.gff3` — 3 genes, 3 mRNA, 5 exons, 5 CDS
  (chr1–chr3), first line `# fake_agat`; micro-exon transcripts 1 of 3
- `results/test_pnakogenes.fakepred.1.0.demo.run_summary.json` — status `ok`
- model `demo_soft` on the unmasked genome stops with a soft-masking error
- model `broken` exits 1 with status `failed`, tool exit code 3

With `--run fakepred:1.0:demo --run fakepred_raw:1.0:demo --gaqet_profile testprofile --taxid 1`:
- `results/test_pnakogenes.GAQET.comparison.tsv` — 2 rows, Species
  `fakepred.1.0.demo` and `fakepred_raw.1.0.demo`, plus micro-exon columns
- `results/test_pnakogenes.GAQET_plot.pdf` — contains `rows=2`
- rerunning the same command skips every step (statuses `skipped`)

## Installer tests (v0.3.0)

`test_installer.py` runs `scripts/pnakogenes_install.sh` with the stand-ins in
`test/stubs/` first on `PATH`: `conda`, `apptainer`, `git`, `curl` and `nvidia-smi`.
They log their calls to `$STUB_CALLS`, create the folders and files a real install
would make, and exit with `$STUB_SMOKE_RC` for smoke tests. Nothing is downloaded or
installed. `fake.sif` is the image of the `fakecont` container tool; `fake_check.py`
is the smoke check of the fake tools (`FAKECHECK_FAIL=1` makes it fail).
