"""Serve a local, offline workbench. Only the listed assets and data views are exposed."""

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bio_tools import local_answer, run_tool
from intake import ROOT
from marker_screen import options
from report import group_markdown
from workbench import Workspace

HOST = "127.0.0.1"
STATIC = {
    "/": ("index.html", "text/html"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/app.js": ("app.js", "text/javascript"),
    "/app.css": ("app.css", "text/css"),
}


class Handler(BaseHTTPRequestHandler):
    experiments_enabled = False

    def log_message(self, *args):
        pass

    def send(self, status, body, mime="application/json", filename=None):
        if mime == "application/json":
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'; object-src 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def trusted(self):
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        return (host in (f"{HOST}:{self.server.server_port}", f"localhost:{self.server.server_port}")
                and (origin is None or origin == "http://" + host)
                and self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none"))

    def do_GET(self):
        if not self.trusted():
            return self.send(403, {})
        if self.path in STATIC:
            name, mime = STATIC[self.path]
            return self.send(200, (ROOT / "web" / name).read_bytes(), mime)
        if self.path == "/api/view":
            return self.send(200, {**self.server.ws.view(), "screen": options(),
                                   "experiments": self.experiments_enabled})
        match = re.fullmatch(r"/report/L(\d{1,5})\.md", self.path)
        if match and match[1] in self.server.ws.groups:
            ws = self.server.ws
            content = group_markdown(ws.report, ws.group(match[1])).encode()
            return self.send(200, content, "text/markdown", f"NeuroAtlas-L{match[1]}.md")
        return self.send(404, {})

    def do_POST(self):
        if not self.trusted() or self.headers.get_content_type() != "application/json":
            return self.send(403, {})
        if self.path not in ("/api/ask", "/api/screen"):
            return self.send(404, {})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 8192 or self.headers.get("Transfer-Encoding"):
                return self.send(413, {})
            data = json.loads(self.rfile.read(size))
            if self.path == "/api/screen":
                return self.send(200, run_tool("marker_screen", data, self.server.ws))
            if (not isinstance(data, dict) or "question" not in data or set(data) - {"question", "group"}
                    or not isinstance(data.get("group", ""), str)):
                return self.send(400, {"error": "请核对问题和群编号"})
            result = local_answer(data["question"], data.get("group"), self.server.ws)
        except (RecursionError, json.JSONDecodeError, UnicodeDecodeError):
            return self.send(400, {"error": "无法解析输入"})
        except ValueError as exc:
            return self.send(400, {"error": str(exc)})
        return self.send(200, result)


def create_server(port, workspace, experiments=False):
    handler = Handler
    if experiments:
        try:
            from experiment_server import WorkspaceHandler
        except ModuleNotFoundError as exc:
            raise ImportError(f"缺少 {exc.name}。请在 Python 3.12 虚拟环境运行 "
                              "python -m pip install -r requirements.txt，或不加 --experiments 启动公开图谱。") from exc
        handler = WorkspaceHandler
    server = ThreadingHTTPServer((HOST, port), handler)
    server.ws = workspace
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--run", help="Use a completed local public run ID or latest")
    parser.add_argument("--experiments", action="store_true",
                        help="Enable the local RNA workbench and optional model settings")
    args = parser.parse_args()
    route = "/bench" if args.experiments else ""
    try:
        with create_server(args.port, Workspace(args.run), args.experiments) as httpd:
            print(f"NeuroAtlas · http://{HOST}:{httpd.server_port}{route} · Ctrl+C 停止", flush=True)
            httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, ImportError, OverflowError) as exc:
        parser.exit(1, f"{exc}\n")
