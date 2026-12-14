"""Predefined, falsifiable DRG hypotheses. Query annotations never define a candidate."""

import numpy as np

from analysis import frequencies
from evidence import MARKERS

HYPOTHESES = {
    "proprioceptor": ("本体感觉", ("NTRK3", "RUNX3"), "能否在肌梭相关投射中定位双阳性细胞，并检测牵张响应？"),
    "mechanoreceptor": ("机械感觉", ("NTRK2", "RET"), "双阳性细胞在触觉终末附近是否富集，能否响应低阈值机械刺激？"),
    "nociceptor": ("伤害感受", ("NTRK1", "RUNX1"), "候选细胞在后续阶段能否表现出对伤害性刺激的选择性响应？"),
}
PAIRS = [
    ("POU4F1", "ISL1"), ("SIX1", "EYA1"), ("SOX10", "SOX2"), ("SOX10", "PLP1"),
    ("POU4F1", "NEUROD1"), ("ISL1", "NEUROD1"), ("POU4F1", "EYA1"),
    ("POU4F1", "TUBB3"), ("ISL1", "EYA1"), ("POU4F1", "STMN2"),
    ("ISL1", "MNX1"), ("ISL1", "LHX3"), ("NTRK3", "DCC"),
    *(item[1] for item in HYPOTHESES.values()),
]
PANEL = sorted(MARKERS | {gene for pair in PAIRS for gene in pair})


class Signals:
    def __init__(self, data):
        self.genes = {}
        self.empty = np.zeros(len(data.obs), dtype=bool)
        for gene in PANEL:
            if gene in data.genes:
                self.genes[gene] = data.counts[:, data.genes.get_loc(gene)].toarray().ravel() > 0
        neuron = sum(self.hit(gene).astype(int) for gene in ("TUBB3", "STMN2", "ELAVL3", "DCX", "SNAP25")) >= 2
        sensory = (self.hit("POU4F1") & self.hit("ISL1")) | (
            self.hit("PRPH") & (self.hit("POU4F1") | self.hit("ISL1"))
        )
        self.sensory = neuron & sensory
        self.motor = self.hit("ISL1") & (self.hit("MNX1") | self.hit("LHX3"))
        self.glia = self.hit("SOX10") & (self.hit("MPZ") | self.hit("PLP1"))
        self.root = self.hit("SOX10") & (self.hit("FOXD3") | self.hit("SOX2")) & ~self.glia
        self.mid = (self.hit("NEUROG1") | self.hit("NEUROG2") | self.hit("NEUROD1")) & (
            self.hit("DCX") | self.hit("ISL1") | self.hit("POU4F1")
        )
        self.end = {key: self.pair(pair) & self.sensory & ~self.motor & ~self.glia
                    for key, (_, pair, _) in HYPOTHESES.items()}

    def hit(self, gene):
        return self.genes.get(gene, self.empty)

    def pair(self, pair):
        return self.hit(pair[0]) & self.hit(pair[1])

    def markers(self, mask):
        return [{"gene": gene, "n": int(self.hit(gene)[mask].sum()) if gene in self.genes else None}
                for gene in PANEL]

    def pairs(self, mask):
        return [{"genes": list(pair), "n": int(self.pair(pair)[mask].sum())
                 if all(g in self.genes for g in pair) else None} for pair in PAIRS]


def supported_samples(obs, mask):
    return {sample: count for sample, count in frequencies(obs["sample"][mask]).items() if count >= 3}


def characterize(data, mask, signals, neighbors, predicted, eligible, index):
    obs = data.obs
    n = int(mask.sum())
    votes = frequencies(predicted[mask])
    mapped = sum(votes.values())
    dominant = next(iter(votes), "")
    candidates = []
    conflicts = []
    questions = []
    for key, (name, pair, question) in HYPOTHESES.items():
        selection = signals.end[key]
        observed = mask & selection
        count = int(observed.sum())
        rate = count / n
        controls = [float(selection[other].mean()) for other in neighbors]
        supported = supported_samples(obs, observed)
        evidence_ids = index.search(" ".join(pair), limit=4)
        if "faure-branches" not in evidence_ids:
            evidence_ids.append("faure-branches")
        if key in {"proprioceptor", "nociceptor"} and "lu-drg" not in evidence_ids:
            evidence_ids.append("lu-drg")
        # Include all contradictory curated notes even if they rank below background literature.
        for source_id, row in index.entries.items():
            if (row.get("stance") == "conflict" and set(row["genes"]).intersection(pair)
                    and source_id not in evidence_ids):
                evidence_ids.append(source_id)
        index.validate(evidence_ids)
        enough = count >= 5 and rate >= 0.08
        enriched = bool(controls) and rate >= max(controls) + 0.05
        matched = mapped >= max(5, n * 0.25) and votes.get(key, 0) / mapped >= 0.6
        donors = frequencies(obs.donor[observed])
        candidates.append({
            "id": key, "name": name, "genes": list(pair), "count": count, "rate": rate,
            "measured": all(g in signals.genes for g in pair),
            "neighbor_rates": controls, "specific": enriched, "enough": enough,
            "reference_match": matched, "samples": supported,
            "donors": {k: v for k, v in donors.items() if v >= 3},
            "source_ids": evidence_ids, "question": question,
        })
    candidates.sort(key=lambda x: -x["rate"])
    best, runner = candidates[:2]
    core = int((signals.sensory & mask).sum())
    broad = core >= 5 and core / n >= 0.30
    tissue = set(obs.region[mask]) == {"DRG"}
    title = "外周感觉神经元候选" if broad else "身份待定"
    level = "仅有表达线索" if broad else "证据不足"
    if (signals.glia[mask].mean() >= 0.1 or signals.motor[mask].mean() >= 0.05):
        conflicts.append("胶质或运动神经信号并存，需排查混群和双细胞。")
    if best["enough"] and runner["enough"] and best["rate"] - runner["rate"] < 0.05:
        conflicts.append("前两种亚型组合的共检出率相差不足 5 个百分点。")
    if mapped >= max(5, n * 0.25) and votes[dominant] >= mapped * 0.6 and dominant not in {
        *HYPOTHESES, "precursor1", "precursor2", "sensory neuron progenitor", "C-LTMR",
    }:
        title = "身份待定"
        conflicts.append(f"参考映射主要指向 {dominant}，需复核环境 RNA 和非感觉细胞来源。")
    elif best["enough"] and mapped >= max(5, n * 0.25) and dominant != best["id"]:
        conflicts.append(f"同阶段映射最多为 {dominant}，和表达排名首位的组合不一致。")
    for key in best["source_ids"]:
        row = index.entries[key]
        if row.get("stance") == "conflict" and set(row["genes"]).intersection(best["genes"]):
            conflicts.append(f"知识库存在相反观察 [{key}] {row['summary']}")
    if not tissue:
        conflicts.append("该部位与背根神经节参考不匹配，需核对颅感觉基板和中枢神经元等解释。")
    if broad and best["enough"] and tissue and not conflicts:
        if best["specific"] or best["reference_match"]:
            title = best["name"] + "神经元候选"
            level = "组合与参考支持，邻群待区分" if best["reference_match"] else "仅组合与邻群支持"
            if best["reference_match"] and best["specific"]:
                level = "组合与参考一致"
                if len(best["donors"]) >= 2:
                    level += "，有多供体观察"
        questions.append(best["question"])
    if conflicts and broad:
        level = "解释有争议"
    if not best["specific"] and best["enough"]:
        conflicts.append("相邻群对照不足，或该组合未比所有对照高出 5 个百分点。")
    if signals.pair(("NTRK3", "DCC"))[mask].mean() >= 0.05:
        conflicts.append("NTRK3 与 DCC 共检出。人 DRG 中还需核对伤害感受亚型 [lu-drg]。")
    if max(frequencies(obs["sample"][mask]).values()) / n > 0.9:
        conflicts.append("超过九成细胞来自同一样本，需排除阶段或批次驱动的聚类。")
    if not best["measured"] or not all(c["measured"] for c in candidates):
        conflicts.append("部分候选组合缺失测量特征，无法完整比较。")
    if not mapped:
        conflicts.append("没有通过同阶段、同部位映射阈值的参考标签。")
    if len(best["donors"]) < 2:
        questions.append("能否在同阶段、同取材部位的独立供体中复现组合和邻群差异？")
    questions.append("在相邻组织切片中共同定位神经元、感觉和反向标记，能否排除混群及环境 RNA？")
    return {
        "title": title, "support": level, "core": core, "candidates": candidates,
        "mapped": votes, "eligible": int(eligible[mask].sum()),
        "conflicts": conflicts, "questions": questions,
    }
