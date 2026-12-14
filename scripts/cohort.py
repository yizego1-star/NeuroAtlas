"""Reproduce the public GSE157329 head cohort counts. Python 3.9+, stdlib only."""

import argparse
import csv
import gzip
import hashlib
import io
import sys
import urllib.error
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .geo import download
else:
    from geo import download

URL = (
    "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE157nnn/GSE157329/suppl/"
    "GSE157329_cell_annotate.txt.gz"
)
SHA256 = "798ab9d7c84ab85b4095e1f088df74ef79bd23dadaca81914e7331bd13869654"
REQUIRED = {"embryo", "stage", "sample", "dissection_part", "developmental system",
            "final_annotation"}


def load(source):
    if source is None:
        buffer = io.BytesIO()
        download(URL, buffer, 8 * 1024 * 1024)
        data = buffer.getvalue()
    else:
        data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Unexpected annotation checksum. Check the GEO file version.")
    return data


def summarize(rows):
    """Return only aggregate counts. An embryo may have more than one sample."""
    groups = defaultdict(Counter)
    samples = defaultdict(set)
    stages = {}
    owners = {}
    for number, row in enumerate(rows, start=2):
        if any(not row.get(key) for key in REQUIRED):
            raise ValueError(f"Missing annotation at line {number}")
        if not row["dissection_part"].startswith("head"):
            continue
        embryo, sample, stage = row["embryo"], row["sample"], row["stage"]
        if owners.setdefault(sample, embryo) != embryo:
            raise ValueError(f"Sample assigned to multiple embryos at line {number}")
        if stages.setdefault(embryo, stage) != stage:
            raise ValueError(f"Inconsistent embryo stage at line {number}")
        samples[embryo].add(sample)

        label = row["final_annotation"]
        tg = label.startswith("trigeminal ganglia (TG)-")
        drg = label.startswith("dorsal root ganglia (DRG)-")
        if (tg or drg) != (row["developmental system"] == "sensory neuron"):
            raise ValueError(f"Review the sensory label at line {number}")
        count = groups[embryo]
        count["cells"] += 1
        count["TG"] += int(tg)
        count["DRG"] += int(drg)
    if not groups:
        raise ValueError("No head-associated cells found")

    for embryo, count in sorted(groups.items()):
        yield (embryo, stages[embryo], ",".join(sorted(samples[embryo])),
               count["cells"], count["TG"], count["DRG"], count["TG"] + count["DRG"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--download", action="store_true",
                        help="Read the pinned public GEO annotation in memory")
    inputs.add_argument("--input", type=Path, metavar="FILE.gz",
                        help="Read the same compressed GEO file from disk")
    args = parser.parse_args()
    try:
        data = load(args.input)
        with gzip.open(io.BytesIO(data), "rt", encoding="utf-8") as stream:
            rows = list(summarize(csv.DictReader(stream, delimiter="\t")))
    except (ValueError, OSError, EOFError, csv.Error, urllib.error.URLError) as error:
        parser.exit(1, f"Could not audit GSE157329. {error}\n")
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("embryo", "stage", "samples", "cells", "TG", "DRG", "sensory"))
    writer.writerows(rows)
    writer.writerow(("total", "-", "-", *(sum(row[i] for row in rows) for i in range(3, 7))))


if __name__ == "__main__":
    main()
