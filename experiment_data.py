"""Import user-selected RNA counts. Analysis objects live only in the service process."""

import csv
import gzip
import hashlib
import json
import re
from uuid import uuid4

import h5py
import numpy as np
import pandas as pd
from anndata.io import read_elem
from scipy import sparse

from cohort import assemble, read_csv, read_tenx, sha256, stage_key
from intake import GEX

MAX_CELLS = 250_000
MAX_GENES = 100_000
MAX_ENTRIES = 90_000_000
FIELDS = {
    "annotation": "细胞类型",
    "cluster": "原始簇",
    "stage": "发育时期",
    "region": "取材部位",
    "sample": "样本",
    "donor": "供体",
}
NEURON = ("TUBB3", "STMN2", "ELAVL3", "DCX", "SNAP25")
SENSORY = ("POU4F1", "ISL1", "PRPH")
ALIASES = {
    "annotation": ("cell_type_RNA", "cell_type", "celltype", "cell_type_annotation"),
    "cluster": ("leiden", "seurat_clusters", "louvain"),
    "sample": ("sample_id", "sampleID", "orig.ident"),
    "donor": ("donor_id", "embryo", "embryo_id"),
    "region": ("tissue", "tissue_type", "dissection_part"),
    "stage": ("development_stage",),
}
AUX = {"total_counts", "n_genes_by_counts", "predict_doublet"}
META = set(FIELDS) | AUX | {a for aliases in ALIASES.values() for a in aliases}
MEX = ("features.tsv", "barcodes.tsv", "matrix.mtx")
GENE = re.compile(r"[A-Z0-9][A-Z0-9._-]{0,63}")
SENSITIVE = re.compile(
    r"(?i)(?:[ACGTN]{12,}(?:-\d+)?|sk-[\w-]{8,}|bearer\s+\S+|(?:/Users/|/home/|/private/|https?://)|\S+@\S+)"
)


class InputError(ValueError):
    """Import problems safe to show to the person who selected the file."""


def plain_label(value, size=80):
    return (
        isinstance(value, str)
        and 0 < len(value.strip()) <= size
        and value.isprintable()
        and not SENSITIVE.search(value)
    )


def matrix_files(names, annotation):
    """Accept a single matrix or one complete 10x trio. No archive extraction."""
    if not names or len(names) > 4 or len(set(names)) != len(names):
        raise InputError("请选择一个矩阵，或同时选择 10x 的三个文件，文件名不能重复。")
    if annotation and (annotation not in names or not annotation.lower().endswith(".csv")):
        raise InputError("附加注释请选择带有 cell_id 的 CSV 文件。")
    inputs = [n for n in names if n != annotation]
    if len(inputs) == 1 and inputs[0].lower().endswith((".h5ad", ".h5", ".csv", ".tsv")):
        return inputs[0]
    if len(inputs) == 3 and {x.removesuffix(".gz") for x in inputs} == set(MEX):
        return "10x"
    raise InputError(
        "支持 H5AD、10x H5、CSV、TSV 或完整的 matrix.mtx、features.tsv、barcodes.tsv（可带 .gz）。"
    )


def dimensions(shape, entries):
    if (
        len(shape) != 2
        or not 0 < shape[0] <= MAX_CELLS
        or not 0 < shape[1] <= MAX_GENES
        or not 0 <= entries <= MAX_ENTRIES
    ):
        raise InputError(
            "矩阵为空或超出本机容量。最多 25 万行细胞、10 万列特征、9000 万个存储值，请先分样本导入。"
        )


def check_h5(h):
    # Uploaded files cannot reference data elsewhere on the host.
    # Returning a non-None value stops h5py visitation without exceptions crossing C callbacks.
    def check_link(_, link):
        if not isinstance(link, h5py.HardLink):
            return "请使用不含外部链接或软链接的独立 HDF5 文件。"
        return None

    def check_node(_, node):
        if isinstance(node, h5py.Dataset):
            if node.is_virtual or node.external or node.nbytes > 800_000_000:
                return "HDF5 中存在外部数据或过大的数组，请导出独立计数矩阵。"
            for i in range(node.id.get_create_plist().get_nfilters()):
                if node.id.get_create_plist().get_filter(i)[0] not in {1, 2, 3, 4, 5, 6, 32000}:
                    return "请用 gzip 或无压缩格式重新导出 HDF5。"
        return None

    problem = h.visititems_links(check_link) or h.visititems(check_node)
    if problem:
        raise InputError(problem)


def _frame(group, keys, length):
    idx = group.attrs.get("_index", "_index")
    if idx not in group or len(group[idx]) != length:
        raise InputError("H5AD 的细胞或基因索引与计数维度不符。")
    index = pd.Index(read_elem(group[idx]), dtype=str)
    return pd.DataFrame({k: read_elem(group[k]) for k in keys if k in group}, index=index)


def _h5ad(path, layer):
    with h5py.File(path, "r") as h:
        check_h5(h)
        options = {"counts": "layers/counts", "X": "X", "raw": "raw/X"}
        layer = layer or ("counts" if "layers/counts" in h else "X")
        key = options[layer]
        if key not in h:
            raise InputError(f"文件没有 {key}。请核实原始计数所在层。")
        node = h[key]
        if isinstance(node, h5py.Group):
            shape = tuple(int(x) for x in node.attrs["shape"])
            dimensions(shape, node["data"].size)
            if node.attrs.get("encoding-type") not in ("csr_matrix", "csc_matrix"):
                raise InputError("需要 CSR、CSC 或稠密的 RNA 计数。")
        else:
            shape = node.shape
            dimensions(shape, node.size)
        obs = _frame(h["obs"], META, shape[0])
        var = _frame(
            h["raw/var" if layer == "raw" else "var"],
            ["gene_symbols", "gene_name", "feature_name", "feature_types"],
            shape[1],
        )
        matrix = read_elem(node)
        if sparse.issparse(matrix):
            matrix.check_format(full_check=True)
        symbols = next((var[g] for g in ("gene_symbols", "gene_name", "feature_name") if g in var), var.index)
        if "feature_types" in var:
            keep = var.feature_types.eq(GEX).to_numpy()
            matrix, symbols = matrix[:, keep], np.asarray(symbols)[keep]
        return matrix, symbols, obs.index, obs, key


def _tenx(path):
    if path.is_dir():
        file = next(path.glob("matrix.mtx*"))
        with (gzip.open if file.suffix == ".gz" else open)(file, "rt") as f:
            line = next(line for line in f if not line.startswith("%"))
            genes, cells, n = map(int, line.split())
            dimensions((cells, genes), n)
    else:
        with h5py.File(path, "r") as h:
            check_h5(h)
            if "matrix" not in h:
                raise InputError("此 H5 缺少 10x matrix，请选择过滤后的 10x H5 或 H5AD。")
            g = h["matrix"]
            dimensions(tuple(reversed(g["shape"][:])), g["data"].size)
    matrix, symbols, cells, _ = read_tenx(path)
    return matrix, symbols, cells, pd.DataFrame(index=pd.Index(cells, dtype=str)), "10x RNA"


def _text(path):
    sep = "\t" if path.suffix.lower() == ".tsv" else ","
    if path.stat().st_size > 128 * 1024**2:
        raise InputError("文本表最多 128 MB。大矩阵请使用稀疏 H5AD 或 10x。")
    with path.open(encoding="utf-8-sig", newline="") as f:
        names = next(csv.reader(f, delimiter=sep))
    if len(set(names)) != len(names) or any(not n.strip() for n in names):
        raise InputError("列名为空或重复。请用唯一的基因名和 cell_id 列。")
    if not names or names[0] not in {"cell_id", "gene", "gene_id"}:
        raise InputError("计数表首列应为 cell_id（每行一个细胞）或 gene（每行一个基因）。请使用 UTF-8 编码。")
    frame = pd.read_csv(path, sep=sep, keep_default_na=False, dtype=str, encoding="utf-8-sig")
    if frame.shape[1] != len(names) or not isinstance(frame.index, pd.RangeIndex):
        raise InputError("表头与数据列数不一致，请检查分隔符和引号。")
    frame = frame.set_index(names[0])
    if names[0] != "cell_id":
        frame = frame.T
        meta = pd.DataFrame(index=frame.index)
    else:
        meta = frame.loc[:, [c for c in frame if c in META]].copy()
        frame = frame.drop(columns=meta.columns)
    if frame.shape[1] == 0:
        raise InputError("计数表中没有基因列。注释表需要搭配表达矩阵。")
    dimensions(frame.shape, frame.size)
    try:
        matrix = frame.to_numpy(dtype=np.float64)
    except ValueError:
        raise InputError("基因列中有非数字或空值。把其他文字列移至注释 CSV，仅保留非负整数计数。") from None
    return matrix, frame.columns, frame.index, meta, "计数表"


def _canonical(meta):
    result = pd.DataFrame(index=meta.index.astype(str))
    for k in [*FIELDS, *AUX]:
        present = [x for x in (k, *ALIASES.get(k, ())) if x in meta]
        if present:
            v = meta[present[0]].astype("string").fillna("").str.strip()
            if k in ("cluster", "annotation"):
                alias = ALIASES[k][0]
                if (
                    k in meta
                    and alias in meta
                    and not v.equals(meta[alias].astype("string").fillna("").str.strip())
                ):
                    raise InputError(f"{k} 与 {alias} 不一致，请明确使用哪个分组。")
            result[k] = v.to_numpy(dtype=str)
    return result


def metadata(meta, additional, options):
    if not meta.index.is_unique or meta.index.isna().any() or (meta.index.str.strip() == "").any():
        raise InputError("细胞编号有重复或为空。多样本请添加样本前缀。")
    meta = _canonical(meta)
    if additional:
        if additional.stat().st_size > 64 * 1024**2:
            raise InputError("附加注释最多 64 MB。")
        with additional.open(encoding="utf-8-sig", newline="") as handle:
            columns = next(csv.reader(handle))
        if len(set(columns)) != len(columns):
            raise InputError("附加注释列名重复。")
        if "cell_id" not in columns:
            raise InputError("附加注释的 CSV 需要 cell_id 列，以便和矩阵逐行配对。")
        ext = _canonical(read_csv(additional))
        if not ext.index.is_unique or not ext.index.isin(meta.index).all() or not len(ext):
            raise InputError("注释中的 cell_id 必须唯一并且全部出现在矩阵中。")
        meta = meta.loc[ext.index].copy()
        for name in ext:
            if name in meta:
                both = meta[name].ne("") & ext[name].ne("")
                if not meta.loc[both, name].equals(ext.loc[both, name]):
                    raise InputError(f"矩阵和注释的 {name} 存在冲突，请先核对。")
                meta[name] = ext[name].mask(ext[name].eq(""), meta[name])
            else:
                meta[name] = ext[name]
    for key in ("sample", "stage", "region"):
        user = options.get(key, "")
        if key not in meta:
            meta[key] = ""
        if user and not meta[key].isin(["", user]).all():
            raise InputError(f"手填的{FIELDS[key]}与文件中的记录不一致。")
        meta[key] = meta[key].replace("", user or "未提供")
    # Missing samples may span stages. They must never be used as matched replicates.
    unknown = meta["sample"].eq("未提供")
    if unknown.any():
        donor = meta.get("donor", "")
        meta.loc[unknown, "sample"] = ("未提供·" + meta["stage"] + "·" + donor)[unknown]
    return meta


def load(folder, names, annotation="", options=None):
    options = options or {}
    chosen = matrix_files(names, annotation)
    path = folder if chosen == "10x" else folder / chosen
    layer = options.get("layer", "")
    if layer and path.suffix.lower() != ".h5ad":
        raise InputError("仅 H5AD 可选计数层。")
    if chosen == "10x" or path.suffix.lower() == ".h5":
        values = _tenx(path)
    elif path.suffix.lower() == ".h5ad":
        values = _h5ad(path, layer)
    else:
        values = _text(path)
    matrix, genes, cells, frame, key = values
    meta = metadata(frame, folder / annotation if annotation else None, options)
    fingerprints = {name: sha256(folder / name) for name in sorted(names)}
    source = {"layer": key, "hashes": fingerprints}
    try:
        data = assemble(matrix, genes, cells, meta, source)
    except (TypeError, ValueError) as exc:
        if str(exc).startswith(
            (
                "需要非负整数",
                "同一样本",
                "细胞条形码",
                "RNA 矩阵",
                "存在空基因",
                "predict_doublet",
                "原始矩阵",
                "矩阵含重复",
            )
        ):
            raise InputError(str(exc) + "。H5AD 可手选 counts、X 或 raw/X。") from None
        raise InputError("矩阵与细胞注释校验失败，请核对原始计数、条码与字段类型。") from None
    return data


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def group_info(data):
    """Only group sizes, never row identifiers or names of people/samples, are model-visible."""
    groups, local_labels = {}, {}
    for key in FIELDS:
        values = data.obs[key].replace("", "未提供")
        if key == "sample":
            values = values.where(~values.str.startswith("未提供·"), "未提供")
        data.obs[key] = values
        counts = values.value_counts()
        real = [s for s in counts.index if s != "未提供"]
        if not real:
            continue
        if len(real) > 200:
            continue
        if key == "stage":
            real.sort(key=stage_key)
        labels = {}
        prefix = {"sample": "S", "donor": "D"}.get(key, "组")
        for i, v in enumerate(real, 1):
            if key in ("donor", "sample") or not plain_label(v, 64) or v in data.obs.index or v == "*":
                labels[v] = f"{prefix}{i}"
            else:
                labels[v] = v
        if len(set(labels.values())) < len(real):
            labels = {v: f"组{i}" for i, v in enumerate(real, 1)}
        if key in ("sample", "donor"):
            local_labels[key] = {alias: value for value, alias in labels.items()}
        if "未提供" in counts:
            labels["未提供"] = "未提供"
        data.obs[key] = values.map(labels).astype(str)
        groups[key] = {label: int(counts[v]) for v, label in labels.items()}
    return groups, local_labels


class Dataset:
    def __init__(self, data, source, name, options):
        self.id = uuid4().hex[:16]
        self.name = name
        self.origin = source
        self.loaded = data.source["annotated"]
        zero = data.obs.total_counts.eq(0)
        doublet = data.obs.doublet
        keep = ~(zero | doublet)
        if not keep.any():
            raise InputError("没有可分析的细胞。全部计数为零或均标记为双细胞。")
        self.data = data if keep.all() else data.select(keep.to_numpy())
        self.groups, self.local_labels = group_info(self.data)
        self.can_screen = all(sum(g in data.genes for g in panel) >= 2 for panel in (NEURON, SENSORY))
        self.hint = next((g for g in ("MEGF11", *SENSORY, *NEURON, "NEUROD1", "SOX2") if g in data.genes), "")
        # Row names are unnecessary after alignment.
        self.data.obs.index = pd.RangeIndex(len(self.data.obs))
        self.profile = {
            "cells": len(self.data.obs),
            "genes": len(data.genes),
            "layer": data.source["layer"],
            "barcodes": data.source["barcodes"],
            "matched": self.loaded,
            "excluded": int((~keep).sum()),
            "zero": int(zero.sum()),
            "doublets": int(doublet.sum()),
            "doublet_unknown": int(data.obs.predict_doublet.eq("").sum()),
            "merged": data.source["features"] - len(data.genes),
            "median_umi": float(self.data.obs.total_counts.median()),
            "median_genes": float(self.data.obs.n_genes_by_counts.median()),
            "groups": self.groups,
        }
        self.uid = fingerprint([data.source, options, self.profile])
        self.memory = sum(
            x.nbytes for x in (self.data.counts.data, self.data.counts.indices, self.data.counts.indptr)
        ) + int(self.data.obs.memory_usage(deep=True).sum())

    def describe(self):
        return {
            "id": self.id,
            "fingerprint": self.uid,
            "name": self.name,
            "source": self.origin,
            "profile": self.profile,
            "hashes": self.data.source["hashes"],
            "can_screen": self.can_screen,
            "hint_gene": self.hint,
        }

    def context(self):
        return {
            **self.profile,
            "groups": {k: dict(list(v.items())[:25]) for k, v in self.groups.items()},
            "group_counts": {k: len(v) for k, v in self.groups.items()},
            "public_reference": "GSE245310 背根神经节抽样，单核" if self.origin == "example" else "",
        }
