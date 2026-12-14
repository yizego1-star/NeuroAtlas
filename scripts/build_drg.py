"""Rebuild the public aggregate example from a verified default analysis."""

import argparse
import json

from atlas import get_atlas
from cohort import sha256
from intake import LOCAL
from public_drg import CHECKSUMS, QUERY, REFERENCE, SEED, ensure_prepared, fetch
from runs import get_report
from workbench import DRG, EXAMPLES, make_example, resolve_run


def build(run):
    record = get_report(resolve_run(run))
    if record["source"]["geo_sha256"] != CHECKSUMS:
        raise ValueError("GEO checksums do not match")
    ensure_prepared(1800)
    for key in CHECKSUMS:
        fetch(key)
    for side, role, names in [(record, "query", QUERY), (record["reference"], "reference", REFERENCE)]:
        path = LOCAL / f"GSE245310_{role}.h5ad"
        src = side["source"]
        if (src["role"] != role or src["accession"] != DRG or int(src["cap"]) != 1800
                or int(src["seed"]) != SEED or src["sha256"] != {path.name: sha256(path)}
                or {x["sample"] for x in side["qc"]["samples"]} != set(names)):
            raise ValueError("Unexpected public partition")
    return make_example(record, get_atlas(record["id"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="latest")
    demo = build(parser.parse_args().run)
    path = EXAMPLES / (DRG + ".json")
    path.write_text(json.dumps(demo, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n",
                    encoding="utf-8")
    print(path.name, len(demo["groups"]), "groups")
