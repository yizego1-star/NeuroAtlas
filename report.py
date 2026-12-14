"""Render the same auditable group snapshot used by the local workspace."""

import json
from html import escape

from knowledge import Index


def safe(text):
    return escape(str(text)).replace("\n", " ").replace("|", r"\|").replace("[", r"\[")


def percent(value):
    if value is not None and 0 < value < 0.001:
        return f"{value:.3%}"
    return "未测量" if value is None else f"{value:.1%}"


def format_counts(values):
    return "、".join(f"{safe(key)} × {n}" for key, n in values.items()) or "暂无"


def group_markdown(report, group):
    index = Index(report["sources"])
    sources = set(report["trajectory"]["source_ids"])
    for item in group["candidates"]:
        sources.update(item["source_ids"])
    sources.update(index.search("POU4F1 ISL1 感觉神经元", limit=3))
    index.validate(sources)
    qc = report["qc"]
    label = "Leiden L"
    origin = (f"公开分析任务 {report['id']} · v{report['version']} · {report['ended']}"
              if "id" in report else "公开汇总示例 · 仅列出每个对照的前五条差异记录")
    lines = [
        f"# {safe(report['dataset'])} · {label}{safe(group['id'])} 复核记录", "",
        f"- {origin}",
        f"- 质控保留 {qc['after']}/{qc['before']}，其中输入双细胞状态未知 {qc['doublet_unknown']} 枚。",
        f"- {group['title']} · {group['support']}。神经元与感觉组合在 {group['core']}/{group['n']} 枚中共检出。",
        f"- 阶段 {format_counts(group['stages'])} · 部位 {format_counts(group['regions'])}",
        f"- 既有标注 {format_counts(group['annotations'])} · 同阶段参考投票结果 {format_counts(group['mapped'])}",
    ]
    lines += ["", "## 候选亚型", ""]
    for item in group["candidates"]:
        values = f"{item['count']}/{group['n']}" if item["measured"] else "特征不全"
        citations = " ".join(f"[{key}]" for key in item["source_ids"])
        lines.append(f"- {item['name']} · {' + '.join(item['genes'])} 与感觉组合共检出 {values}。"
                     f"邻群 {', '.join(percent(v) for v in item['neighbor_rates']) or '未接入'}。"
                     f"至少 3 枚共检出的样本 {format_counts(item['samples'])}，供体 {format_counts(item['donors'])}。{citations}")
    lines += ["", "## 组合共检出", ""]
    for pair in group["pairs"]:
        value = "未测量" if pair["n"] is None else f"{pair['n']}/{group['n']}"
        lines.append(f"- {' + '.join(pair['genes'])}　{value}")
    lines += ["", "## 检出与差异", "", ("全群检出数按原始 UMI 大于零统计。"
              "log₂FC 使用组均 CP10k 加 0.1。至少三名配对供体才提供伪批量检验的 BH q 值。"), "",
              "，".join(f"{r['gene']} {r['n'] if r['n'] is not None else '未测量'}" for r in group["markers"])]
    for comparison in group["contrasts"]:
        lines += ["", f"### 与{label}{safe(comparison['group'])} 对照", "",
                  (f"对照 {comparison['n']} 枚，可配对供体 {comparison['paired_donors']} 名。"
                  f"共同样本 {'、'.join(map(safe,comparison['shared_samples'])) or '无'}。"), "",
                  "| 基因 | 本群检出 | 对照检出 | log₂FC | 配对 q |", "|---|---:|---:|---:|---:|"]
        rows = {row["gene"]: row for row in comparison["panel"] + comparison["top"]}
        for gene, row in rows.items():
            q = "—" if row["q"] is None else f"{row['q']:.3g}"
            lines.append(f"| {safe(gene)} | {percent(row['fraction'])} | {percent(row['other'])} | "
                         f"{row['log2fc']:+.2f} | {q} |")
    if group.get("spatial"):
        lines += ["", "## 切片内最近邻", ""]
        for row in group["spatial"]:
            lines.append(f"- {safe(row['sample'])} · {safe(row['section'])} · 最近邻中位距离 {row['median_um']} µm。"
                         f"其中 {row['nearest_neurogenic']}/{row['n']} 枚的最近邻检出神经发生组合。")
    lines += ["", "## 争议与验证问题", ""]
    lines += [f"- {safe(text)}" for text in group["conflicts"] + group["questions"]]
    trajectory = report["trajectory"]
    title = "全数据集发育路径假设"
    lines += ["", "## " + title, "", trajectory["method"], trajectory["limit"],
              "依据 " + " ".join(f"[{key}]" for key in trajectory["source_ids"]), ""]
    for branch in trajectory["paths"]:
        path = " → ".join(f"{s['stage']} {label}{safe(s['group'])} ({s['pseudotime']:.3f})" for s in branch["anchors"])
        lines.append(f"- {branch['name']} · {path}。经中间态可达 {branch['reachable']}/{branch['terminals']} 枚候选终点。"
                     + branch.get("stability", "") + branch["question"])
    lines += [f"- {line}" for line in trajectory["skipped"]]
    lines += ["", "## 引用和适用范围", ""]
    for key in sorted(sources):
        source = index.entries[key]
        citation = safe(source["citation"])
        if "url" in source:
            citation = f"[{citation}]({source['url']})"
        lines.append(f"- [{key}] {citation}。{safe(source['summary'])} {safe(source['limit'])}")
    lines += ["", "## 分析回执", "", "~~~json", json.dumps(
        {key: report[key] for key in ("source", "parameters", "software", "clustering", "steps") if key in report},
        ensure_ascii=False, indent=2,
    ), "~~~", ""]
    return "\n".join(lines)
