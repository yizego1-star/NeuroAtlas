"""Blind clustering, disjoint reference projection and exploratory RNA contrasts."""

from collections import Counter

import igraph as ig
import leidenalg
import numpy as np
from scipy import sparse, stats
from scipy.spatial import cKDTree
from sklearn.decomposition import PCA
from sklearn.neighbors import NearestNeighbors
from sklearn.utils.sparsefuncs import mean_variance_axis

from cohort import stage_key

SEED = 12020


def frequencies(labels, limit=None):
    return dict(Counter(str(value) for value in labels if value).most_common(limit))


def normalize(counts):
    cp10k = counts.astype(np.float32)
    cp10k.data *= np.repeat(1e4 / counts.sum(axis=1).A1, np.diff(counts.indptr))
    return cp10k


def embed(counts, genes, query=None):
    # Fit selection and principal axes on the training matrix only.
    log = normalize(counts).log1p()
    _, variance = mean_variance_axis(log, axis=0)
    valid = (variance > 1e-8) & ~genes.str.startswith("MT-")
    selected = np.flatnonzero(valid)
    selected = selected[np.argsort(-variance[selected], kind="stable")[:2000]]
    components = min(30, len(selected) - 1, counts.shape[0] - 1)
    if components < 2:
        raise ValueError("RNA 矩阵内可变基因或细胞不足")
    pca = PCA(n_components=components, svd_solver="arpack", random_state=SEED)
    coords = pca.fit_transform(log[:, selected])
    if query is None:
        return coords, len(selected)
    return coords, pca.transform(normalize(query).log1p()[:, selected])


def cluster_cells(data, resolution):
    if not np.isfinite(resolution) or resolution <= 0:
        raise ValueError("Leiden 分辨率须为正数")
    coords, n_genes = embed(data.counts, data.genes)
    k = min(15, len(coords) - 1)
    distances, neighbors = NearestNeighbors(n_neighbors=k).fit(coords).kneighbors()
    scale = np.maximum(distances[:, -1], 1e-6)
    edges = sparse.csr_matrix(
        (np.exp(-np.square(distances / scale[:, None])).ravel(), neighbors.ravel(),
         np.arange(0, len(coords) * k + 1, k)), shape=(len(coords), len(coords))
    )
    edges = edges.maximum(edges.T)
    upper = sparse.triu(edges).tocoo()
    graph = ig.Graph(n=len(coords), edges=list(zip(upper.row, upper.col)), directed=False)
    partition = leidenalg.find_partition(
        graph, leidenalg.RBConfigurationVertexPartition, weights=upper.data.tolist(),
        resolution_parameter=resolution, seed=SEED, n_iterations=-1,
    )
    labels = np.array([str(i) for i in partition.membership])
    return labels, coords, edges, {
        "method": "log1p(CP10k) · PCA · kNN · Leiden", "seed": SEED, "variable_genes": n_genes,
        "pcs": coords.shape[1], "k": k, "resolution": resolution, "sizes": frequencies(labels),
    }


def comparison_groups(labels, coords, edges, group):
    inside = labels == group
    center = coords[inside].mean(axis=0)
    outgoing = edges[inside].sum(axis=0).A1
    candidates = []
    for name in sorted(set(labels) - {group}):
        other = labels == name
        distance = float(np.linalg.norm(center - coords[other].mean(axis=0)))
        candidates.append((not outgoing[other].any(), distance, name))
    return [name for _, _, name in sorted(candidates)[:2]]


def spatial_context(obs, labels, signals):
    """Describe local neighbors only within registered sections. No cross-section distances."""
    summaries = {str(key): [] for key in set(labels)}
    if "x_um" not in obs:
        return summaries
    for (sample, stage, region, section), idx in obs.groupby(["sample", "stage", "region", "section"]).indices.items():
        if len(idx) < 2:
            continue
        coords = obs.iloc[idx][["x_um", "y_um"]].to_numpy()
        distances, positions = cKDTree(coords).query(coords, k=2)
        if (distances[:, 1] == 0).any():
            raise ValueError("同一切片存在重合坐标，请核对单细胞配准")
        for key in sorted(set(labels[idx])):
            selected = labels[idx] == key
            nearest = idx[positions[selected, 1]]
            summaries[str(key)].append({
                "sample": sample, "stage": stage, "region": region, "section": str(section),
                "n": int(selected.sum()), "median_um": round(float(np.median(distances[selected, 1])), 3),
                "nearest_groups": frequencies(labels[nearest]),
                "nearest_neurogenic": int(signals.mid[nearest].sum()),
            })
    return summaries


def match_reference(data, reference):
    obs, ref = data.obs, reference.obs
    if data.source.get("organism", "human") != reference.source.get("organism", "human"):
        raise ValueError("参考和分析集物种不一致")
    if data.source.get("sha256") and data.source["sha256"] == reference.source.get("sha256"):
        raise ValueError("参考和分析集使用同一矩阵")
    if set(obs["sample"]) & set(ref["sample"]):
        raise ValueError("分析集与参考集有相同 sample，拒绝自映射")
    if (set(obs.donor) & set(ref.donor)) - {""}:
        raise ValueError("分析集和参考集含相同供体")
    if ref.annotation.eq("").any():
        raise ValueError("参考集必须逐细胞提供 annotation")
    shared = data.genes.intersection(reference.genes)
    if len(shared) < 50:
        raise ValueError("参考集与目标共同基因少于 50，无法可靠投影")
    train = reference.counts[:, reference.genes.get_indexer(shared)]
    query = data.counts[:, data.genes.get_indexer(shared)]
    if (train.sum(axis=1).A1 == 0).any() or (query.sum(axis=1).A1 == 0).any():
        raise ValueError("存在共同基因全零的细胞，请核对基因符号")
    ref_pc, query_pc = embed(train, shared, query)
    predicted = np.full(len(obs), "", dtype=object)
    votes = np.zeros(len(obs))
    eligible = np.zeros(len(obs), dtype=bool)
    stage_stats = []
    for (stage, region), positions in obs.groupby(["stage", "region"]).indices.items():
        selected = (ref.stage.eq(stage) & ref.region.eq(region)).to_numpy()
        n = int(selected.sum())
        row = {"stage": stage, "region": region, "reference": n, "query": len(positions), "accepted": 0}
        stage_stats.append(row)
        if n < 16 or not stage_key(stage)[1] or region in {"未知", "待核对", "unknown"}:
            continue
        eligible[positions] = True
        targets = ref.annotation.to_numpy()[selected]
        model = NearestNeighbors(n_neighbors=15).fit(ref_pc[selected])
        baseline = model.kneighbors()[0][:, -1]
        cutoff = np.quantile(baseline, 0.99)
        distances, indices = model.kneighbors(query_pc[positions])
        for pos, neighbors, distance in zip(positions, indices, distances[:, -1]):
            label, count = Counter(targets[neighbors]).most_common(1)[0]
            if distance <= cutoff and count >= 9:
                predicted[pos] = label
                votes[pos] = count / 15
                row["accepted"] += 1
    # Query annotations are read only for this audit, never used as features or training labels.
    truth = obs.annotation.to_numpy()
    check = (predicted != "") & (truth != "")
    audit = []
    for low, high in [(0.6, 0.8), (0.8, 1.01)]:
        mask = check & (votes >= low) & (votes < high)
        audit.append({
            "min_vote": low, "n": int(mask.sum()),
            "agree": int((predicted[mask] == truth[mask]).sum()),
        })
    by_label = []
    for label in sorted(set(truth[eligible]) - {""}):
        known = eligible & (truth == label)
        assigned = check & (predicted == label)
        by_label.append({
            "label": label, "known": int(known.sum()), "assigned": int(assigned.sum()),
            "correct": int((assigned & known).sum()), "abstained": int((known & ~check).sum()),
        })
    data.obs["reference_vote"] = votes
    return predicted, eligible, {
        "source": reference.source, "shared_genes": len(shared), "eligible": int(eligible.sum()),
        "accepted": int((predicted != "").sum()), "stages": stage_stats, "agreement": audit,
        "by_label": by_label,
        "same_study": bool(data.source.get("accession") and
                           data.source.get("accession") == reference.source.get("accession")),
    }


def paired_pseudobulk(data, inside, outside):
    """One contrast per named donor, using only matched sample × region strata."""
    differences = {}
    for (donor, sample, region), idx in data.obs.groupby(["donor", "sample", "region"]).indices.items():
        first, second = idx[inside[idx]], idx[outside[idx]]
        if not donor or min(len(first), len(second)) < 5:
            continue
        def log_cpm(rows):
            total = data.counts[rows].sum(axis=0).A1
            return np.log2(1 + 1e6 * total / total.sum())
        differences.setdefault(donor, []).append(log_cpm(first) - log_cpm(second))
    if len(differences) < 3:
        return len(differences), None, None
    effects = np.stack([np.mean(values, axis=0) for values in differences.values()])
    average = effects.mean(axis=0)
    error = effects.std(axis=0, ddof=1) / np.sqrt(len(effects))
    t = np.divide(average, error, out=np.zeros_like(average), where=error > 0)
    p = stats.t.sf(abs(t), len(effects) - 1) * 2
    return len(differences), average, stats.false_discovery_control(p, method="bh")


def contrast(data, cp10k, labels, name, other, panel):
    inside = labels == name
    outside = labels == other
    first, second = cp10k[inside], cp10k[outside]
    n, m = first.shape[0], second.shape[0]
    rate = np.bincount(first.indices, minlength=first.shape[1]) / n
    background = np.bincount(second.indices, minlength=second.shape[1]) / m
    mean_a, mean_b = first.mean(axis=0).A1, second.mean(axis=0).A1
    fold = np.log2((mean_a + 0.1) / (mean_b + 0.1))
    donors, effect, adjusted = paired_pseudobulk(data, inside, outside)
    # Rank effect sizes separately from candidate identity. A tiny isolated signal is not a marker.
    order = np.argsort(-(rate - background) * np.maximum(fold, 0), kind="stable")
    top = [i for i in order if rate[i] >= 0.1 and rate[i] > background[i] and fold[i] > 0][:20]
    def entry(i):
        return {
            "gene": str(data.genes[i]), "fraction": float(rate[i]), "other": float(background[i]),
            "mean": float(mean_a[i]), "other_mean": float(mean_b[i]), "log2fc": float(fold[i]),
            "paired_effect": None if effect is None else float(effect[i]),
            "q": None if adjusted is None else float(adjusted[i]),
        }
    return {
        "group": other, "n": m, "paired_donors": donors,
        "shared_samples": sorted(set(data.obs["sample"][inside]) & set(data.obs["sample"][outside])),
        "top": [entry(i) for i in top],
        "panel": [entry(i) for i in data.genes.get_indexer(panel) if i >= 0],
    }
