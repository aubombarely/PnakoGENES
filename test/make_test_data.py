#!/usr/bin/env python3
"""Write the small synthetic genomes used by the tests (random.seed(42))."""

import random
from pathlib import Path

HERE = Path(__file__).resolve().parent


def random_seq(n: int, rng: random.Random) -> str:
    """Random upper-case DNA of length n."""
    return "".join(rng.choice("ACGT") for _ in range(n))


def write_fasta(path: Path, records: dict[str, str]) -> None:
    """Write records as FASTA with 60-bp lines."""
    with open(path, "w") as fh:
        for name, seq in records.items():
            fh.write(f">{name}\n")
            for i in range(0, len(seq), 60):
                fh.write(seq[i:i + 60] + "\n")


def main() -> None:
    """Create an unmasked and a soft-masked 3-contig genome (~30 kb each)."""
    rng = random.Random(42)
    contigs = {f"chr{i}": random_seq(10_000, rng) for i in (1, 2, 3)}
    write_fasta(HERE / "test_pnakogenes.fasta", contigs)
    masked = {k: v[:3_000].lower() + v[3_000:] for k, v in contigs.items()}
    write_fasta(HERE / "test_pnakogenes_softmasked.fasta", masked)
    print("wrote test_pnakogenes.fasta and test_pnakogenes_softmasked.fasta")


if __name__ == "__main__":
    main()
