"""Replay experimental calls against the same matrix, without contacting a model."""

from experiment_tools import ExperimentTools
from intake import iso_time
from research import digest, validated_report


def verify_steps(steps, experiment):
    observed = []
    for i, step in enumerate(steps, start=1):
        if step["id"] != f"E{i}":
            raise ValueError("工具记录编号不连续。")
        initial = {k: step[k] for k in ("title", "summary", "links", "details")}
        name, args = step["tool"], step["arguments"]
        if not name.startswith("experiment_"):
            continue
        if not step.get("sha256"):
            raise ValueError("实验结果缺少校验摘要。")
        current = experiment.call(name, args)
        stored, replayed = digest(initial), digest(current)
        observed.append({
            "id": step["id"], "tool": step["tool"], "arguments": step["arguments"],
            "stored_sha256": stored, "replayed_sha256": replayed,
            "match": stored == replayed == step["sha256"],
            "method": "在同一版本的实验矩阵上重新计算",
        })
    return observed


def verify_experiment(record, dataset):
    if record.get("plan", {}).get("dataset", {}).get("fingerprint") != dataset.uid:
        raise ValueError("重新计算需要原始矩阵、相同注释和导入选项。")
    if record.get("status") != "complete":
        raise ValueError("请等待实验研究完成。")
    validated_report(record["result"], record["steps"])
    checks = verify_steps(record["steps"], ExperimentTools(dataset))
    if not checks:
        raise ValueError("这份报告没有针对所选实验的计算记录。")
    return {"checked": iso_time(), "results": checks, "all_results_match": all(r["match"] for r in checks)}
