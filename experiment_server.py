"""Opt-in routes for the local RNA workbench. All assets are explicitly listed."""

import json
from urllib.parse import parse_qs, urlsplit

import experiment_store
from audit_research import verify_experiment
from bench_study import start
from intake import ROOT
from research import RESEARCH, ResearchError
from research_report import render
from server import Handler

ASSETS = {
    "/bench": ("bench.html", "text/html"),
    "/bench.css": ("bench.css", "text/css"),
    **{"/" + name: (name, "text/javascript") for name in
       ("bench.js", "bench-ui.js", "bench-data.js", "bench-result.js")},
}


class WorkspaceHandler(Handler):
    experiments_enabled = True

    def do_GET(self):
        if not self.trusted():
            return self.send(403, {})
        try:
            url = urlsplit(self.path)
            if url.path in ASSETS:
                name, mime = ASSETS[url.path]
                return self.send(200, (ROOT / "web" / name).read_bytes(), mime)
            query = parse_qs(url.query, keep_blank_values=True, max_num_fields=10)
            store = experiment_store.EXPERIMENTS
            if url.path == "/api/experiments":
                if "job" in query:
                    return self.send(200, store.status(query["job"][0]))
                if "genes" in query:
                    return self.send(200, store.genes(query["id"][0], query["genes"][0]))
                if "labels" in query:
                    return self.send(200, store.get(query["id"][0]).local_labels)
                return self.send(200, store.list())
            if url.path in ("/api/research", "/api/research/report"):
                if not query and url.path == "/api/research":
                    return self.send(200, RESEARCH.describe())
                item = RESEARCH.get(query["id"][0])
                if url.path.endswith("/report"):
                    name = "NeuroAtlas-" + item["id"] + ".html"
                    return self.send(200, render(item).encode(), "text/html", name)
                return self.send(200, item)
        except (KeyError, OSError, TypeError):
            return self.send(404, {"error": "无法找到数据或研究记录。"})
        except ValueError as exc:
            return self.send(400, {"error": str(exc)})
        return super().do_GET()

    def do_POST(self):
        if not self.path.startswith(("/api/experiments/", "/api/research/")):
            return super().do_POST()
        if not self.trusted() or self.headers.get("Origin") != "http://" + self.headers["Host"]:
            return self.send(403, {"error": "仅允许本机工作台操作。"})
        try:
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                return self.send(400, {"error": "缺少有效的请求长度。"})
            size = int(self.headers["Content-Length"])
            store = experiment_store.EXPERIMENTS
            if self.path == "/api/experiments/upload":
                return self.send(200, store.upload(self, size))
            if not 0 < size <= 32768:
                return self.send(413, {})
            if self.headers.get_content_type() != "application/json":
                return self.send(415, {})
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise TypeError("请检查请求参数。")
            if self.path == "/api/research/settings":
                return self.send(200, RESEARCH.configure(body))
            if self.path == "/api/research/cancel":
                return self.send(202, RESEARCH.cancel(body["id"]))
            op = self.path.removeprefix("/api/experiments/")
            if op in ("synthetic", "example"):
                return self.send(202, store.begin(op))
            if op == "cancel":
                return self.send(200, store.status(body["id"], cancel=True))
            if op == "remove":
                with RESEARCH.lock:
                    active = ((RESEARCH.record or {}).get("plan") or {}).get("dataset", {})
                    if active.get("id") == body["id"]:
                        raise ValueError("正在使用这份数据，研究结束后才能释放。")
                    result = store.remove(body["id"])
                return self.send(200, result)
            if op == "start":
                with RESEARCH.lock:
                    result = start(RESEARCH, store, body, workspace=getattr(self.server, "ws", None))
                return self.send(202, result)
            if op == "recheck":
                record = RESEARCH.get(body["id"])
                return self.send(200, verify_experiment(record, store.get(body["dataset"])))
        except ResearchError as exc:
            return self.send(503, {"error": str(exc)})
        except (TypeError, KeyError, RecursionError, UnicodeError, json.JSONDecodeError):
            return self.send(400, {"error": "请检查输入格式与参数。"})
        except OSError:
            return self.send(400, {"error": "无法读取所选研究或写入本机记录。"})
        except ValueError as exc:
            return self.send(400, {"error": str(exc)})
        return self.send(404, {})
