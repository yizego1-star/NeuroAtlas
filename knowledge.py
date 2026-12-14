"""Search and validate the public evidence index and summarize analysis results."""

import hashlib
import json
import re
from collections import Counter
from math import log
from pathlib import Path
from urllib.parse import urlsplit

from evidence import LIBRARY


def tokens(text):
    for word in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*|[\u4e00-\u9fff]+", text.casefold()):
        if word.isascii():
            yield word
        elif len(word) > 1:
            yield from (word[i:i + 2] for i in range(len(word) - 1))


def checked(entry):
    if not isinstance(entry, dict):
        raise TypeError("每行证据必须为一张 JSON 证据卡")
    for key in ("id", "type", "context", "title", "summary", "limit", "citation"):
        if not isinstance(entry.get(key), str) or not entry[key].strip():
            raise ValueError(f"知识条目缺少 {key}")
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", entry["id"]):
        raise ValueError("证据 ID 只能使用字母、数字、句点、下划线和短横线")
    for key in ("url", "data_url"):
        if key in entry:
            link = urlsplit(entry[key])
            if link.scheme != "https" or not link.hostname:
                raise ValueError("公共文献需提供 HTTPS 来源链接")
    for name in ("genes", "terms"):
        if not isinstance(entry.get(name), list) or not all(isinstance(x, str) and x for x in entry[name]):
            raise ValueError(f"{name} 必须是字符串列表")
    if entry.get("stance", "context") not in {"support", "conflict", "context"}:
        raise ValueError("stance 应为 support、conflict 或 context")
    clean = {**entry, "genes": [g.upper() for g in entry["genes"]]}
    clean.pop("digest", None)
    digest = hashlib.sha256(json.dumps(clean, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if entry.get("digest", digest) != digest:
        raise ValueError(f"证据 {entry['id']} 与记录的摘要不匹配")
    return {**clean, "digest": digest}


ALIASES = {"BRN3A": "POU4F1", "ISLET1": "ISL1", "TRKA": "NTRK1", "TRKB": "NTRK2",
           "TRKC": "NTRK3", "NGN1": "NEUROG1", "NGN2": "NEUROG2", "DELTA1": "DLL1"}


def sources():
    supplement = Path(__file__).with_name("evidence_v1.json")
    papers = json.loads(supplement.read_text(encoding="utf-8"))["sources"]
    return Index([*LIBRARY["sources"], *papers])


class Index:
    def __init__(self, entries):
        self.entries = {}
        self.documents = {}
        self.df = Counter()
        for entry in entries:
            row = checked(entry)
            key = row["id"]
            if key in self.entries:
                raise ValueError(f"证据 ID 重复 {key}")
            self.entries[key] = row
            body = " ".join([row["context"], row["title"], row["summary"], row["limit"],
                             row["citation"], *row["terms"], *row["genes"]])
            terms = Counter(tokens(body))
            self.documents[key] = terms
            self.df.update(terms.keys())
        self.avg_length = sum(sum(v.values()) for v in self.documents.values()) / max(1, len(entries))

    def search(self, query, limit=5):
        words = set(tokens(query))
        hits = []
        for key, terms in self.documents.items():
            common = words.intersection(terms)
            if not common:
                continue
            length = sum(terms.values()) / self.avg_length
            score = 0.0
            for word in common:
                idf = log(1 + (len(self.documents) - self.df[word] + 0.5) / (self.df[word] + 0.5))
                score += idf * terms[word] * 2.2 / (terms[word] + 1.2 * (0.25 + 0.75 * length))
            hits.append((score, key))
        return [key for _, key in sorted(hits, key=lambda pair: (-pair[0], pair[1]))[:limit]]

    def validate(self, ids):
        for key in ids:
            if key not in self.entries:
                raise ValueError(f"未找到引用 {key}")


def branch_summary(report, candidates):
    selected = {item["id"] for item in candidates}
    rows = []
    for branch in report["trajectory"]["paths"]:
        if selected and branch["id"] not in selected:
            continue
        anchors = " → ".join(f"{a['stage']} 群 {a['group']}" for a in branch["anchors"])
        rows.append(f"{branch['name']} · 全任务中 {branch['reachable']}/{branch['terminals']} 枚候选终点可达。"
                    f"代表路线为 {anchors}。{branch.get('stability', '')}")
    return "\n".join(rows)


def group_summary(group, genes, candidates):
    lines = []
    measured = {row["gene"]: row["n"] for row in group["markers"]}
    for gene in genes:
        if gene in measured:
            count = measured[gene]
            value = f"{count}/{group['n']} 枚检出" if count is not None else "矩阵缺少该特征"
            lines.append(f"{gene} · {value}。")
        controls = []
        for contrast in group.get("contrasts", []):
            row = next((r for r in contrast["top"] + contrast["panel"] if r["gene"] == gene), None)
            if row:
                controls.append(f"群 {contrast['group']} {row['other']:.1%}（log₂FC {row['log2fc']:+.2f}）")
        if controls:
            lines.append(f"{gene} 对照群检出率及本群相对差异 · " + "、".join(controls) + "。")
    for row in group["pairs"]:
        if set(row["genes"]) <= set(genes) and row["n"] is not None:
            lines.append(f"{' + '.join(row['genes'])} 在同一细胞检出 {row['n']}/{group['n']} 枚。")
    for c in candidates:
        if c["measured"]:
            lines.append(f"{c['name']} · {' + '.join(c['genes'])} 同时满足感觉组合及排除条件 "
                         f"{c['count']}/{group['n']} 枚，达到 3 枚的样本有 {len(c['samples'])} 个。")
        else:
            lines.append(f"{c['name']}组合所需基因不全，当前矩阵无法评估。")
    if candidates or not genes:
        lines.insert(0, f"群 {group['id']} · {group['title']}，{group['support']}。"
                        f"神经元与感觉组合同时检出 {group['core']}/{group['n']} 枚。")
    return "\n".join(lines)
