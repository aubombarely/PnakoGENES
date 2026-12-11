# PnakoGENES tests

No GPU, container or model file is needed: `registry_test.yaml` registers a
`local` fake predictor (`fake_predictor.py`) that writes one gene per contig.

```bash
python3 test/make_test_data.py              # regenerate inputs (random.seed(42))
python3 -m unittest discover -s test -v     # 14 tests, < 2 s
```

Inputs: `test_pnakogenes.fasta` (3 × 10 kb, unmasked) and
`test_pnakogenes_softmasked.fasta` (same, first 3 kb of each contig lower-case
→ 30 % soft-masked).

Expected outputs with model `demo`:
- `results/test_pnakogenes.fakepred.1.0.demo.gff3` — 3 genes, 3 mRNA, 3 CDS (chr1–chr3)
- `results/test_pnakogenes.fakepred.1.0.demo.run_summary.json` — status `ok`
- model `demo_soft` on the unmasked genome stops with a soft-masking error
- model `broken` exits 1 with status `failed`, tool exit code 3
