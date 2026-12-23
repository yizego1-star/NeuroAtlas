"""Read raw RNA matrices and audit annotations before merging gene symbols or filtering."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import anndata as ad
import h5py
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.io import mmread

from intake import GEX, mex_file, open_text


def sha256(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def stage_key(value):
    match = re.fullmatch(r"(CS|GW)(\d+)", value.strip().upper())
    return (match[1], int(match[2])) if match else (value, 0)


def read_csv(path):
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    if "cell_id" not in frame:
        raise ValueError("注释 CSV 缺少 cell_id")
    if "Unnamed: 0" in frame and not frame["Unnamed: 0"].equals(frame["cell_id"]):
        raise ValueError("注释首列与 cell_id 不一致")
    return frame.set_index("cell_id")


def align_metadata(index, meta, defaults):
    if not index.is_unique or not meta.index.is_unique or "" in index or "" in meta.index:
        raise ValueError("细胞条形码为空或有重复，多样本请先添加样本前缀")
    missing = meta.index.difference(index)
    if len(missing):
        raise ValueError(f"注释中的 {len(missing)} 个条形码不在矩阵内")
    meta = meta.copy()
    for name, alias in [("leiden", "cluster"), ("cell_type_RNA", "annotation")]:
        if name in meta:
            if alias in meta and not meta[name].astype(str).equals(meta[alias].astype(str)):
                raise ValueError(f"注释字段 {name} 与 {alias} 冲突")
            meta[alias] = meta[name]
    for name in ("sample", "stage", "region", "donor", "cluster", "annotation", "predict_doublet"):
        if name not in meta:
            meta[name] = ""
        values = meta[name].astype("string").fillna("").str.strip()
        if default := defaults.get(name):
            if (values.ne("") & values.ne(default)).any():
                raise ValueError(f"{name} 与指定来源不符")
            values = values.replace("", default)
        meta[name] = values.astype(str)
    if (meta[["stage", "region", "sample"]] == "").any(axis=None):
        raise ValueError("每行必须提供 sample、stage 和 region")
    if (meta.groupby("sample")[["stage", "donor"]].nunique() > 1).any(axis=None):
        raise ValueError("同一样本对应多个时期或供体，请检查来源")
    flags = meta["predict_doublet"].str.lower()
    if not flags.isin(["false", "true", "0", "1", ""]).all():
        raise ValueError("predict_doublet 必须为 True、False、1、0 或空")
    meta["doublet"] = flags.isin(["true", "1"])
    spatial = {"section", "x_um", "y_um"}
    if {"x_um", "y_um"} & set(meta):
        if not spatial <= set(meta) or meta.section.isna().any() or meta.section.astype(str).str.strip().eq("").any():
            raise ValueError("空间坐标需要完整的 section、x_um、y_um")
        for axis in ("x_um", "y_um"):
            meta[axis] = pd.to_numeric(meta[axis])
            if not np.isfinite(meta[axis]).all():
                raise ValueError("空间坐标含缺失值或非有限数")
    return meta


def raw_counts(matrix):
    if sparse.issparse(matrix):
        if matrix.format == "coo":
            original_nnz = matrix.nnz
            matrix = matrix.tocsr()
            if matrix.nnz != original_nnz:
                raise ValueError("矩阵含重复坐标")
        matrix.check_format(full_check=True)
        matrix.sort_indices()
        if not matrix.has_canonical_format:
            raise ValueError("矩阵含重复坐标")
    matrix = sparse.csr_matrix(matrix)
    data = matrix.data
    if (not np.isfinite(data).all() or (data < 0).any() or (data > 2**31 - 1).any()
            or not np.equal(data, np.floor(data)).all()):
        raise ValueError("需要非负整数 RNA 原始计数，请检查 H5AD counts 层")
    matrix.eliminate_zeros()
    return matrix.astype(np.int64, copy=False)


@dataclass
class Cohort:
    counts: sparse.csr_matrix
    genes: pd.Index
    obs: pd.DataFrame
    source: dict

    def select(self, mask):
        return Cohort(self.counts[mask], self.genes, self.obs.loc[mask].copy(), self.source)


def assemble(matrix, symbols, barcodes, metadata, source, defaults=None):
    matrix = raw_counts(matrix)
    index = pd.Index(barcodes, dtype=str)
    if matrix.shape != (len(index), len(symbols)) or not len(symbols) or not len(metadata):
        raise ValueError("RNA 矩阵与条形码、特征或注释维度不符")
    obs = align_metadata(index, metadata, defaults or {})
    obs["matrix_row"] = index.get_indexer(obs.index) + 1
    if not obs.index.equals(index):
        matrix = matrix[index.get_indexer(obs.index)]
    # Check the number of feature rows before duplicate symbols are merged.
    for name, values in [("total_counts", matrix.sum(axis=1).A1), ("n_genes_by_counts", np.diff(matrix.indptr))]:
        if name in obs and not np.array_equal(pd.to_numeric(obs[name]).to_numpy(), values):
            raise ValueError(f"原始矩阵与注释 {name} 不一致")
        obs[name] = values
    genes = pd.Index(symbols, dtype=str).str.strip().str.upper()
    if "" in genes or genes.isna().any():
        raise ValueError("存在空基因符号")
    if not genes.is_unique:
        codes, unique = pd.factorize(genes)
        projection = sparse.csr_matrix(
            (np.ones(len(codes), dtype=np.int64), (np.arange(len(codes)), codes)),
            shape=(len(codes), len(unique)),
        )
        matrix = (matrix @ projection).tocsr()
        matrix.sort_indices()
        genes = pd.Index(unique)
    mt = genes.str.startswith("MT-")
    obs["mt_pct"] = (100 * matrix[:, mt].sum(axis=1).A1 / np.maximum(1, obs.total_counts)) if mt.any() else np.nan
    return Cohort(matrix, genes, obs, {
        **source, "barcodes": len(index), "annotated": len(obs), "features": len(symbols),
        "symbols": len(genes), "mt_measured": bool(mt.any()),
    })


def read_tenx(path):
    if path.is_dir():
        files = [mex_file(path, name) for name in ("features.tsv", "barcodes.tsv", "matrix.mtx")]
        with open_text(files[0]) as handle:
            features = [line.rstrip("\n").split("\t") for line in handle]
        if any(len(row) < 3 for row in features):
            raise ValueError("需要包含特征类型的 10x features.tsv")
        genes = np.array([row[1] for row in features])
        gex = np.array([row[2].strip() == GEX for row in features])
        with open_text(files[1]) as handle:
            barcodes = [line.strip() for line in handle]
        matrix = raw_counts(mmread(files[2], spmatrix=True).T)
    else:
        files = [path]
        with h5py.File(path, "r") as handle:
            group = handle["matrix"]
            barcodes = group["barcodes"].asstr()[:]
            genes = group["features/name"].asstr()[:]
            gex = group["features/feature_type"].asstr()[:] == GEX
            shape = tuple(reversed(group["shape"][:]))
            values, indices, offsets = [group[name][:] for name in ("data", "indices", "indptr")]
            if len(indices) != len(values) or offsets[-1] != len(values):
                raise ValueError("10x 稀疏矩阵列指针无效")
            matrix = raw_counts(sparse.csr_matrix((values, indices, offsets), shape=shape))
    if len(gex) != len(genes) or matrix.shape != (len(barcodes), len(genes)) or not gex.any():
        raise ValueError("10x RNA 特征或条形码与矩阵不匹配")
    return matrix[:, gex], genes[gex], barcodes, {file.name: sha256(file) for file in files}


def load_counts(path, annotation=None, defaults=None, layer=None):
    path = Path(path)
    source = {"file": path.name}
    meta = None
    if path.suffix == ".h5ad":
        data = ad.read_h5ad(path)
        layer = layer or ("counts" if "counts" in data.layers else "X")
        matrix = data.X if layer == "X" else data.layers[layer]
        symbols = data.var.get("gene_symbols", data.var_names)
        if "feature_types" in data.var:
            gex = data.var["feature_types"].eq(GEX).to_numpy()
            matrix, symbols = matrix[:, gex], np.asarray(symbols)[gex]
        barcodes, meta = data.obs_names, data.obs
        source.update({"layer": layer, "sha256": {path.name: sha256(path)}})
        if "source" in data.uns and isinstance(data.uns["source"], dict):
            for key in ("accession", "role", "assay", "organism", "seed", "cap"):
                if key in data.uns["source"]:
                    source[key] = str(data.uns["source"][key])
    else:
        if layer:
            raise ValueError("--layer 仅适用于 H5AD")
        matrix, symbols, barcodes, source["sha256"] = read_tenx(path)
    if annotation:
        extra = read_csv(annotation)
        if meta is not None:
            if not meta.index.is_unique or not extra.index.isin(meta.index).all():
                raise ValueError("外部注释和 H5AD 条形码不匹配")
            embedded = meta.loc[extra.index]
            for key in ("sample", "donor", "region", "stage", "total_counts", "n_genes_by_counts", "predict_doublet"):
                if key not in embedded:
                    continue
                if key in extra:
                    old = embedded[key].astype("string").fillna("").str.strip()
                    new = extra[key].str.strip()
                    both = old.ne("") & new.ne("")
                    if key in {"total_counts", "n_genes_by_counts"}:
                        same = pd.to_numeric(old[both]).eq(pd.to_numeric(new[both]))
                    else:
                        same = old[both].str.casefold().eq(new[both].str.casefold())
                    if not same.all():
                        raise ValueError(f"H5AD 与外部注释的 {key} 不一致")
                    extra[key] = new.mask(new.eq(""), old)
            extra = extra.join(embedded[embedded.columns.difference(extra.columns)])
        meta = extra
        source["annotation_sha256"] = sha256(annotation)
    if meta is None:
        meta = pd.DataFrame(index=pd.Index(barcodes, dtype=str))
    return assemble(matrix, symbols, barcodes, meta, source, defaults)


def quality_control(data, min_umi, min_genes, max_mt):
    if min_umi < 1 or min_genes < 1 or not 0 <= max_mt <= 100:
        raise ValueError("UMI、基因数阈值应为正，线粒体上限应在 0–100 之间")
    obs = data.obs
    failed = pd.DataFrame({
        "low_umi": obs.total_counts < min_umi,
        "low_genes": obs.n_genes_by_counts < min_genes,
        "high_mt": obs.mt_pct > max_mt,
        "doublet": obs.doublet,
    })
    keep = ~failed.any(axis=1)
    qc = {
        "before": len(obs), "after": int(keep.sum()), "reasons": failed.sum().astype(int).to_dict(),
        "doublet_unknown": int(obs.predict_doublet.eq("").sum()), "samples": [],
    }
    for (sample, stage, region), rows in obs.groupby(["sample", "stage", "region"]):
        qc["samples"].append({
            "sample": sample, "stage": stage, "region": region, "before": len(rows),
            "after": int(keep.loc[rows.index].sum()), "median_umi": float(rows.total_counts.median()),
            "median_genes": float(rows.n_genes_by_counts.median()),
            "median_mt": None if rows.mt_pct.isna().all() else round(float(rows.mt_pct.median()), 3),
        })
    if keep.sum() < 4:
        raise ValueError("质控后不足 4 枚细胞，无法构造邻接图")
    return data.select(keep.to_numpy()), qc
