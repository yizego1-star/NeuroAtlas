"""Read-only analysis on exactly one user-selected matrix. No global data selection."""

from collections import Counter

import numpy as np
from threadpoolctl import threadpool_limits

from analysis import cluster_cells, contrast, normalize
from cohort import Cohort
from experiment_data import FIELDS, GENE, NEURON, SENSITIVE, SENSORY
from identity import Signals


class ExperimentError(ValueError):
    """A reason this aggregate cannot be computed, safe for the analysis record."""


GROUPS = {"all": "全部", **FIELDS, "recluster": "重聚类"}
NAMES = {
    "experiment_overview": "实验概况与分组",
    "experiment_expression": "基因表达与同检",
    "experiment_contrast": "两组差异与候选基因",
    "experiment_cluster": "重新聚类",
    "experiment_identity": "感觉神经元标记复核",
}
GENES = {
    "type": "array",
    "items": {"type": "string"},
    "maxItems": 5,
    "description": "1–5 个本实验中的基因名，非固定面板。不要编造或偷偷替换。",
}
GROUP = {"type": "string", "enum": list(GROUPS), "description": "分组字段。recluster 仅在本次重新聚类后可用。"}
FILTER = {
    "subset_by": {
        "type": "string",
        "enum": list(GROUPS),
        "description": "可选，限制分析范围。例如只看某细胞类型时选 annotation。",
    },
    "subset": {
        "type": "string",
        "maxLength": 64,
        "description": "可选，范围的原始组名，与 subset_by 同时使用。",
    },
}
TEXT = {"type": "string", "maxLength": 64}
SPECS = {
    "experiment_overview": (
        "按所选字段清点实验细胞，列出各组数量、每组常见的原始细胞类型和簇，核对注释是否集中。",
        {"group_by": GROUP, **FILTER},
        ["group_by"],
    ),
    "experiment_expression": (
        "统计指定基因单独及同一细胞同时检出的数目、分母和每万计数表达。可按发育分期、样本、原簇或细胞类型比较。",
        {
            "genes": {**GENES, "minItems": 1},
            "group_by": GROUP,
            "threshold": {"type": "integer", "enum": [1, 2]},
            **FILTER,
        },
        ["genes", "group_by", "threshold"],
    ),
    "experiment_contrast": (
        "比较同一字段两组细胞，寻找目标组富集的基因。target 和 control 填已有组名，control 可用 * 表示其余。genes 可选，另列这些基因。",
        {"group_by": GROUP, "target": TEXT, "control": TEXT, "genes": GENES, **FILTER},
        ["group_by", "target", "control"],
    ),
    "experiment_cluster": (
        "在本次实验中按 RNA 重新聚类，返回各簇规模和原注释。后续可用 recluster 分组。不能据此认定细胞命运。",
        {"resolution": {"type": "number", "enum": [0.5, 1, 1.5]}},
        ["resolution"],
    ),
    "experiment_identity": (
        "使用预设神经元和感觉标记组合，分组筛查人类外周感觉神经元候选。不能定亚型。",
        {"group_by": GROUP, **FILTER},
        ["group_by"],
    ),
}


def definitions():
    result = []
    for name, (desc, props, required) in SPECS.items():
        purpose = {
            "type": "string",
            "minLength": 2,
            "maxLength": 120,
            "description": "公开的核查目标，用一句中文。",
        }
        result.append(
            {
                "name": name,
                "description": desc,
                "inputSchema": {
                    "type": "object",
                    "properties": {**props, "purpose": purpose},
                    "required": required + ["purpose"],
                    "additionalProperties": False,
                },
            }
        )
    return result


def validate(name, args):
    if name not in SPECS or not isinstance(args, dict):
        raise ExperimentError("未知实验工具。")
    _, props, required = SPECS[name]
    if not set(required) <= set(args) <= set(props):
        raise ExperimentError("请仅使用实验工具声明的参数。")
    out = dict(args)
    for k, v in args.items():
        if k == "genes":
            if (
                not isinstance(v, list)
                or not props[k].get("minItems", 0) <= len(v) <= 5
                or not all(
                    isinstance(g, str) and GENE.fullmatch(g.strip().upper()) and not SENSITIVE.search(g)
                    for g in v
                )
            ):
                raise ExperimentError("请提供 1–5 个基因符号。")
            out[k] = [g.strip().upper() for g in v]
            if len(set(out[k])) != len(v):
                raise ExperimentError("请去除重复基因。")
        elif k == "resolution":
            if type(v) not in (int, float) or v not in props[k]["enum"]:
                raise ExperimentError("可用分辨率为 0.5、1、1.5。")
        elif k == "threshold":
            if type(v) is not int or v not in (1, 2):
                raise ExperimentError("检出门槛只能取 1 或 2。")
        elif not isinstance(v, str) or len(v) > 64 or ("enum" in props[k] and v not in props[k]["enum"]):
            raise ExperimentError("请核对分组字段和组名。")
    if bool(out.get("subset")) != (out.get("subset_by", "all") != "all"):
        raise ExperimentError("限定范围时需同时给出 subset_by 和 subset。")
    if name == "experiment_contrast" and (
        not args["target"]
        or not args["control"]
        or args["group_by"] == "all"
        or args["target"] == args["control"]
    ):
        raise ExperimentError("请选择两个不同的分组或与其他细胞对照。")
    return out


def count_note(values):
    c = Counter(v for v in values if v and v != "未提供")
    return "、".join(f"{k} × {n}" for k, n in c.most_common(3)) + (" 等" if len(c) > 3 else "") or "未提供"


def rate(x, n):
    return f"{x}/{n}（{100 * x / n:.1f}%）"


def safe_gene(g):
    return bool(GENE.fullmatch(g) and not SENSITIVE.search(g))


class ExperimentTools:
    def __init__(self, dataset):
        self.dataset = dataset
        self.data = dataset.data
        self.clusters = None
        self.resolution = None

    def groups(self, key):
        if key == "all":
            return np.repeat("全部", len(self.data.obs))
        if key == "recluster" and self.clusters is not None:
            return self.clusters
        if key not in self.dataset.groups:
            raise ExperimentError(f"没有可用的{GROUPS[key]}分组。请先核对文件列，或按全部细胞分析。")
        return self.data.obs[key].to_numpy()

    def slices(self, group_by, subset_by="all", subset=""):
        selection = np.ones(len(self.data.obs), dtype=bool)
        if subset:
            selection = self.groups(subset_by) == subset
            if not selection.any():
                raise ExperimentError("限定范围没有匹配的细胞，请从实验分组中选择原始组名。")
        names = self.groups(group_by)
        order = (
            self.dataset.groups[group_by] if group_by in self.dataset.groups else dict.fromkeys(names.tolist())
        )
        rows = {v: np.flatnonzero((names == v) & selection) for v in order}
        return {v: idx for v, idx in rows.items() if len(idx)}

    def call(self, name, args):
        args = validate(name, args)
        missing = [g for g in args.get("genes", []) if g not in self.data.genes]
        if missing:
            raise ExperimentError(
                "所选矩阵缺少基因列 " + "、".join(missing) + "。缺列不等于表达为零，请核对基因名或特征编号。"
            )
        if name == "experiment_cluster":
            result = self.cluster(args["resolution"])
        else:
            groups = self.slices(args["group_by"], args.get("subset_by", "all"), args.get("subset", ""))
            if name == "experiment_overview":
                result = self.overview(groups)
            elif name == "experiment_expression":
                result = self.expression(groups, args)
            elif name == "experiment_identity":
                result = self.identity(groups)
            else:
                result = self.compare(groups, args)
        summary, method, limit, columns, rows, extra = result
        if args.get("subset"):
            summary = f"限{GROUPS[args['subset_by']]}「{args['subset']}」。" + summary
        if args.get("group_by") == "recluster" or args.get("subset_by") == "recluster":
            extra["resolution"] = self.resolution
        details = {
            "method": method,
            "limit": limit,
            "columns": columns,
            "rows": rows,
            "input": self.dataset.uid[:12],
            **extra,
        }
        return {"title": NAMES[name], "summary": summary, "details": details, "links": []}

    def overview(self, groups):
        obs = self.data.obs
        p = self.dataset.profile
        rows = []
        for label, idx in groups.items():
            sub = obs.iloc[idx]
            rows.append(
                [
                    label,
                    len(idx),
                    *(
                        count_note(sub[field]) if field in self.dataset.groups else "未提供"
                        for field in ("annotation", "cluster")
                    ),
                    round(float(sub.total_counts.median()), 1),
                    round(float(sub.n_genes_by_counts.median()), 1),
                ]
            )
        n = sum(r[1] for r in rows)
        summary = f"所选范围共 {n:,} 个细胞或细胞核，{len(rows)} 组。"
        if len(rows) > 1:
            top = max(rows, key=lambda r: r[1])
            summary += f"数量最多的是 {top[0]}，占 {rate(top[1], n)}。"
        summary += f"整份矩阵合并同名基因后有 {p['genes']:,} 个基因。"
        return (
            summary,
            "按细胞编号对齐注释，剔除计数全零和已标记为双细胞的记录。每组列出最多三种常见标签。",
            "原标签只表示文件里的注释。没有提供双细胞预测时，不代表样本中没有双细胞。",
            ["分组", "数量", "常见细胞类型", "常见原始簇", "总计数中位数", "检出基因数中位数"],
            rows,
            {"matched": p["matched"], "excluded": p["excluded"], "doublet_unknown": p["doublet_unknown"]},
        )

    def expression(self, groups, args):
        genes, threshold = args["genes"], args["threshold"]
        matrix = self.data.counts[:, self.data.genes.get_indexer(genes)].toarray()
        totals = self.data.obs.total_counts.to_numpy()
        rows = []
        for label, idx in groups.items():
            part = matrix[idx]
            seen = part >= threshold
            n = len(part)
            hits = int(seen.all(axis=1).sum())
            umi = int(totals[idx].sum())
            rows.append(
                [
                    label,
                    n,
                    hits,
                    round(100 * hits / n, 3),
                    *seen.sum(axis=0).tolist(),
                    *np.round(1e4 * part.sum(axis=0) / umi, 4).tolist(),
                ]
            )
        n, hits = sum(r[1] for r in rows), sum(r[2] for r in rows)
        markers = " + ".join(genes)
        summary = f"{markers} 在 {rate(hits, n)} 个细胞或细胞核中{'同时' if len(genes) > 1 else ''}检出。"
        if hits and len(rows) > 1:
            best = max(rows, key=lambda r: r[2] / r[1])
            tied = [r[0] for r in rows if r[2] * best[1] == best[2] * r[1]]
            if len(tied) == 1:
                summary += f"按{GROUPS[args['group_by']]}比较，最高检出率出现在 {best[0]}，为 {rate(best[2], best[1])}。"
            else:
                summary += f"有 {len(tied)} 组并列最高检出率，均为 {100 * best[2] / best[1]:.1f}%。"
        note = "未检出可能受测序深度影响。不同组的检出率不能证明分化方向或因果关系。"
        if any(n < 10 for _, n, *_ in rows):
            note = "存在少于 10 个细胞或细胞核的小组，比例容易波动。" + note
        extra = {"genes": genes, "threshold": threshold, "n": n, "hits": hits}
        columns = ["分组", "总数", "同检数" if len(genes) > 1 else "检出数", "检出率 %"]
        if len(genes) > 1:
            columns += [f"{g} 检出" for g in genes]
        else:
            for row in rows:
                row.pop(4)
        columns += [f"{g} 每万计数" for g in genes]
        if args["group_by"] == "stage":
            # Counts are based on the subset used for expression, never the full file.
            missing = [s for s in self.dataset.groups["stage"] if s not in groups and s != "未提供"]
            if missing:
                extra["stages_without_cells"] = missing
                note += f"限定范围内没有 {'、'.join(missing)} 的细胞，这些时期不能按零表达处理。"
            for field in ("sample", "donor"):
                if field not in self.dataset.groups:
                    note += f"缺少可用{FIELDS[field]}分组。"
                    continue
                values = self.data.obs[field].to_numpy()
                columns.append(f"已知{FIELDS[field]}数")
                sizes = []
                for row, indices in zip(rows, groups.values(), strict=True):
                    units = set(values[indices])
                    sizes.append(len(units - {"未提供"}))
                    row.append(sizes[-1])
                if min(sizes) < 2:
                    note += f"至少一期已知{FIELDS[field]}少于 2 个，无法确认该期的重复性。"
            if len([k for k in groups if k != "未提供"]) < 3:
                note += "不足三个有细胞的时期，不能观察先升后降。"
            note += "各时期可能来自不同供体或包含不同细胞类型，未追踪同一细胞。"
        return (
            summary,
            (
                f"每个基因原始计数 ≥ {threshold} 才算检出。每万计数 = 组内该基因总计数 ÷ 组内全部基因总计数 × 10000。"
                "门槛只改变检出数，表达量使用全部计数。"
            ),
            note,
            columns,
            rows,
            extra,
        )

    def compare(self, groups, args):
        a, b = args["target"], args["control"]
        if a not in groups or (b != "*" and b not in groups) or len(groups) < 2:
            raise ExperimentError("比较组不在所选范围中。请核对组名，至少需要两个分组。")
        obs = self.data.obs.copy()
        labels = np.full(len(obs), "", dtype=object)
        for key, idx in groups.items():
            labels[idx] = "target" if key == a else "control" if b in ("*", key) else ""
        # Never treat missing donor IDs or samples as shared biological replicates.
        if not {"donor", "sample"} <= self.dataset.groups.keys():
            obs["donor"] = ""
        obs.loc[obs.donor.eq("未提供") | obs["sample"].eq("未提供"), "donor"] = ""
        data = Cohort(self.data.counts, self.data.genes, obs, self.data.source)
        with threadpool_limits(limits=2):
            comp = contrast(data, normalize(data.counts), labels, "target", "control", args.get("genes", []))
        n, m = len(groups[a]), comp["n"]
        other = "其他组" if b == "*" else b
        chosen = list(comp["panel"])
        chosen += [v for v in comp["top"] if v not in chosen and safe_gene(v["gene"])][:12]
        rows = [
            [
                v["gene"],
                round(v["fraction"] * 100, 3),
                round(v["other"] * 100, 3),
                round(v["mean"], 4),
                round(v["other_mean"], 4),
                round(v["log2fc"], 3),
                None if v["q"] is None else float(f"{v['q']:.4g}"),
            ]
            for v in chosen
        ]
        summary = f"{a}（{n} 个）对比 {other}（{m} 个）。"
        if rows:
            r = rows[0]
            summary += f"{r[0]} 在两组的检出率分别为 {r[1]:g}% 和 {r[2]:g}%。"
        else:
            summary += "没有达到筛选条件的上调候选基因。"
        pairs = comp["paired_donors"]
        return (
            summary,
            "各细胞按每万计数归一后求组均值。倍数取 log₂，两组均加 0.1。先列点名基因，再列目标组检出率至少 10% 且更高的上调基因，按检出率差乘正向倍数对数排序，最多补 12 个。",
            (
                f"有效配对供体 {pairs} 个。按同一样本和部位汇总原始计数，做供体配对比较，并用 BH 校正。"
                if pairs >= 3
                else f"有效配对供体只有 {pairs} 个，少于 3 个。仅描述组间差异，没有显著性结论。"
            )
            + " 不能由此判断基因驱动了分化。",
            ["基因", a + " 检出 %", other + " 检出 %", "目标均值", "对照均值", "log₂ 倍数", "校正值 q"],
            rows,
            {"paired_donors": pairs, "target_n": n, "control_n": m},
        )

    def cluster(self, resolution):
        n = len(self.data.obs)
        if not 4 <= n <= 30000:
            raise ExperimentError("本机重聚类支持 4–30,000 个细胞，请按样本拆分或直接使用已有簇。")
        if self.clusters is not None and self.resolution != resolution:
            raise ExperimentError("本次已建立一套分组。为保持后续比较一致，换分辨率请另开研究。")
        try:
            with threadpool_limits(limits=2):
                labels, _, _, info = cluster_cells(self.data, resolution)
        except ValueError:
            raise ExperimentError("本次无法聚类。请检查是否有至少 3 个表达有差异的非线粒体基因。") from None
        self.clusters = np.array(["L" + v for v in labels])
        self.resolution = resolution
        _, _, _, columns, rows, _ = self.overview(self.slices("recluster"))
        if len(rows) > 200:
            self.clusters = None
            raise ExperimentError("重聚类产生了超过 200 个分组，请降低分辨率。")
        return (
            f"{n:,} 个细胞或细胞核按表达重新分成 {len(rows)} 个簇。原有注释未参与聚类。",
            (
                f"先校正各细胞的总计数，再用 {info['variable_genes']} 个变化较大的基因做 PCA 降维，"
                f"每个细胞连接 {info['k']} 个近邻，最后用 Leiden 分组。分辨率 {resolution:g}。"
            ),
            "L 编号只在本次研究有效。分到一起表示表达相似，可能受样本批次影响，不能单独确定身份。",
            ["新簇", *columns[1:]],
            rows,
            {"clustering": info},
        )

    def identity(self, groups):
        neural, sensory = list(NEURON), list(SENSORY)
        missing = [g for g in neural + sensory if g not in self.data.genes]
        if len(set(neural) - set(missing)) < 2 or len(set(sensory) - set(missing)) < 2:
            raise ExperimentError("神经元或感觉组合覆盖不足，请先检查标记基因列。可改查已有基因的检出率。")
        signals = Signals(self.data)
        contrasts = [
            ("同时符合运动标记", signals.motor, ("ISL1", "MNX1", "LHX3")),
            ("同时符合胶质标记", signals.glia, ("SOX10", "MPZ", "PLP1")),
        ]
        usable = [(title, mask) for title, mask, panel in contrasts if all(g in self.data.genes for g in panel)]
        rows = []
        for label, idx in groups.items():
            found = int(signals.sensory[idx].sum())
            rows.append(
                [
                    label,
                    len(idx),
                    found,
                    round(100 * found / len(idx), 3),
                    *(int((signals.sensory[idx] & mask[idx]).sum()) for _, mask in usable),
                ]
            )
        n, hits = sum(r[1] for r in rows), sum(r[2] for r in rows)
        explanation = ""
        if usable:
            explanation = (
                "额外列出候选中同时符合其他标记组合的数量。运动组合为 ISL1 和 MNX1 或 LHX3 之一，"
                "胶质组合为 SOX10 和 MPZ 或 PLP1 之一。仅在相应基因列齐全时报告。"
            )
        return (
            f"按感觉标记组合筛到 {rate(hits, n)} 个候选。"
            + ("缺少 " + "、".join(missing) + "，本次覆盖不完整。" if missing else ""),
            (
                f"同一细胞在 {'、'.join(neural)} 中至少检出 2 个，并在 {'、'.join(sensory)} 中至少检出 2 个。"
                "每个基因至少有 1 个原始计数。"
            )
            + explanation,
            "这是外周感觉标记的探索性筛选，可能漏掉前体或嗅觉细胞，不能替代身份标注、亚型鉴别或谱系追踪。",
            ["分组", "总数", "候选数", "候选比例 %", *(title for title, _ in usable)],
            rows,
            {"n": n, "hits": hits, "missing": missing, "panel": [neural, sensory]},
        )
