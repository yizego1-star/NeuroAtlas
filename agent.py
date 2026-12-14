"""Analyze only the pinned public GSE245310 sample split."""

import argparse
import gzip
import sys
from importlib.metadata import version

import numpy as np
from threadpoolctl import threadpool_limits

from analysis import (
    cluster_cells,
    comparison_groups,
    contrast,
    frequencies,
    match_reference,
    normalize,
    spatial_context,
)
from atlas import write_atlas
from cohort import load_counts, quality_control, sha256
from evidence import LIBRARY, ROOT
from identity import PANEL, Signals, characterize
from intake import LOCAL
from knowledge import sources
from public_drg import CHECKSUMS, SEED, ensure_prepared
from runs import Run
from trajectory import infer_paths


def load_query(args):
    ensure_prepared(args.cap, args.rebuild)
    return load_counts(args.matrix)


def study_groups(data, labels, coords, graph, predicted, eligible, index):
    signals = Signals(data)
    spatial = spatial_context(data.obs, labels, signals)
    scaled = normalize(data.counts)
    names = list(frequencies(labels))
    groups = []
    for name in names:
        mask = labels == name
        others = [str(v) for v in comparison_groups(labels, coords, graph, name)]
        comparisons = [contrast(data, scaled, labels, name, other, PANEL) for other in others]
        identity = characterize(data, mask, signals, [labels == v for v in others], predicted, eligible, index)
        subset = data.obs.loc[mask]
        annotations = frequencies(subset.annotation)
        # Compare existing annotations only after the blind call has been made.
        candidate = identity["candidates"][0]
        if (identity["title"] == candidate["name"] + "神经元候选" and annotations
                and annotations.get(candidate["id"], 0) < len(subset) * 0.5
                and max(annotations.values()) >= len(subset) * 0.5):
            identity["conflicts"].append(f"已有标注以 {next(iter(annotations))} 为主，与盲判结果不一致。")
            identity["support"] = "既有标注有争议"
        sample_rows = []
        for (sample, stage, region), positions in subset.groupby(["sample", "stage", "region"]).groups.items():
            local = data.obs.index.get_indexer(positions)
            sample_rows.append({
                "sample": sample, "stage": stage, "region": region, "n": len(positions),
                "core": int(signals.sensory[local].sum()), "pairs": signals.pairs(local),
            })
        description = {
            "id": name, "n": len(subset), "stages": frequencies(subset.stage),
            "regions": frequencies(subset.region), "samples": sample_rows, "spatial": spatial[name],
            "annotations": annotations, "clusters": frequencies(labels[mask]),
            "markers": signals.markers(mask), "pairs": signals.pairs(mask), "contrasts": comparisons,
            **identity,
        }
        groups.append(description)
    return groups, signals


def validate_evidence(index, groups, trajectories):
    ids = [*trajectories["source_ids"]]
    for group in groups:
        for hypothesis in group["candidates"]:
            ids.extend(hypothesis["source_ids"])
    for path in LIBRARY["paths"]:
        ids.extend(path["sources"])
    index.validate(set(ids))
    return list(index.entries.values())


def write_cell_index(run, data, labels, predicted, eligible):
    table = data.obs[["matrix_row", "sample", "stage", "region", "annotation"]].copy()
    table["group"] = labels
    table["leiden"] = labels
    table["reference_eligible"] = eligible
    table["reference_label"] = predicted
    table["reference_vote"] = data.obs.get("reference_vote", 0.0)
    for key in table.select_dtypes(include=["object", "string"]):
        table[key] = table[key].astype(str).str.replace(r"^([=+@\-\t\r])", r"'\1", regex=True)
    with gzip.open(run.path / "cells.tsv.gz", "wt", encoding="utf-8") as handle:
        table.to_csv(handle, sep="\t", index=False)


def execute(run, args):
    qc_args = (args.min_umi, args.min_genes, args.max_mt)
    original = run.step("读取计数与核对条形码", load_query, args)
    data, qc = run.step("RNA 质控", quality_control, original, *qc_args)
    labels, coords, graph, clustering = run.step("降维与 Leiden 聚类", cluster_cells, data, args.resolution)
    reference = run.step("读取参考分区", load_counts, args.reference)
    for item, role in [(data, "query"), (reference, "reference")]:
        expected = {"accession": "GSE245310", "role": role, "seed": str(SEED), "cap": str(args.cap)}
        if any(item.source.get(key) != value for key, value in expected.items()):
            raise ValueError("数据分区来源或抽样参数不符，请使用 --rebuild 重新生成")
    reference, ref_qc = run.step("参考集质控", quality_control, reference, *qc_args)
    predicted, eligible, reference_report = run.step("逐细胞同阶段映射", match_reference, data, reference)
    reference_report["qc"] = ref_qc
    index = run.step("索引公开文献", sources)
    groups, signals = run.step(
        "检出率、共表达、差异与亚型复核", study_groups,
        data, labels, coords, graph, predicted, eligible, index,
    )
    trajectories = run.step("跨阶段邻接图与拟时序", infer_paths, data, signals, labels, coords, graph, predicted)
    evidence = run.step("核验引用和证据快照", validate_evidence, index, groups, trajectories)
    run.step("保存逐细胞映射索引", write_cell_index, run, data, labels, predicted, eligible)
    atlas = run.step("计算 UMAP 细胞地图", write_atlas, run, data, labels, coords, graph, trajectories, predicted)
    packages = ["numpy", "scipy", "scikit-learn", "anndata", "h5py", "igraph", "leidenalg", "pandas", "threadpoolctl"]
    files = [*sorted(ROOT.glob("*.py")), ROOT / "library.json", ROOT / "evidence_v1.json"]
    return {
        "source": {**original.source, "geo_sha256": CHECKSUMS}, "qc": qc, "clustering": clustering, "reference": reference_report,
        "cell_index_sha256": sha256(run.path / "cells.tsv.gz"),
        "atlas": atlas,
        "groups": groups, "trajectory": trajectories, "sources": evidence, "literature_paths": LIBRARY["paths"],
        "software": {name: version(name) for name in packages},
        "code": {path.name: sha256(path) for path in files},
    }


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("command", choices=["public"], nargs="?", default="public")
    root.add_argument("--cap", type=int, default=1800, help="每个样本随机抽取的细胞核数上限")
    root.add_argument("--rebuild", action="store_true", help="用校验后的原始文件重新生成分区")
    root.add_argument("--min-umi", type=int, default=500)
    root.add_argument("--min-genes", type=int, default=200)
    root.add_argument("--max-mt", type=float, default=20.0)
    root.add_argument("--resolution", type=float, default=1.0)
    root.set_defaults(matrix=LOCAL / "GSE245310_query.h5ad", reference=LOCAL / "GSE245310_reference.h5ad")
    return root


def start(args):
    if not np.isfinite([args.max_mt, args.resolution]).all() or args.resolution <= 0 or args.cap < 1:
        raise ValueError("请检查抽样上限、质控阈值和聚类分辨率")
    config = {name: getattr(args, name) for name in (
        "command", "min_umi", "min_genes", "max_mt", "resolution", "cap",
    )}
    return Run("public", "GSE245310", config)


def finish(run, args):
    try:
        with threadpool_limits(limits=2):
            result = execute(run, args)
            run.publish(result)
    except BaseException as error:
        run.fail(error)
        raise


if __name__ == "__main__":
    options = parser().parse_args()
    try:
        job = start(options)
        print("任务", job.id, flush=True)
        finish(job, options)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        print("任务失败", error, file=sys.stderr)
        sys.exit(1)
    print(job.path / "report.json")
