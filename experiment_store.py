"""Import a browser selection or a known example on the loopback server."""

import json
import re
import tempfile
import threading
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

from experiment_data import GENE, Dataset, InputError, load, matrix_files, plain_label
from intake import LOCAL, ROOT, iso_time

SYNTHETIC = ROOT / "examples" / "synthetic.csv"
MANIFEST = LOCAL / "GSE245310_manifest.json"
EXAMPLE = LOCAL / "GSE245310_query.h5ad"
LIMIT = 1024**3
MAX_MEMORY = 1500 * 1024**2
BLOCK = 256 * 1024


def valid_name(name):
    return (
        isinstance(name, str)
        and name.isprintable()
        and 0 < len(name.encode()) <= 255
        and not name.startswith(".")
        and "/" not in name
        and "\\" not in name
    )


def inspect_request(spec):
    if not isinstance(spec, dict) or set(spec) - {"files", "annotation", "options"}:
        raise InputError("数据选择无效。")
    items, annotation, options = spec.get("files"), spec.get("annotation", ""), spec.get("options", {})
    if not isinstance(items, list) or not 1 <= len(items) <= 4 or not isinstance(annotation, str):
        raise InputError("请选择一个计数矩阵，可以附一份注释表。")
    if not isinstance(options, dict) or set(options) - {"layer", "stage", "sample", "region"}:
        raise InputError("未知的导入选项。")
    if options.get("layer", "") not in ("", "counts", "X", "raw") or not all(
        v == "" or plain_label(v) for v in options.values()
    ):
        raise InputError("请检查计数层和样本信息，不要填写条码、路径或敏感信息。")
    keys = {"name", "size"}
    names, total = [], 0
    for item in items:
        if (
            not isinstance(item, dict)
            or set(item) != keys
            or not valid_name(item.get("name"))
            or type(item.get("size")) is not int
            or item["size"] < 1
        ):
            raise InputError("请选择非空的数据文件，名称中不能含路径。")
        total += item["size"]
        names.append(item["name"])
    if len({n.casefold() for n in names}) != len(names):
        raise InputError("多个文件同名，请检查矩阵与注释。")
    if total > LIMIT:
        raise InputError("单次导入最多 1 GiB，请按样本拆分。")
    matrix_files(names, annotation)
    return items, names, annotation, options, total


class Store:
    def __init__(self):
        self.lock = threading.RLock()
        self.datasets = {}
        self.jobs = {}
        self.pending = None

    def list(self):
        with self.lock:
            return {
                "datasets": [d.describe() for d in reversed(list(self.datasets.values()))],
                "example": EXAMPLE.is_file() and MANIFEST.is_file(),
                "importing": self.pending,
            }

    def get(self, key):
        with self.lock:
            if not isinstance(key, str) or key not in self.datasets:
                raise InputError("这份矩阵已释放或工作台已重启。请重新选择文件，历史结果仍可查看。")
            return self.datasets[key]

    def genes(self, key, text):
        dataset = self.get(key)
        if not isinstance(text, str) or len(text) > 64:
            raise InputError("请输入基因名。")
        q = text.strip().upper()
        return [v for v in dataset.data.genes if GENE.fullmatch(v) and v.startswith(q)][:20]

    def remove(self, key):
        with self.lock:
            self.get(key)
            del self.datasets[key]
            return {"removed": True}

    def _reserve(self, upload_id=None):
        with self.lock:
            if upload_id is not None and (
                not re.fullmatch("[0-9a-f]{16}", upload_id) or upload_id in self.jobs
            ):
                raise InputError("导入编号无效，请重新选择文件。")
            if self.pending:
                raise InputError("另一份数据正在读取，请等完成后再添加。")
            if len(self.datasets) >= 6:
                raise InputError("已打开 6 份数据，请先移除暂时不用的矩阵。")
            if len(self.jobs) >= 20:
                del self.jobs[next(iter(self.jobs))]
            key = upload_id or uuid4().hex[:16]
            self.jobs[key] = {"id": key, "state": "reading", "phase": "准备读取", "percent": 0}
            self.pending = key
            return key

    def status(self, key, cancel=False):
        with self.lock:
            if not isinstance(key, str) or key not in self.jobs:
                raise InputError("导入记录已失效，请查看实验数据列表。")
            job = self.jobs[key]
            if cancel and key == self.pending:
                job.update(cancel=True, phase="正在停止导入")
            return dict(job)

    def _load(self, key, origin, spec, stream=None):
        def update(phase, percent):
            with self.lock:
                if self.jobs[key].get("cancel"):
                    raise InputError("已停止导入，临时文件已清理。")
                self.jobs[key].update(phase=phase, percent=percent)

        try:
            if origin == "synthetic":
                update("读取模拟计数", 40)
                data = load(SYNTHETIC.parent, [SYNTHETIC.name])
                name = "三期计数示例（仅供试用）"
                opts = {}
            elif origin == "example":
                from public_drg import manifest

                update("校验公开数据版本", 15)
                try:
                    receipt = json.loads(MANIFEST.read_text(encoding="utf-8"))
                    if manifest(receipt["cap"]) != receipt:
                        raise ValueError
                except (OSError, ValueError, KeyError, TypeError):
                    raise InputError("公开数据缺失或与记录不符，请用 public_drg.py 重新准备。") from None
                update("读取公开背根神经节计数", 40)
                data = load(EXAMPLE.parent, [EXAMPLE.name])
                name = "人胚背根神经节 · GSE245310 抽样"
                opts = {}
            else:
                items, names, annotation, opts, total = spec
                already = 0
                with tempfile.TemporaryDirectory(prefix="neuroatlas-") as tmp:
                    folder = Path(tmp)
                    for item in items:
                        with (folder / item["name"]).open("xb") as f:
                            left = item["size"]
                            while left:
                                part = stream.read(min(BLOCK, left))
                                if not part:
                                    raise InputError("未收到完整的文件，请重新选择。")
                                f.write(part)
                                left -= len(part)
                                update("从本机读取文件", int((already + item["size"] - left) / total * 85))
                        already += item["size"]
                    update("检查原始计数、基因名和细胞编号", 90)
                    data = load(folder, names, annotation, opts)
                    name = matrix_files(names, annotation)
                    if name == "10x":
                        name = "10x · " + (opts.get("sample") or "RNA 矩阵")
            update("汇总分组和可用细胞", 96)
            dataset = Dataset(data, origin, name, opts)
            with self.lock:
                update("整理结果", 99)
                prior = next(
                    (d for d in self.datasets.values() if d.uid == dataset.uid and d.origin == origin), None
                )
                if not prior:
                    if sum(d.memory for d in self.datasets.values()) + dataset.memory > MAX_MEMORY:
                        raise InputError("本机已打开的矩阵较大，请移除其他数据再试。")
                    self.datasets[dataset.id] = dataset
                self.jobs[key].update(
                    state="ready",
                    dataset=(prior or dataset).id,
                    phase="已就绪",
                    percent=100,
                    created=iso_time(),
                )
        except Exception as e:  # noqa: BLE001 - never return arbitrary parser output or paths
            msg = "文件解析失败。请检查文件格式、细胞编号、矩阵维度及原始计数。"
            if isinstance(e, InputError):
                msg = str(e)
            elif isinstance(e, UnicodeError):
                msg = "无法读取文字，请用 UTF-8 编码保存表格。"
            with self.lock:
                job = self.jobs[key]
                job.update(state="cancelled" if job.get("cancel") else "failed", phase=msg)
        finally:
            with self.lock:
                self.pending = None
        return self.status(key)

    def upload(self, handler, size):
        if not 0 < size <= LIMIT or handler.headers.get_content_type() != "application/octet-stream":
            raise InputError("请选择总大小在 1 GiB 以内的矩阵和注释文件。")
        try:
            spec = inspect_request(json.loads(unquote(handler.headers["X-Experiment"])))
        except (TypeError, KeyError, json.JSONDecodeError):
            raise InputError("文件清单无效，请重新选择。") from None
        if size != spec[-1]:
            raise InputError("文件大小与清单不符。")
        handler.connection.settimeout(90)
        return self._load(self._reserve(handler.headers.get("X-Import-Id")), "local", spec, handler.rfile)

    def begin(self, origin):
        if origin not in ("example", "synthetic"):
            raise InputError("请选择可用的来源。")
        key = self._reserve()
        threading.Thread(target=self._load, args=(key, origin, None), daemon=True).start()
        return self.status(key)


EXPERIMENTS = Store()
