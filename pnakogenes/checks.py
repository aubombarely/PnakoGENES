"""Input checks: genome FASTA, soft-masking, GPU availability, output seqIDs."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

SOFTMASK_SAMPLE_BP = 200_000_000     # bases scanned for the soft-masking estimate
SOFTMASK_MIN_FRAC = 0.01             # below this a genome counts as unmasked
GPU_BUSY_MEM_MB = 1024               # memory in use above this marks a GPU busy


# ── Genome ───────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class GenomeInfo:
    """Summary of a FASTA file needed before and after prediction."""
    seqids: frozenset[str]
    n_bases_scanned: int
    softmask_frac: float


def scan_genome(path: Path, sample_bp: int = SOFTMASK_SAMPLE_BP) -> GenomeInfo:
    """Read every header and estimate the lower-case fraction on the first sample_bp."""
    seqids: set[str] = set()
    scanned = lower = 0
    with open(path) as fh:
        for line in fh:
            if line.startswith(">"):
                seqids.add(line[1:].split()[0])
            elif scanned < sample_bp:
                seq = line.strip()
                scanned += len(seq)
                lower += sum(1 for c in seq if c.islower())
    if not seqids:
        raise ValueError(f"no FASTA headers found in {path}")
    frac = lower / scanned if scanned else 0.0
    return GenomeInfo(frozenset(seqids), scanned, frac)


def softmask_problem(info: GenomeInfo, model_needs_softmask: bool) -> str | None:
    """Return an error message if a soft-masking model gets an unmasked genome."""
    if model_needs_softmask and info.softmask_frac < SOFTMASK_MIN_FRAC:
        return (f"the model requires a soft-masked genome, but only "
                f"{info.softmask_frac * 100:.2f}% of the first {info.n_bases_scanned:,} bp "
                f"are lower-case. Soft-mask repeats first, choose an unmasked model, "
                f"or pass --skip_softmask_check.")
    return None


# ── GPU ──────────────────────────────────────────────────────────────────────
def gpu_status(index: int) -> tuple[bool, str]:
    """Return (usable, message) for GPU `index` using nvidia-smi."""
    smi = shutil.which("nvidia-smi")
    if smi is None:
        return False, "nvidia-smi not found: no NVIDIA GPU visible on this machine"
    query = [smi, "--query-gpu=index,name,memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"]
    out = subprocess.run(query, capture_output=True, text=True, check=False).stdout
    for row in out.strip().splitlines():
        idx, name, used, total, util = [c.strip() for c in row.split(",")]
        if int(idx) == index:
            desc = f"GPU {idx} {name}: {used}/{total} MiB used, {util}% util"
            busy = int(used) > GPU_BUSY_MEM_MB or int(util) > 10
            return (not busy), desc + (" — BUSY" if busy else "")
    return False, f"GPU {index} does not exist (nvidia-smi lists: {out.strip() or 'none'})"


# ── Output ───────────────────────────────────────────────────────────────────
def gff_summary(path: Path) -> dict[str, object]:
    """Count features per type and collect seqIDs of a GFF3/GTF file."""
    counts: dict[str, int] = {}
    seqids: set[str] = set()
    with open(path) as fh:
        for line in fh:
            if not line.strip() or line.startswith("#"):
                continue
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 9:
                continue
            seqids.add(cols[0])
            counts[cols[2]] = counts.get(cols[2], 0) + 1
    return {"feature_counts": dict(sorted(counts.items())), "seqids": seqids}


def foreign_seqids(gff_seqids: set[str], genome_seqids: frozenset[str]) -> list[str]:
    """SeqIDs in the prediction that are absent from the genome (should be none)."""
    return sorted(gff_seqids - genome_seqids)


# ── Annotation quality: micro-exons ──────────────────────────────────────────
@dataclass(frozen=True)
class MicroexonStats:
    """Transcripts with at least one short internal exon (ANNEVO artifact check)."""
    n_transcripts: int
    n_microexon_transcripts: int
    feature_used: str             # "exon", "CDS" (no exon features) or "none"

    @property
    def pct(self) -> float:
        """Percentage of transcripts with a micro-exon (0.0 when there are none)."""
        if not self.n_transcripts:
            return 0.0
        return 100 * self.n_microexon_transcripts / self.n_transcripts


def _segments_by_parent(path: Path) -> dict[str, dict[str, list[tuple[int, int]]]]:
    """{feature type: {parent ID: [(start, end), ...]}} for exon and CDS lines."""
    found: dict[str, dict[str, list[tuple[int, int]]]] = {"exon": {}, "CDS": {}}
    with open(path) as fh:
        for line in fh:
            cols = line.rstrip("\n").split("\t")
            if len(cols) < 9 or cols[2] not in found:
                continue
            attrs = dict(a.split("=", 1) for a in cols[8].split(";") if "=" in a)
            for parent in attrs.get("Parent", "").split(","):
                if parent:
                    found[cols[2]].setdefault(parent, []).append((int(cols[3]), int(cols[4])))
    return found


def microexon_stats(path: Path, max_len: int = 6) -> MicroexonStats:
    """Count transcripts with an internal exon of ≤ max_len nt (first/last excluded).

    Exons are used when present; otherwise CDS segments.
    """
    found = _segments_by_parent(path)
    used = "exon" if found["exon"] else ("CDS" if found["CDS"] else "none")
    transcripts = found.get(used, {})
    micro = 0
    for segments in transcripts.values():
        internal = sorted(segments)[1:-1]
        if any(end - start + 1 <= max_len for start, end in internal):
            micro += 1
    return MicroexonStats(len(transcripts), micro, used)


def seqid_overlap(gff_seqids: set[str], genome_seqids: frozenset[str]) -> float:
    """Fraction of the annotation's seqIDs that exist in the genome."""
    if not gff_seqids:
        return 0.0
    return len(gff_seqids & genome_seqids) / len(gff_seqids)


# ── Disk space ───────────────────────────────────────────────────────────────
def estimate_disk_bytes(genome_bytes: int, factors: list[float]) -> int:
    """Space needed: genome size × the sum of per-item factors."""
    return int(genome_bytes * sum(factors))


def disk_verdict(needed: int, free: int, margin: float = 0.2) -> str:
    """'stop' if free < needed, 'warn' if within margin of it, else 'ok'."""
    if free < needed:
        return "stop"
    if free < needed * (1 + margin):
        return "warn"
    return "ok"
