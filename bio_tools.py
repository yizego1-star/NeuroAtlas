"""One read-only public tool set shared by local Q&A, MCP and model tool calls."""

import re
import unicodedata

from knowledge import ALIASES, branch_summary, group_summary
from marker_screen import from_question, marker_report
from workbench import DRG, GEO, XU, pick, workspace


def tool(name, description, **params):
    fields = {key: {"type": "string", "description": hint, "maxLength": 400} for key, hint in params.items()}
    return {"name": name, "description": description, "parameters": {
        "type": "object", "properties": fields, "required": list(fields), "additionalProperties": False,
    }}


TOOLS = [
    tool("cohort_counts", "Xu 头部公开注释的细胞、TG 与 DRG 数，按胚胎和样本分开。",
         subset="all 或以空格分隔的样本名、胚胎名、阶段，如 h9a h9b、emb1、CS12"),
    tool("drg_overview", "Lu 背根神经节数据的分群、参考投票覆盖和分析限制。"),
    tool("drg_group", "查看一个 Leiden 群的身份假设、组合证据、原标注、冲突及验证问题。",
         group="Leiden 群编号，如 L1"),
    tool("gene_detection", "在背根神经节中查询基因检出或同一核内共检出。只使用已计算的组合。",
         group="Leiden 群编号或 all", genes="1 到 3 个基因符号，用空格分隔"),
    tool("marker_screen", "对照原作者标注比较单基因与组合，列出目标、漏检与其他命中，自动比较 1 和 2 个计数。",
         genes="从 POU4F1 ISL1 NEUROD1 NEUROG1 TUBB3 中选择 1–5 个不同基因，用空格分隔",
         cohort="head 头部感觉类、tg 三叉神经节、drg 背根四亚型、face 颅面 sensory.CNCC 或 placode 神经基板",
         stage="all 或单个分期。head/tg 用 CS12、CS13-14、CS15-16，drg 用 GW7–10、12、14、15、17、21，颅面用 CS12–14、16、17、20"),
    tool("trajectory", "查询公开背根神经节分析中的拟时序路径、反例和限制。"),
    tool("literature_search", "在随附论文证据卡中检索标记、研究背景、出处和限制。", query="基因或主题"),
]
SCHEMAS = {t["name"]: t["parameters"] for t in TOOLS}


def _validate(name, args):
    if not isinstance(name, str) or name not in SCHEMAS:
        raise ValueError("工具不可用")
    if not isinstance(args, dict) or set(args) != set(SCHEMAS[name]["required"]):
        raise ValueError("工具参数缺失或超出范围")
    if any(not isinstance(s, str) or not 1 <= len(s.strip()) <= 400 for s in args.values()):
        raise ValueError("请使用 1 到 400 个字符的参数")
    return {key: value.strip() for key, value in args.items()}


def result(title, summary, details, accession=None, sources=()):
    links = [{"label": accession, "url": GEO + accession}] if accession else []
    for card in sources:
        url = card.get("url")
        if url and all(link["url"] != url for link in links):
            links.append({"label": card["citation"], "url": url})
    return {"title": title, "summary": summary, "details": details, "links": links}


def cohort_counts(ws, subset):
    requested = set(subset.upper().replace("–", "-").split())
    rows = ws.samples
    if requested != {"ALL"}:
        labels = [{r[k].upper() for k in ("embryo", "stage", "sample")} for r in rows]
        if requested - set.union(*labels):
            raise ValueError("没有匹配的头部样本或阶段，请核对名称")
        rows = [r for r, tags in zip(rows, labels) if requested & tags]
    n, tg, drg = [sum(r[k] for r in rows) for k in ("cells", "TG", "DRG")]
    embryos = len({r["embryo"] for r in rows})
    lines = [(f"共 {embryos} 个胚胎、{len(rows)} 份样本、{n:,} 个细胞。作者标为感觉类的有 "
             f"{tg + drg:,} 个，其中三叉神经节 TG {tg:,} 个，背根神经节 DRG {drg:,} 个。")]
    for r in sorted(rows, key=lambda row: row["embryo"]):
        lines.append(f"{r['sample']} · {r['embryo']} · {r['stage']} · {r['region']} · "
                     f"{r['cells']:,} 个细胞，TG {r['TG']}，DRG {r['DRG']}。")
    if any(r["embryo"] == "emb6" for r in rows):
        lines.append("h9a 与 h9b 来自同一个胚胎，做跨胚胎评估时应放在同一折。")
    lines.append("这里统计的是作者标签，无法据此推算基因检出率或模型表现。")
    return result("Xu · 头部相关样本", "\n".join(lines), {"samples": rows}, XU)


def overview(ws):
    doc, ref = ws.report, ws.report["reference"]
    groups = [pick(g, "id n title support core") for g in ws.groups.values()]
    text = (f"分析集 {doc['qc']['after']:,} 个细胞核，分为 {len(groups)} 个 Leiden 群。"
            f"参考集 {ref['qc']['after']:,} 个核。分析集中有 {ref['eligible']:,} 个核具备同阶段参考，"
            f"其中 {ref['accepted']:,} 个通过投票与距离阈值。其余暂缓映射。\n"
            "分析集和参考集来自同一项研究，按样本拆分。映射通过率不代表准确率或跨供体表现。")
    return result("Lu · 背根神经节", text, {"groups": groups}, DRG)


def group_info(ws, key):
    g = ws.group(key)
    best = g["candidates"][0]
    lines = [group_summary(g, [], g["candidates"])]
    for name, field in [("作者标注", "annotations"), ("参考投票", "mapped")]:
        top = sorted(g[field].items(), key=lambda item: -item[1])[:3]
        lines.append(name + " · " + ("，".join(f"{k} × {n}" for k, n in top) or "没有通过阈值的映射"))
    lines.extend(g["conflicts"])
    lines.extend(g["questions"][:1])
    return result(f"L{key} · {g['title']}", "\n".join(lines),
                  pick(g, "id n core candidates annotations stages mapped conflicts questions"), DRG,
                  [ws.index.entries[k] for k in best["source_ids"]])


def detection(ws, key, symbols):
    genes = list(dict.fromkeys(ALIASES.get(s, s) for s in symbols.upper().split()))
    if not 1 <= len(genes) <= 3 or any(gene not in ws.genes for gene in genes):
        raise ValueError("请从本次分析的标记面板选择 1–3 个基因。未收录的基因不能按未检出处理。")
    chosen = [ws.group(key)] if key != "all" else list(ws.groups.values())
    hits = [(g, ws.detection(g, genes)) for g in chosen]
    if any(n is None for g, n in hits):
        raise ValueError("汇总示例没有这组共检出统计。可用完整分析复核，不能将缺失当作零检出。")
    count, total = sum(n for g, n in hits), sum(g["n"] for g, n in hits)
    label = " + ".join(genes)
    what = "同一核内共检出" if len(genes) > 1 else "检出"
    where = "分析集" if key == "all" else f"L{key} "
    lines = [f"{where}中 {label} {what} {count:,}/{total:,}（{count / total:.1%}）。"]
    order = sorted(hits, key=lambda row: -row[1] / row[0]["n"])
    if key == "all":
        lines.append("按群内比例排序，前五群为 " + "，".join(
            f"L{g['id']} {n}/{g['n']}（{n / g['n']:.1%}）" for g, n in order[:5]) + "。")
    else:
        for gene in genes:
            if len(genes) > 1:
                lines.append(f"{gene} 单独检出 {ws.detection(chosen[0], [gene])}/{total}。")
    lines.append("每个基因按原始 UMI 大于零计数。共检出不要求满足亚型判定的其他条件。")
    details = {"genes": genes, "counts": [{"group": g["id"], "detected": n, "total": g["n"]} for g, n in order]}
    return result(f"{label} · {what}", "\n".join(lines), details, DRG)


def literature(ws, query):
    hits = [ws.index.entries[key] for key in ws.index.search(query, 4)]
    if not hits:
        raise ValueError("本地文献卡中没有找到相关记录。可尝试 POU4F1、NTRK3、双细胞或背景污染。")
    cards = [pick(c, "id context summary limit citation") for c in hits]
    text = "\n\n".join(f"{c['context']} · {c['summary']}\n适用范围 · {c['limit']}" for c in hits[:3])
    return result("文献证据 · 本地检索", text, {"cards": cards}, sources=hits)


def run_tool(name, args, ws=None):
    args = _validate(name, args)
    ws = ws or workspace()
    if name == "marker_screen":
        return marker_report(**args)
    if name == "cohort_counts":
        return cohort_counts(ws, args["subset"])
    if name == "drg_overview":
        return overview(ws)
    if name == "trajectory":
        tr = ws.report["trajectory"]
        text = "\n".join(x for x in [branch_summary(ws.report, []), *tr["skipped"], tr["limit"]] if x)
        return result("背根神经节 · 路径假设", text, {"method": tr["method"]}, DRG,
                      [ws.index.entries[k] for k in tr["source_ids"]])
    if name == "literature_search":
        return literature(ws, args["query"])
    key = args["group"].lower().removeprefix("l")
    if name == "gene_detection":
        return detection(ws, key, args["genes"])
    return group_info(ws, key)


def local_answer(question, selected=None, ws=None):
    """Deterministic routing only. Do not send free text to a remote service."""
    ws = ws or workspace()
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 400:
        raise ValueError("请填写 1 到 400 个字符的问题")
    q = unicodedata.normalize("NFKC", question).upper().replace("–", "-")
    tokens = re.findall(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", q)
    keys = list(dict.fromkeys(re.findall(r"(?<![A-Z0-9])(?:L|群|簇)\s*(\d+)(?![A-Z0-9])", q)))
    scoped = [t for t in tokens if re.fullmatch(r"(?:EMB\d+|HT?\d+[A-Z]?|CS\d+(?:-\d+)?)", t)]
    genes = list(dict.fromkeys(ALIASES.get(t, t) for t in tokens if ALIASES.get(t, t) in ws.genes))
    if any(w in q for w in ("文献", "论文", "PAPER", "LITERATURE", "双细胞", "背景污染")):
        return literature(ws, question + " " + " ".join(genes))
    if not keys and (any(w in q for w in ("标记筛选", "联合标记", "识别感觉", "筛出")) or (
            (scoped or "三叉" in q or "颅面" in q or "基板" in q or "头部" in q)
            and any(w in q for w in ("一起出现", "共检出", "共表达", "同检", "识别")))):
        return from_question(q)
    if scoped or any(t in tokens for t in ("TG", "XU", XU)) or any(w in q for w in ("头部", "胚胎数", "三叉")):
        if genes or any(t in q for t in ("表达", "检出", "UMI")):
            raise ValueError("无法查询单份样本的基因表达。请改问“联合标记筛选 CS12 POU4F1 ISL1”，或选择 DRG 群。")
        return cohort_counts(ws, " ".join(scoped) if scoped else "all")
    if any(w in q for w in ("拟时序", "路径", "轨迹", "PSEUDOTIME", "TRAJECTORY")):
        return run_tool("trajectory", {}, ws)
    if len(keys) > 1:
        raise ValueError("请一次指定一个群，或用“所有群”查看各群检出率。")
    if selected is not None:
        ws.group(selected)
    key = keys[0] if keys else selected
    if any(word in q for word in ("所有群", "哪些群", "哪个群", "全体", "ALL", "最高")):
        key = "all"
    if any(word in q for word in ("质控", "映射", "参考集", "多少群", "概览", "OVERVIEW", "QC")) and not genes and not keys:
        return overview(ws)
    if genes or any(w in q for w in ("表达", "检出", "UMI")):
        symbols = set(re.findall(r"(?<![a-zA-Z0-9])[A-Z][A-Z0-9-]+(?![a-zA-Z0-9])", question))
        ignore = {"UMI", "RNA", "DRG", DRG, "ALL", "AND", "OR", "IN", "GW", "QC"}
        unknown = [t for t in tokens if (t in symbols or re.fullmatch(r"[A-Z]+\d+[A-Z]*", t))
                   and not re.fullmatch(r"L\d+", t) and t not in ALIASES and t not in ws.genes
                   and t not in ignore]
        if unknown:
            raise ValueError("当前面板或分组不支持 " + "、".join(unknown) + "，无法计算该项检出率。")
        return detection(ws, key or "all", " ".join(genes))
    if key and key != "all" and (keys or any(w in q for w in (
            "身份", "候选", "证据", "反例", "冲突", "争议", "标注", "亚型", "这个群", "该群", "判断", "局限", "GROUP"))):
        return group_info(ws, key)
    if "DRG" in tokens or DRG in tokens or "背根神经节" in q:
        return overview(ws)
    return literature(ws, question)
