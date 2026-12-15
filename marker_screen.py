"""Screen single markers and same-cell combinations against public author annotations."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from knowledge import ALIASES

EXAMPLE = Path(__file__).resolve().parent / "examples" / "marker_screen.json"
SHA256 = "be0f232cdde1c2483b061c668f36526e9e4310a92924701508521db61238870d"
GENES = ["POU4F1", "ISL1", "NEUROD1", "NEUROG1", "TUBB3"]
SOURCES = {
    "xu": {
        "name": "GSE157329", "unit": "胚胎", "stages": ["CS12", "CS13-14", "CS15-16"],
        "url": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE157329",
        "limit": "ht7 同时包含头部与上躯干。CS12 只有一个胚胎。h9a 和 h9b 按同一胚胎统计。",
    },
    "drg": {
        "name": "GSE245310", "unit": "样本", "stages": ["GW7", "GW8", "GW9", "GW10", "GW12", "GW14", "GW15", "GW17", "GW21"],
        "url": "https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE245310",
        "limit": "这里统计完整公开矩阵中的核，范围大于 DRG 地图的抽样分析集。样本号无法确认独立供体。",
    },
    "face": {
        "name": "人颅面图谱", "unit": "供体", "stages": ["CS12", "CS13", "CS14", "CS16", "CS17", "CS20"],
        "url": "https://cellxgene.cziscience.com/collections/690fb28b-e364-4d3d-8934-bae50ae93857",
        "limit": "使用完整颅面图谱的单核计数。sensory.CNCC 是原作者的亚群名，其谱系来源仍需独立验证。",
    },
}
COHORTS = {
    "head": ("xu", "头部相关样本 · 感觉类", {"TG", "DRG"}),
    "tg": ("xu", "头部相关样本 · 三叉神经节", {"TG"}),
    "drg": ("drg", "背根神经节 · 四种感觉神经元亚型", {"drg"}),
    "face": ("face", "颅面 · sensory.CNCC", {"face"}),
    "placode": ("face", "颅面 · 神经基板", {"placode"}),
}


def options():
    return {
        "genes": GENES,
        "cohorts": {k: {"label": label, "stages": SOURCES[src]["stages"]}
                    for k, (src, label, _) in COHORTS.items()},
    }


@lru_cache(maxsize=1)
def example():
    raw = EXAMPLE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("标记汇总校验失败，请核对文件版本。")
    data = json.loads(raw)
    if data["genes"] != GENES:
        raise ValueError("基因面板顺序不匹配。")
    return data


def rate(x, n):
    return f"{x / n:.1%}" if n else "无分母"


def screen(genes, cohort, stage, threshold):
    """Read binned UMI frequencies. The joint rule must hold in the same cell or nucleus."""
    if not 1 <= len(genes) <= 5 or len(set(genes)) != len(genes) or not set(genes) <= set(GENES):
        raise ValueError("请选择 1–5 个不同的标记。公开面板包含 " + "、".join(GENES) + "。")
    if cohort not in COHORTS or threshold not in (1, 2):
        raise ValueError("筛选组或门槛无效。")
    key, _, targets = COHORTS[cohort]
    if stage != "all" and stage not in SOURCES[key]["stages"]:
        raise ValueError("该图谱支持 " + "、".join(SOURCES[key]["stages"]) + "。")
    data = example()
    indices = {gene: GENES.index(gene) for gene in genes}
    joint = " + ".join(genes)
    rules = {g: [0, 0, 0, 0] for g in [*genes, joint]}
    units = defaultdict(lambda: [0, 0, 0, 0])
    branches = {"TG": [0, 0], "DRG": [0, 0]} if key == "xu" else {}
    rest = Counter()
    for age, unit, subtype, group, histogram in data["studies"][key]:
        if stage != "all" and age != stage:
            continue
        offset = 0 if group in targets else 2
        by_unit = units[f"{age} / {unit}"]
        for pattern, n in histogram.items():
            detected = {g: int(pattern[i]) >= threshold for g, i in indices.items()}
            hit = all(detected.values())
            detected[joint] = hit
            for name, passed in detected.items():
                rules[name][offset] += n if passed else 0
                rules[name][offset + 1] += n
            by_unit[offset] += n if hit else 0
            by_unit[offset + 1] += n
            if group in branches:
                branches[group][0] += n if hit else 0
                branches[group][1] += n
            if hit and offset == 2:
                rest[subtype] += n
    if not rules[joint][1] or not rules[joint][3]:
        raise ValueError("没有可比较的目标组或非目标组。")
    return {
        "threshold": threshold, "rules": rules, "units": dict(units),
        "other_labels": dict(rest.most_common(5)), "branches": branches,
    }


def marker_report(genes, cohort="head", stage="all"):
    genes = [ALIASES.get(token, token) for token in genes.upper().split()]
    first = screen(genes, cohort, stage, 1)
    screens = [first]
    key, label, _ = COHORTS[cohort]
    src = SOURCES[key]
    joint = " + ".join(genes)
    a, n, b, m = first["rules"][joint]
    scope = label + " · " + ("全部阶段" if stage == "all" else stage)
    lines = [(f"{scope}。同一细胞或核内每个基因至少 1 个计数，筛出 {a+b} 个，其中 {a} 个符合目标标注。"
             f"共找回 {a}/{n}（{rate(a, n)}），漏掉 {n-a} 个。其他标注中有 {b}/{m} 命中。")]
    if a + b:
        strict = screen(genes, cohort, stage, 2)
        screens.append(strict)
        x, _, y, _ = strict["rules"][joint]
        lines.append(f"门槛提高到每个基因至少 2 个计数，筛出 {x+y} 个，其中 {x} 个符合标注，漏掉 {n-x} 个。")
    lines.append("仅与原作者标注比较。未检出可能受测序深度影响，无法单凭这些数字确认身份或评估模型。")
    lines.append(src["limit"])
    aliases = {"POU4F1": "Brn3a", "ISL1": "Islet1"}
    terms = [f"({g}[tiab] OR {aliases[g]}[tiab])" if g in aliases else f"{g}[tiab]" for g in genes]
    query = " AND ".join(terms + ['(sensory[tiab] OR trigeminal[tiab] OR "dorsal root"[tiab])'])
    return {
        "title": "联合标记筛选 · " + joint, "summary": "\n".join(lines),
        "details": {
            "genes": genes, "cohort": cohort, "stage": stage, "unit": src["unit"], "screens": screens,
            "columns": ["目标中命中", "目标总数", "其他中命中", "其他总数"], "source": dict(example()["sources"][key]),
        },
        "links": [{"label": src["name"], "url": src["url"]},
                  {"label": "在 PubMed 查相关题录", "url": "https://pubmed.ncbi.nlm.nih.gov/?" + urlencode({"term": query})}],
    }


def from_question(question):
    """Resolve explicit screening questions without silently dropping unknown genes or stages."""
    matches = [name for pattern, name in [
        (r"三叉|TRIGEMINAL|\bTG\b", "tg"), (r"背根|\bDRG\b|GSE245310", "drg"),
        (r"基板|PLACOD", "placode"), (r"CNCC", "face"),
    ] if re.search(pattern, question, re.ASCII)]
    if len(matches) > 1 or re.search("机制|因果|调控|轨迹|聚类|差异表达|或者|二选一|至少一个", question):
        raise ValueError("一次只比较一个目标的单基因和同时检出，请核对筛选条件。")
    cohort = matches[0] if matches else ("face" if "颅面" in question else "head")
    if ("颅面" in question and cohort not in ("face", "placode")) or (
            ("GSE157329" in question or "头部" in question) and cohort not in ("head", "tg")):
        raise ValueError("目标与图谱不匹配，请一次选择一组。")
    tokens = re.findall(r"[A-Z][A-Z0-9-]*", question)
    stages = list(dict.fromkeys(t for t in tokens if re.fullmatch(r"(?:CS|GW)\d+(?:-\d+)?", t)))
    if len(stages) > 1:
        raise ValueError("请一次选择一个阶段，或省略阶段以查看全部样本。")
    genes = []
    for token in tokens:
        symbol = ALIASES.get(token, token)
        if token in stages or token in {"TG", "DRG", "CNCC", "SENSORY", "RNA", "UMI", "AND", "XU", "GSE157329", "GSE245310"}:
            continue
        if symbol not in GENES:
            raise ValueError(f"筛选不支持 {token}。请选择图谱、阶段和已收录的基因。")
        if symbol not in genes:
            genes.append(symbol)
    return marker_report(" ".join(genes), cohort, stages[0] if stages else "all")
