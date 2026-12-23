"""Session-scoped tool dispatch shared by the API coordinator and standalone stdio MCP server."""

import json
import sys
from contextlib import redirect_stdout
from functools import lru_cache

LIMIT = 16
NAME = "neuroatlas"


@lru_cache(maxsize=1)
def definitions():
    from bio_tools import TOOLS

    result = []
    for tool in TOOLS:
        schema = tool["parameters"]
        purpose = {
            "type": "string",
            "minLength": 2,
            "maxLength": 120,
            "description": "用一句中文说明本步要核对什么证据。仅写可核验的目标。",
        }
        result.append(
            {
                "name": tool["name"],
                "description": tool["description"],
                "inputSchema": {
                    **schema,
                    "properties": {**schema["properties"], "purpose": purpose},
                    "required": schema["required"] + ["purpose"],
                },
                "annotations": {
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "openWorldHint": False,
                    "idempotentHint": True,
                },
            }
        )
    return result


def answer(value, bad=False):
    text = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return {"content": [{"type": "text", "text": text}], "isError": bad}


class Session:
    def __init__(self, workspace=None, *, experiment=None):
        self.workspace = workspace
        self.calls = 0
        self.seen = {}
        self.experiment = experiment

    def validate(self, name, arguments):
        if self.experiment is not None and isinstance(name, str) and name.startswith("experiment_"):
            from experiment_tools import validate
            return validate(name, arguments)
        from bio_tools import _validate
        return _validate(name, arguments)

    def call(self, name, arguments):
        from bio_tools import run_tool

        self.calls += 1
        if self.calls > LIMIT:
            return answer("已到工具调用上限，请仅根据现有证据完成报告。", True)
        if not isinstance(arguments, dict):
            return answer("工具参数须为对象。", True)
        args = dict(arguments)
        purpose = args.pop("purpose", "")
        if not isinstance(purpose, str) or not 2 <= len(purpose.strip()) <= 120:
            return answer("请用简短中文写明本次核查目标 purpose。", True)
        try:
            args = self.validate(name, args)
        except ValueError as exc:
            return answer(str(exc), True)
        key = (name, json.dumps(args, sort_keys=True))
        if key in self.seen:
            return answer({"already_available": self.seen[key], "note": "同一计算已完成，请引用原编号。"})
        try:
            if self.experiment is not None and name.startswith("experiment_"):
                from experiment_tools import ExperimentError
                try:
                    data = self.experiment.call(name, args)
                except ExperimentError as exc:
                    return answer(str(exc), True)
            else:
                data = run_tool(name, args, self.workspace)
        except (ValueError, KeyError, TypeError, StopIteration, OSError, RuntimeError, ImportError):
            return answer("无法核实该工具所需的输入或数据版本。请如实说明缺少证据，不做推测。", True)
        eid = f"E{len(self.seen) + 1}"
        record = {"id": eid, "tool": name, "arguments": args, "purpose": purpose.strip(), **data}
        out = answer(record)
        self.seen[key] = eid
        return out

    def handle(self, msg):
        if "id" not in msg:
            return None
        req = {"jsonrpc": "2.0", "id": msg["id"]}
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            version = params.get("protocolVersion")
            if version not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
                version = "2025-06-18"
            data = {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": NAME, "version": "1.0"},
            }
        elif method == "tools/list":
            data = {"tools": definitions()}
        elif method == "tools/call":
            data = self.call(params.get("name"), params.get("arguments"))
        elif method in ("resources/list", "resources/templates/list", "prompts/list", "ping"):
            field = {
                "resources/list": "resources",
                "resources/templates/list": "resourceTemplates",
                "prompts/list": "prompts",
            }.get(method)
            data = {field: []} if field else {}
        else:
            return {**req, "error": {"code": -32601, "message": "Unknown method"}}
        return {**req, "result": data}


def main():
    server = Session()
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            with redirect_stdout(sys.stderr):
                reply = server.handle(request)
        except Exception:  # noqa: BLE001 - return only a safe JSON-RPC error
            reply = {
                "jsonrpc": "2.0",
                "id": request.get("id") if isinstance(request, dict) else None,
                "error": {"code": -32603, "message": "Local tool failed."},
            }
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=False, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
