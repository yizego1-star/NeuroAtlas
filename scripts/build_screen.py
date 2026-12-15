"""Rebuild the offline marker histograms from the three pinned public count matrices."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile

import h5py
import numpy as np
import pandas as pd
from anndata.io import read_elem

from cohort import sha256
from intake import LOCAL
from marker_screen import EXAMPLE, GENES
from public_drg import CHECKSUMS as DRG_HASHES
from public_drg import fetch
from scripts.cohort import SHA256, URL
from scripts.geo import download

CHECKSUMS = {
    "GSE157329_cell_annotate.txt.gz": SHA256,
    "GSE157329_gene_annotate.txt.gz": "f1179a2d5551bed99646477a3e0c5531a12758f46c0d7f53c5edd7c2cfab4e89",
    "GSE157329_raw_counts.mtx.gz": "2651ad3e2070015bbd1984bf17463e5f030e4385d871effdc7aa59396386d9a6",
    "face_all.h5ad": "8ba3de6ac84d75974f49c1ad6a26bdc40632448bafd83d080885e029f3b6a922",
}
FACE_URL = "https://datasets.cellxgene.cziscience.com/0ba987e4-3040-448d-a3db-49e0ea73c80b.h5ad"


def prepare(folder, allow_download):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, expected in CHECKSUMS.items():
        path = folder / name
        if not path.is_file() and allow_download:
            url = FACE_URL if name == "face_all.h5ad" else URL.rsplit("/", 1)[0] + "/" + name
            with NamedTemporaryFile(dir=folder, delete=False) as target:
                temp = Path(target.name)
                try:
                    download(url, target, 1500 * 1024 ** 2 if name.endswith((".h5ad", ".mtx.gz")) else 8 * 1024 ** 2)
                    target.close()
                    if sha256(temp) != expected:
                        raise ValueError(f"{name} 文件版本或完整性不符")
                    temp.replace(path)
                finally:
                    temp.unlink(missing_ok=True)
        elif not path.is_file() or sha256(path) != expected:
            raise ValueError(f"缺少 {name} 或版本不符，请核对文件或用 --download 下载缺失文件。")
    for key, expected in DRG_HASHES.items():
        path = LOCAL / f"GSE245310_{key}.txt.gz"
        if allow_download:
            fetch(key)
        elif not path.is_file() or sha256(path) != expected:
            raise ValueError(f"缺少 {path.name} 或版本不符，请核对文件或用 --download 下载缺失文件。")


def index_genes(symbols):
    good = pd.Index(symbols)
    subset = good.isin(GENES)
    if not good[subset].is_unique:
        raise ValueError("候选基因列重复，需核实基因 ID")
    return np.flatnonzero(subset), good[subset].tolist()


def face_counts(path):
    with h5py.File(path) as h:
        meta = read_elem(h["obs"])
        var = read_elem(h["raw/var"])
        subset, names = index_genes(var.feature_name)
        X = h["raw/X"]
        if X.attrs["encoding-type"] != "csr_matrix" or tuple(X.attrs["shape"]) != (len(meta), len(var)):
            raise ValueError("颅面参考的原始矩阵结构异常")
        lookup = np.full(len(var), -1, dtype=int)
        lookup[subset] = np.arange(len(subset))
        panel = np.zeros((len(meta), len(names)), dtype=np.int32)
        ptr = X["indptr"][:]
        for start in range(0, len(meta), 2000):
            end = min(start + 2000, len(meta))
            span = slice(ptr[start], ptr[end])
            columns = lookup[X["indices"][span]]
            idx = np.flatnonzero(columns >= 0)
            rows = np.searchsorted(ptr[start:end+1] - ptr[start], idx, side="right") - 1
            values = X["data"][span][idx]
            if not (np.equal(values, np.floor(values)) & (values >= 0)).all():
                raise ValueError("颅面参考需要原始计数")
            panel[rows + start, columns[idx]] = values
    return pd.DataFrame(panel, columns=names, index=meta.index), meta


def xu_counts(matrix, cells, genes):
    positions, names = index_genes(genes.gene_short_name)
    lookup = np.full(len(genes) + 1, -1, dtype=int)
    lookup[positions + 1] = np.arange(len(positions))
    panel = np.zeros((len(cells), len(names)), dtype=np.int32)
    totals = np.zeros(len(cells), dtype=np.int64)
    # The full COO array exceeds laptop RAM. Parse complete lines in bounded blocks.
    with gzip.open(matrix, "rb") as stream:
        if not stream.readline().startswith(b"%%MatrixMarket matrix coordinate integer general"):
            raise ValueError("GEO 稀疏矩阵格式异常")
        line = stream.readline()
        while line.startswith(b"%"):
            line = stream.readline()
        nr, nc, nnz = map(int, line.split())
        if (nr, nc) != (len(genes), len(cells)):
            raise ValueError("GEO 行列与注释长度不一致")
        seen = 0
        while chunk := stream.read(16 * 1024 ** 2):
            data = np.fromstring(chunk + stream.readline(), dtype=np.int32, sep=" ").reshape(-1, 3)
            row, col, value = data.T
            if row.min() < 1 or row.max() > nr or col.min() < 1 or col.max() > nc or value.min() <= 0:
                raise ValueError("GEO 计数或坐标越界")
            idx = lookup[row]
            take = idx >= 0
            np.add.at(panel, (col[take] - 1, idx[take]), value[take])
            totals += np.bincount(col - 1, weights=value, minlength=nc).astype(np.int64)
            seen += len(row)
        if seen != nnz:
            raise ValueError("GEO 计数文件截断")
    # GEO's feature table can cover fewer transcripts than the original per-cell metadata.
    # Check the deficit across all columns before using raw counts for detection.
    deficit = cells.total_UMIs.to_numpy() - totals
    correlation = np.corrcoef(totals, cells.total_UMIs)[0, 1]
    print("GEO 逐列 UMI 核验", np.quantile(deficit, [0, .5, .99, 1]), correlation, flush=True)
    if (totals <= 0).any() or (deficit < 0).any() or not correlation > .999 or (deficit / cells.total_UMIs).max() > .05:
        raise ValueError("GEO 矩阵列顺序或计数范围无法核准")
    return pd.DataFrame(panel, index=cells.index, columns=names)


def drg_counts(path, meta):
    wanted = {gene.encode() for gene in GENES}
    with gzip.open(path, "rb") as stream:
        cells = next(stream).decode().strip().split("\t")
        if not meta.index.is_unique or len(cells) != len(meta) or set(cells) != set(meta.index):
            raise ValueError("DRG 条形码与注释不一致")
        columns = {}
        for line in stream:
            key, _, raw = line.partition(b"\t")
            if key not in wanted:
                continue
            counts = np.fromstring(raw, dtype=np.int32, sep="\t")
            if len(counts) != len(cells) or counts.min() < 0 or key.decode() in columns:
                raise ValueError("DRG 原始行宽、基因或计数异常")
            columns[key.decode()] = counts
    return pd.DataFrame(columns, index=cells).loc[meta.index]


def aggregate(panel, stage, unit, label, target):
    """Only export frequencies of 0, 1 and 2+ UMI patterns, without matrix or barcode indices."""
    if not panel.index.is_unique or not panel.columns.is_unique or not set(GENES) <= set(panel):
        raise ValueError("公开面板缺失基因或索引重复")
    columns = (stage, unit, label, target)
    if any(not series.index.equals(panel.index) or series.isna().any() for series in columns):
        raise ValueError("计数与分组标签没有对齐")
    counts = panel[GENES].to_numpy()
    if not np.issubdtype(counts.dtype, np.integer) or (counts < 0).any():
        raise ValueError("需要非负整数计数")
    histogram = defaultdict(Counter)
    for *key, values in zip(*columns, np.minimum(counts, 2)):
        histogram[tuple(key)]["".join(map(str, values))] += 1
    return [[*key, dict(sorted(histogram[key].items()))] for key in sorted(histogram)]


def build(folder):
    cells = pd.read_csv(folder / "GSE157329_cell_annotate.txt.gz", sep="\t", index_col="cell_id")
    genes = pd.read_csv(folder / "GSE157329_gene_annotate.txt.gz", sep="\t")
    panel = xu_counts(folder / "GSE157329_raw_counts.mtx.gz", cells, genes)
    head = cells.loc[cells.dissection_part.str.startswith("head")]
    labels = head.final_annotation
    tg = labels.str.startswith("trigeminal ganglia")
    drg = labels.str.startswith("dorsal root ganglia")
    if not (tg | drg).equals(head["developmental system"].eq("sensory neuron")):
        raise ValueError("感觉类与分支标签不一致")
    target = pd.Series("", index=head.index)
    target.loc[tg] = "TG"
    target.loc[drg] = "DRG"
    xu = aggregate(panel.loc[head.index], head.stage, head.embryo, labels, target)

    meta = pd.read_csv(LOCAL / "GSE245310_meta.txt.gz", sep="\t", index_col=0).set_index("cell")
    panel = drg_counts(LOCAL / "GSE245310_gene_expr.txt.gz", meta)
    sensory = meta.celltype.isin(["nociceptor", "proprioceptor", "mechanoreceptor", "C-LTMR"])
    target = pd.Series("", index=meta.index)
    target.loc[sensory] = "drg"
    lu = aggregate(panel, meta.time, meta.sampleID, meta.celltype, target)

    panel, meta = face_counts(folder / "face_all.h5ad")
    target = pd.Series("", index=meta.index)
    target.loc[meta.subtype.eq("sensory.CNCC")] = "face"
    target.loc[meta.cell_type.eq("neuroplacodal cell")] = "placode"
    face = aggregate(panel, meta.stage, meta.donor_id, meta.subtype, target)
    return {
        "genes": GENES,
        "columns": ["stage", "unit", "label", "target", "histogram"],
        "sources": {
            "xu": {k: v for k, v in CHECKSUMS.items() if k.startswith("GSE")},
            "drg": DRG_HASHES,
            "face": {"face_all.h5ad": CHECKSUMS["face_all.h5ad"]},
        },
        "studies": {"xu": xu, "drg": lu, "face": face},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=LOCAL / "screen", help="Xu and craniofacial data directory")
    parser.add_argument("--download", action="store_true", help="Download missing public files (up to 3 GB)")
    parser.add_argument("--output", type=Path, default=EXAMPLE)
    args = parser.parse_args()
    prepare(args.input, args.download)
    data = build(args.input)
    args.output.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(args.output.name, sha256(args.output))
