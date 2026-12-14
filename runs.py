"""Local run receipts. A failed or interrupted analysis never replaces a complete result."""

import json
import re
from time import monotonic
from uuid import uuid4

from intake import LOCAL, iso_time, save_receipt
from knowledge import Index

RUNS = LOCAL / "runs"
VERSION = "0.1.0"


def is_public(record):
    return record.get("kind") == "public" and record.get("dataset") == "GSE245310"


def run_path(run_id):
    if not re.fullmatch(r"[a-f0-9]{16}", run_id):
        raise ValueError("任务编号无效")
    return RUNS / run_id


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def list_runs():
    records = []
    for path in RUNS.glob("*/status.json"):
        try:
            record = read_json(path)
            if is_public(record) and run_path(record["id"]) == path.parent:
                records.append(record)
        except (OSError, ValueError, KeyError):
            continue
    return sorted(records, key=lambda r: r["started"], reverse=True)


def get_report(run_id):
    path = run_path(run_id)
    status = read_json(path / "status.json")
    if not is_public(status) or status["id"] != run_id or status["state"] != "complete":
        raise ValueError("该任务尚未完成")
    report = read_json(path / "report.json")
    if not is_public(report) or report["id"] != run_id:
        raise ValueError("分析和回执的任务编号不符")
    index = Index(report["sources"])
    index.validate(report["trajectory"]["source_ids"])
    for group in report["groups"]:
        for item in group["candidates"]:
            index.validate(item["source_ids"])
    return report


class Run:
    def __init__(self, kind, dataset, parameters):
        self.id = uuid4().hex[:16]
        self.path = run_path(self.id)
        self.path.mkdir(parents=True, mode=0o700)
        self.status = {
            "id": self.id, "state": "running", "version": VERSION, "kind": kind, "dataset": dataset,
            "parameters": parameters, "started": iso_time(), "steps": [],
        }
        self.write()

    def write(self):
        save_receipt(self.path / "status.json", self.status)

    def step(self, name, function, *args, **kwargs):
        print(name, flush=True)
        item = {"name": name, "state": "running"}
        self.status["steps"].append(item)
        self.write()
        start = monotonic()
        result = function(*args, **kwargs)
        item.update(state="complete", seconds=round(monotonic() - start, 3))
        self.write()
        return result

    def fail(self, error):
        if self.status["steps"] and self.status["steps"][-1]["state"] == "running":
            self.status["steps"][-1]["state"] = "failed"
        message = str(error)[:240] if isinstance(error, ValueError) else type(error).__name__
        self.status.update(state="failed", error=message, ended=iso_time())
        self.write()

    def publish(self, result):
        status = {**self.status, "state": "complete", "ended": iso_time()}
        save_receipt(self.path / "report.json", {**status, **result})
        self.status = status
        self.write()
