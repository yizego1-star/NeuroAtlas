"""Stage-constrained graph pseudotime. Reconstruct actual paths and abstain on disconnected graphs."""

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import dijkstra

from cohort import stage_key
from identity import HYPOTHESES, supported_samples


def route_graph(coords, edges, ranks, ages, permitted):
    coo = edges.tocoo()
    a, b = coo.row, coo.col
    step = ranks[b] - ranks[a]
    allowed = permitted[a] & permitted[b] & (step >= 0) & (step <= 1) & (ages[b] - ages[a] <= 2)
    a, b = a[allowed], b[allowed]
    distance = np.linalg.norm(coords[a] - coords[b], axis=1)
    return sparse.csr_matrix((np.maximum(distance, 1e-6), (a, b)), shape=edges.shape)


def trace(obs, labels, graph, roots, mid, end, ranks):
    # Every admissible route must traverse a later neurogenic state before the endpoint.
    first, before, origin = dijkstra(
        graph, directed=True, indices=np.flatnonzero(roots), min_only=True, return_predecessors=True
    )
    middle = np.flatnonzero(mid & np.isfinite(first))
    if not len(middle):
        return None
    # Restrict the intermediate to a strictly earlier stage for each endpoint stratum.
    # Otherwise a cheaper same-stage intermediate can mask a valid earlier route.
    n = graph.shape[0]
    routes = []
    for rank in np.unique(ranks[end]):
        earlier = middle[ranks[middle] < rank]
        if not len(earlier):
            continue
        costs = sparse.csr_matrix((first[earlier], (np.zeros_like(earlier), earlier)), shape=(1, n))
        extended = sparse.bmat([[graph, None], [costs, sparse.csr_matrix((1, 1))]], format="csr")
        distances, after = dijkstra(extended, directed=True, indices=n, return_predecessors=True)
        for target in np.flatnonzero(end & (ranks == rank) & np.isfinite(distances[:n])):
            node = target
            while after[node] != n:
                node = after[node]
            routes.append((distances[target], target, node, distances, after))
    if len(routes) < 3:
        return None
    total, target, middle_cell, distances, after = sorted(routes, key=lambda r: r[:2])[len(routes) // 2]
    root = origin[middle_cell]
    def state(i, time):
        return {
            "stage": obs.stage.iat[i], "sample": obs["sample"].iat[i], "group": str(labels[i]),
            "matrix_row": int(obs.matrix_row.iat[i]), "pseudotime": round(float(time), 4),
        }
    nodes = []
    node = target
    while node != middle_cell:
        nodes.append(state(node, distances[node] / total))
        node = after[node]
    while node != root:
        nodes.append(state(node, first[node] / total))
        node = before[node]
    nodes.append(state(root, 0))
    return {
        "reachable": len(routes), "middle_reached": len(middle),
        "contributing_roots": len({origin[route[2]] for route in routes}),
        "contributing_intermediates": len({route[2] for route in routes}),
        "anchors": [state(root, 0), state(middle_cell, first[middle_cell] / total), state(target, 1)],
        "path": nodes[::-1],
    }


def infer_paths(data, signals, labels, coords, edges, predicted):
    obs = data.obs
    stages = sorted(set(obs.stage[obs.region.eq("DRG")]), key=stage_key)
    report = {
        "stages": stages, "paths": [], "skipped": [],
        "method": "DRG 同部位 kNN 图，限定同阶段或相邻已采阶段前进，以 PCA 欧氏路径长度归一化拟时序。",
        "limit": "方向由阶段和前体标记预设。展示按路径长度排序的中位路线，节点表示单枚细胞。方向需空间或谱系证据验证。",
        "source_ids": ["faure-branches", "lu-drg", "drg"],
    }
    kinds = {stage_key(stage)[0] for stage in stages}
    if len(stages) < 3 or len(kinds) != 1 or not all(stage_key(s)[1] for s in stages):
        report["skipped"].append("需要同一阶段体系、至少三个有序阶段的 DRG 样本。颅感觉基板与神经嵴仍可查阅文献假设。")
        return report
    if not np.any(predicted != ""):
        report["skipped"].append("缺少同阶段、同区域且能独立复核三个状态的参考标签。")
        return report
    ranks = np.array([stages.index(s) if s in stages else -1 for s in obs.stage])
    ages = np.array([stage_key(s)[1] for s in obs.stage])
    valid = obs.region.eq("DRG").to_numpy() & ~signals.motor & ~signals.glia
    roots = valid & signals.root & (ranks == 0) & (predicted == "neural crest cell")
    mid = valid & signals.mid & (ranks > 0) & (ranks < len(stages) - 1)
    mid &= np.isin(predicted, ["sensory neuron progenitor", "precursor1", "precursor2"])
    report.update({"roots": int(roots.sum()), "mid": int(mid.sum())})
    if roots.sum() < 3 or mid.sum() < 3:
        report["skipped"].append("同时通过参考映射和组合复核的早期 SOX10 前体或神经发生中间态不足 3 枚。")
        return report
    allowed = ["", "neural crest cell", "sensory neuron progenitor", "precursor1", "precursor2"]
    lineage = valid & (signals.root | signals.mid | signals.sensory)
    for key, (name, pair, question) in HYPOTHESES.items():
        # Endpoints require both marker co-detection and matching held-out cell-level evidence.
        confirmed = valid & signals.end[key] & (predicted == key)
        samples = supported_samples(obs, confirmed)
        if len(samples) < 2:
            report["skipped"].append(f"{name}的组合和映射在至少两个样本中重复出现的证据不足。")
            continue
        end = confirmed & (ranks > 1) & obs["sample"].isin(samples).to_numpy()
        graph = route_graph(coords, edges, ranks, ages, lineage & np.isin(predicted, [*allowed, key]))
        result = trace(obs, labels, graph, roots, mid, end, ranks)
        if not result:
            report["skipped"].append(f"{name}缺少经中间态连通、可到达至少 3 枚终点的跨阶段路径。")
            continue
        anchors = result["anchors"]
        # Check for a bottleneck by removing the representative starting cell and all its edges.
        removed = obs.matrix_row.to_numpy() == anchors[0]["matrix_row"]
        keep = sparse.diags((~removed).astype(float))
        alternative = trace(obs, labels, (keep @ graph @ keep).tocsr(), roots & ~removed, mid, end, ranks)
        result["without_root_reachable"] = alternative["reachable"] if alternative else None
        result["stability"] = (
            f"移除代表路线的起始细胞后，仍能到达 {alternative['reachable']} 枚终点。"
            if alternative else "移除代表路线的起始细胞后，可达终点不足 3 枚。路线依赖单一前体，稳定性有限。"
        )
        marker_sets = [("SOX10", "SOX2", "FOXD3"), ("NEUROG1", "NEUROG2", "NEUROD1", "DCX", "ISL1", "POU4F1"), pair]
        for state, markers in zip(anchors, marker_sets):
            pos = np.flatnonzero(obs.matrix_row.to_numpy() == state["matrix_row"])[0]
            state["detected"] = [gene for gene in markers if signals.hit(gene)[pos]]
            state["reference"] = predicted[pos]
        report["paths"].append({
            **result, "id": key, "name": name, "pair": list(pair), "question": question,
            "observed_samples": samples, "terminals": int(end.sum()),
        })
    return report
