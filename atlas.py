"""Reproducible UMAP and cell-level layers derived from a run's existing PCA graph."""

import gzip
import json
import os
import random
import zlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import igraph as ig
import numpy as np
import pandas as pd
from scipy import sparse

from analysis import SEED
from cohort import sha256
from identity import HYPOTHESES, PANEL, Signals
from runs import get_report, run_path

ATLAS_FILE = "atlas.json.gz"
MARKERS = sorted(set(PANEL).union({
    "MEGF11", "DLL1", "DLL3", "HES6", "INSM1", "EPCAM", "KRT19", "KRT18", "TP63", "FOXI3",
    "SIX4", "EYA2", "NEUROD4", "PRDM12", "SCN9A", "SCN10A", "TRPV1", "P2RX3", "PIEZO2",
    "PVALB", "NEFH", "NEFL", "ETV1", "S100B", "SOX9", "FABP7", "MKI67", "COL1A1",
}))
MIN_DISTANCE = 0.28
EPOCHS = 220
_ig_random_lock = Lock()


def project(coords, graph):
    """Use the same symmetrized neighbor edges as Leiden, with PCA distances for UMAP."""
    edges = sparse.triu(graph, k=1, format="coo")
    if graph.shape != (len(coords), len(coords)) or not edges.nnz:
        raise ValueError("UMAP 图与降维矩阵不符或没有有效邻接")
    network = ig.Graph(n=len(coords), edges=list(zip(edges.row, edges.col)), directed=False)
    distances = np.linalg.norm(coords[edges.row] - coords[edges.col], axis=1)
    initial = coords[:, :2].astype(float)
    initial *= 10 / max(np.abs(initial).max(), 1e-9)
    # Identical profiles can have identical PCs; break exact ties only in initialization.
    initial += np.random.default_rng(SEED).normal(scale=1e-5, size=initial.shape)
    with _ig_random_lock:
        ig.set_random_number_generator(random.Random(SEED))
        try:
            layout = network.layout_umap(dist=distances.tolist(), min_dist=MIN_DISTANCE,
                                         epochs=EPOCHS, seed=initial.tolist())
        finally:
            ig.set_random_number_generator(random)
    xy = np.asarray(layout.coords)
    if not np.isfinite(xy).all() or not np.ptp(xy, axis=0).all():
        raise ValueError("UMAP 投影未产生有效的二维坐标")
    return xy.round(5)


def route_layers(trajectories, rows, graph):
    positions = {int(row): i for i, row in enumerate(rows)}
    if len(positions) != len(rows):
        raise ValueError("细胞原始行号重复")
    paths = []
    for route in trajectories["paths"]:
        indices = [positions[state["matrix_row"]] for state in route["path"]]
        anchors = [positions[state["matrix_row"]] for state in route["anchors"]]
        if not set(anchors) <= set(indices) or any(not graph[i, j] for i, j in zip(indices, indices[1:])):
            raise ValueError("轨迹锚点或路径与聚类图不符")
        paths.append({
            **{key: route[key] for key in ("id", "name", "pair", "reachable", "terminals")},
            "indices": indices, "anchors": anchors,
            "pseudotime": [state["pseudotime"] for state in route["path"]],
        })
    return paths


def make_atlas(status, data, labels, coords, graph, trajectories, predicted, index_hash):
    obs = data.obs
    if not len(labels) == len(obs) == len(coords) == len(predicted):
        raise ValueError("UMAP、映射与聚类细胞数不一致")
    rows = obs.matrix_row.astype(int).tolist()
    paths = route_layers(trajectories, rows, graph)
    xy = project(coords, graph)
    measured = [gene for gene in MARKERS if gene in data.genes]
    counts = data.counts[:, data.genes.get_indexer(measured)].toarray()
    signals = Signals(data)
    subtype = [" / ".join(HYPOTHESES[key][0] for key in signals.end if signals.end[key][i])
               for i in range(len(obs))]
    return {
        "run_id": status["id"], "dataset": status["dataset"], "kind": status["kind"],
        "n": len(rows), "cell_index_sha256": index_hash, "seed": SEED, "igraph": ig.__version__,
        "method": "UMAP · 聚类近邻图上的 PCA 欧氏距离", "min_dist": MIN_DISTANCE, "epochs": EPOCHS,
        "x": xy[:, 0].tolist(), "y": xy[:, 1].tolist(), "row": rows, "cluster": list(map(str, labels)),
        "stage": obs.stage.tolist(), "label": obs.annotation.tolist(), "sample": obs["sample"].tolist(),
        "region": obs.region.tolist(), "reference": list(map(str, predicted)),
        "umi": obs.total_counts.astype(int).tolist(), "subtype": subtype, "paths": paths,
        "gene_unit": "umi",
        "genes": {gene: values.tolist() for gene, values in zip(measured, counts.T)},
        "missing_genes": [gene for gene in MARKERS if gene not in data.genes],
    }


def save_atlas(path, atlas):
    payload = json.dumps(atlas, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        try:
            handle.write(gzip.compress(payload, compresslevel=5, mtime=0))
            handle.close()
            checksum = sha256(handle.name)
            os.replace(handle.name, path)
        finally:
            Path(handle.name).unlink(missing_ok=True)
    return {"available": True, "n": atlas["n"], "method": atlas["method"], "sha256": checksum}


def write_atlas(run, data, labels, coords, graph, trajectories, predicted):
    if len(coords) < 3 or np.count_nonzero(graph.getnnz(axis=1)) < 3:
        return {"available": False, "reason": "有效近邻覆盖的细胞不足 3 枚"}
    index_hash = sha256(run.path / "cells.tsv.gz")
    result = make_atlas(run.status, data, labels, coords, graph, trajectories, predicted, index_hash)
    return save_atlas(run.path / ATLAS_FILE, result)


def has_atlas(run_id):
    return (run_path(run_id) / ATLAS_FILE).is_file()


def get_atlas(run_id):
    path = run_path(run_id)
    report = get_report(run_id)
    file = path / ATLAS_FILE
    if "atlas" in report and not report["atlas"].get("available"):
        raise FileNotFoundError("本任务未生成细胞地图")
    if "atlas" in report and report["atlas"]["sha256"] != sha256(file):
        raise ValueError("UMAP 数据摘要不符")
    try:
        with gzip.open(file, "rt", encoding="utf-8") as handle:
            atlas = json.load(handle)
    except (EOFError, gzip.BadGzipFile, zlib.error) as error:
        raise ValueError("地图压缩文件损坏") from error
    index_hash = report["cell_index_sha256"]
    if (not isinstance(atlas, dict) or atlas.get("run_id") != run_id or atlas.get("cell_index_sha256") != index_hash
            or sha256(path / "cells.tsv.gz") != index_hash or atlas.get("n") != report["qc"]["after"]):
        raise ValueError("UMAP 与任务的逐细胞索引不符")
    index = pd.read_csv(path / "cells.tsv.gz", sep="\t", keep_default_na=False, dtype=str)
    if atlas["row"] != index.matrix_row.astype(int).tolist():
        raise ValueError("地图与索引的细胞顺序不同")
    atlas["eligible"] = index.reference_eligible.eq("True").tolist()
    atlas["leiden"] = index.leiden.tolist()
    return atlas
