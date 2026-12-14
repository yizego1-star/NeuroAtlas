"""Shared read-only views. The default never enumerates local analysis directories."""

import json
from collections import Counter
from functools import lru_cache

from intake import ROOT
from knowledge import Index, sources
from runs import get_report, list_runs
from scripts.cohort import SHA256

EXAMPLES = ROOT / "examples"
GEO = "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc="
XU = "GSE157329"
DRG = "GSE245310"


def pick(record, keys):
    return {key: record[key] for key in keys.split()}


def read_example(accession):
    data = json.loads((EXAMPLES / (accession + ".json")).read_text(encoding="utf-8"))
    if data.get("accession") != accession:
        raise ValueError("公开示例编号不一致")
    return data


def resolve_run(run):
    if run != "latest":
        return run
    for status in list_runs():
        if status["state"] == "complete":
            return status["id"]
    raise ValueError("没有已完成的公开任务，请先运行 python agent.py public，或省略 --run 使用随附示例")


def map_view(atlas, bins=None):
    """Aggregate by grid and cluster for release. Never include barcodes, counts or row ids."""
    x, y = atlas["x"], atlas["y"]
    x0, y0 = min(x), min(y)
    width, height = max(x) - x0, max(y) - y0
    scale = (bins or 10000) / max(width, height)
    points = Counter((round((a - x0) * scale), round((b - y0) * scale), c)
                     for a, b, c in zip(x, y, atlas["cluster"]))
    return {"binned": bool(bins), "width": round(width * scale), "height": round(height * scale),
            "points": [[a, b, c, count] for (a, b, c), count in sorted(points.items())]}


def make_example(report, atlas):
    """Export a small, fixed allowlist of public aggregate fields."""
    if report["dataset"] != DRG or report["kind"] != "public" or report["id"] != atlas["run_id"]:
        raise ValueError("公开数据来源不一致")
    groups = []
    for group in report["groups"]:
        row = pick(group, "id n title support core annotations stages regions mapped eligible conflicts questions")
        row["markers"] = [pick(m, "gene n") for m in group["markers"]]
        row["pairs"] = [pick(m, "genes n") for m in group["pairs"]]
        row["candidates"] = [pick(c, "id name genes count measured samples donors neighbor_rates source_ids")
                             for c in group["candidates"]]
        row["contrasts"] = []
        for other in group["contrasts"]:
            comparison = pick(other, "group n paired_donors shared_samples")
            comparison["panel"] = []
            comparison["top"] = [pick(t, "gene fraction other log2fc q") for t in other["top"][:5]]
            row["contrasts"].append(comparison)
        groups.append(row)
    trajectory = pick(report["trajectory"], "source_ids method limit skipped")
    trajectory["paths"] = []
    for path in report["trajectory"]["paths"]:
        item = pick(path, "id name reachable terminals stability question")
        item["anchors"] = [pick(a, "stage group pseudotime") for a in path["anchors"]]
        trajectory["paths"].append(item)
    reference = pick(report["reference"], "eligible accepted")
    reference["qc"] = pick(report["reference"]["qc"], "before after")
    return {
        "accession": DRG, "dataset": DRG, "source": pick(report["source"], "accession assay seed cap geo_sha256"),
        "qc": pick(report["qc"], "before after doublet_unknown"), "reference": reference,
        "clustering": pick(report["clustering"], "method seed k pcs variable_genes resolution"),
        "parameters": pick(report["parameters"], "cap min_umi min_genes max_mt resolution"),
        "software": report["software"], "groups": groups, "trajectory": trajectory, "map": map_view(atlas, 128),
    }


class Workspace:
    def __init__(self, run=None):
        cohort = read_example(XU)
        if cohort["sha256"] != SHA256:
            raise ValueError("注释示例版本不符")
        self.samples = cohort["samples"]
        self.atlas = None
        if run:
            from atlas import get_atlas

            run_id = resolve_run(run)
            self.report = get_report(run_id)
            self.atlas = get_atlas(run_id)
            self.map = map_view(self.atlas)
            self.index = Index(self.report["sources"])
        else:
            self.report = read_example(DRG)
            self.map = self.report.pop("map")
            self.index = sources()
            self.report["sources"] = list(self.index.entries.values())
        self.groups = {item["id"]: item for item in self.report["groups"]}
        totals = Counter()
        for _, _, group, count in self.map["points"]:
            totals[group] += count
        if dict(totals) != {key: g["n"] for key, g in self.groups.items()} or (
                sum(totals.values()) != self.report["qc"]["after"]):
            raise ValueError("细胞地图与分析分组数量不一致")
        self.genes = {m["gene"] for g in self.groups.values() for m in g["markers"] if m["n"] is not None}
        if self.atlas:
            self.genes.update(self.atlas["genes"])

    def group(self, key):
        if key not in self.groups:
            raise ValueError("没有这个 Leiden 群，请在地图上选择当前任务的群编号")
        return self.groups[key]

    def view(self):
        reference = self.report["reference"]
        return {
            "samples": self.samples, "map": self.map, "query": self.report["qc"]["after"],
            "reference": reference["qc"]["after"], "eligible": reference["eligible"],
            "accepted": reference["accepted"], "papers": len(self.index.entries),
            "groups": [pick(g, "id n title core markers support annotations conflicts") for g in self.groups.values()],
        }

    def detection(self, group, genes):
        """Count nuclei with all requested genes detected, preserving unavailable values."""
        if self.atlas:
            vectors = [self.atlas["genes"].get(g) for g in genes]
            if not genes or any(v is None for v in vectors):
                return None
            return sum(all(v[i] > 0 for v in vectors) for i, key in enumerate(self.atlas["cluster"])
                       if key == group["id"])
        if len(genes) == 1:
            return next((m["n"] for m in group["markers"] if m["gene"] == genes[0]), None)
        return next((p["n"] for p in group["pairs"] if set(p["genes"]) == set(genes)), None)


@lru_cache(maxsize=1)
def workspace():
    return Workspace()
