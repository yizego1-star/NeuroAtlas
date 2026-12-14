"""Regenerate the small public sample summary from the pinned GEO file."""

import argparse
import csv
import gzip
import io
import json
from collections import defaultdict
from pathlib import Path

from scripts.cohort import SHA256, load, summarize

DESTINATION = Path(__file__).resolve().parents[1] / "examples" / "GSE157329.json"


def build(data):
    samples = defaultdict(list)

    def collect():
        with gzip.open(io.BytesIO(data), "rt", encoding="utf-8") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                if row["dissection_part"].startswith("head"):
                    samples[row["sample"]].append(row)
                yield row

    totals = list(summarize(collect()))
    result = []
    for sample, rows in sorted(samples.items()):
        (embryo, stage, name, cells, tg, drg, _), = summarize(rows)
        parts = {r["dissection_part"] for r in rows}
        if len(parts) != 1 or name != sample:
            raise ValueError("Review the sample boundaries")
        result.append(dict(embryo=embryo, sample=sample, region=parts.pop(), stage=stage,
                           cells=cells, TG=tg, DRG=drg))
    if sum(r["cells"] for r in result) != sum(row[3] for row in totals):
        raise ValueError("Inconsistent totals")
    return {"accession": "GSE157329", "sha256": SHA256, "samples": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Pinned GSE157329 annotation file")
    args = parser.parse_args()
    try:
        content = build(load(args.input))
    except (OSError, ValueError, EOFError, csv.Error) as exc:
        parser.exit(1, f"Could not rebuild the public cohort. {exc}\n")
    DESTINATION.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(DESTINATION.name, len(content["samples"]), "samples")
