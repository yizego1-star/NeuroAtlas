"""Reproducible, label-blind sampling of the raw count table from GEO GSE245310."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import anndata as ad
import numpy as np
import pandas as pd
from scipy import sparse

from intake import LOCAL, save_receipt
from scripts.geo import download

BASE = "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE245nnn/GSE245310/suppl/GSE245310_human_DRG_"
CHECKSUMS = {
    "meta": "4f516c80708f443beb0237575115b0d20a97ccb2b027dbfeedb839deac3532b3",
    "gene_expr": "c0282145a4d6c52c92fea0bf75f934c83d6dadc487a6cfc0decf83280d1e1bf6",
}
QUERY = ["GW7_1", "GW8_1", "GW9", "GW10_1", "GW12_1", "GW14"]
REFERENCE = ["GW7_2", "GW8_2", "GW10_2", "GW12_2"]
SEED = 245310


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fetch(key):
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    path = LOCAL / f"GSE245310_{key}.txt.gz"
    if path.exists():
        if digest(path) != CHECKSUMS[key]:
            raise ValueError(f"{path.name} 的 SHA-256 与已核对版本不符，请检查原始文件")
        return path
    with NamedTemporaryFile(dir=LOCAL, delete=False) as handle:
        temp = Path(handle.name)
        try:
            download(BASE + key + ".txt.gz", handle, (8 if key == "meta" else 360) * 1024**2)
            handle.close()
            if digest(temp) != CHECKSUMS[key]:
                raise ValueError("GEO 文件版本或完整性不符")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return path


def select_cells(meta, columns, cap):
    if not meta.index.is_unique or len(columns) != len(meta) or set(columns) != set(meta.index):
        raise ValueError("公共矩阵列与元数据条形码必须一一对应")
    meta = meta.loc[columns]
    rng = np.random.default_rng(SEED)
    selected = []
    for sample in QUERY + REFERENCE:
        indices = np.flatnonzero(meta["sample"].to_numpy() == sample)
        if not len(indices) or not (meta.iloc[indices]["stage"] == sample.split("_")[0]).all():
            raise ValueError(f"{sample} 样本或阶段不匹配")
        selected.extend(rng.choice(indices, min(cap, len(indices)), replace=False))
    positions = np.sort(selected)
    return positions, meta.iloc[positions].copy()


def manifest(cap):
    return {
        "accession": "GSE245310", "seed": SEED, "cap": cap, "geo": CHECKSUMS,
        "query": QUERY, "reference": REFERENCE,
        "partitions": {role: digest(LOCAL / f"GSE245310_{role}.h5ad") for role in ("query", "reference")},
    }


def ensure_prepared(cap, rebuild=False):
    receipt = LOCAL / "GSE245310_manifest.json"
    files = [LOCAL / f"GSE245310_{role}.h5ad" for role in ("query", "reference")]
    if rebuild or not all(path.exists() for path in files):
        prepare(cap)
        return
    if not receipt.is_file() or json.loads(receipt.read_text(encoding="utf-8")) != manifest(cap):
        raise ValueError("公开分区或抽样参数已改变。使用 --rebuild 从校验后的原始文件重建。")


def prepare(cap):
    if cap < 1:
        raise ValueError("每样本上限必须为正数")
    meta = pd.read_csv(fetch("meta"), sep="\t", index_col=0, dtype=str)
    meta = meta.set_index("cell").rename(columns={
        "time": "stage", "sampleID": "sample", "celltype": "annotation",
    })
    meta["region"] = "DRG"
    with gzip.open(fetch("gene_expr"), "rb") as handle:
        columns = next(handle).decode().strip().split("\t")
        positions, obs = select_cells(meta, columns, cap)
        genes, indices, values, offsets = [], [], [], [0]
        for line in handle:
            name, vector = line.split(b"\t", 1)
            counts = np.fromstring(vector, dtype=np.int32, sep="\t")
            if counts.size != len(columns) or counts.min() < 0:
                raise ValueError("公共矩阵行宽或计数异常")
            subset = counts[positions]
            nonzero = np.flatnonzero(subset).astype(np.int32)
            indices.append(nonzero)
            values.append(subset[nonzero])
            offsets.append(offsets[-1] + len(nonzero))
            genes.append(name.decode())
            if len(genes) % 5000 == 0:
                print(f"已读取 {len(genes)} 个基因", flush=True)
    counts = sparse.csc_matrix(
        (np.concatenate(values), np.concatenate(indices), offsets), shape=(len(obs), len(genes))
    )
    del values, indices
    for name, samples in [("query", QUERY), ("reference", REFERENCE)]:
        mask = obs["sample"].isin(samples).to_numpy()
        dataset = ad.AnnData(counts[mask].tocsr(), obs=obs.loc[mask], var=pd.DataFrame(index=genes))
        dataset.uns["source"] = {
            "accession": "GSE245310", "assay": "snRNA-seq", "organism": "human",
            "seed": SEED, "cap": cap, "role": name, "sha256": CHECKSUMS,
        }
        path = LOCAL / f"GSE245310_{name}.h5ad"
        with NamedTemporaryFile(dir=LOCAL, suffix=".h5ad", delete=False) as tmp:
            temporary = Path(tmp.name)
        try:
            dataset.write_h5ad(temporary, compression="lzf")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        print(path.name, dataset.shape, flush=True)
    save_receipt(LOCAL / "GSE245310_manifest.json", manifest(cap))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cap", type=int, default=1800, help="每个样本随机抽取的细胞核数上限")
    prepare(parser.parse_args().cap)
