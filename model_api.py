"""Explicit user-supplied inference endpoints. Credentials live in server memory only."""

import json
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http.client import HTTPException
from urllib.parse import urlsplit
from uuid import uuid4

SUFFIX = {"chat": "/chat/completions", "responses": "/responses"}
LABEL = {"chat": "Chat Completions", "responses": "Responses"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class ResearchError(Exception):
    """Messages safe to return to the workbench. Never include upstream bodies or headers."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class Endpoint:
    url: str
    model: str
    protocol: str
    key: str = field(repr=False)
    revision: str = field(default_factory=lambda: uuid4().hex)

    @classmethod
    def parse(cls, data):
        if set(data) != {"url", "model", "protocol", "key"} or not all(isinstance(v, str) for v in data.values()):
            raise ValueError("请填写 API 地址、协议、模型和密钥。")
        url, model, protocol, key = (data[k].strip() for k in ("url", "model", "protocol", "key"))
        url = url.rstrip("/")
        if protocol not in SUFFIX:
            raise ValueError("不支持该 API 协议。")
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,159}", model)
                or re.match("(?i)sk-", model)):
            raise ValueError("请填写服务商给出的模型 ID，密钥请填在单独的输入框。")
        try:
            u = urlsplit(url)
            valid = (0 < len(url) <= 512 and re.fullmatch(r"[\x21-\x7e]+", url)
                     and u.hostname and not u.username and "@" not in u.netloc and u.port != 0
                     and not any(c in url for c in "\\?#%") and ".." not in u.path.split("/")
                     and (u.scheme == "https" or u.scheme == "http" and u.hostname in LOCAL_HOSTS))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("请使用 HTTPS 地址，不要包含用户名、参数或密钥。本机接口可用 HTTP。")
        if not re.fullmatch(r"[\x21-\x7e]{0,4096}", key) or (not key and u.hostname not in LOCAL_HOSTS):
            raise ValueError("请单独粘贴 API Key，不加 Bearer 前缀。仅本机接口可留空。")
        if len(key) > 5 and (key in url or key in model) or re.search(r"(?i)/sk-", url):
            raise ValueError("地址和模型名不能包含密钥。")
        if url.endswith(tuple(SUFFIX.values())):
            if not url.endswith(SUFFIX[protocol]):
                raise ValueError("所选协议与完整请求地址不符。")
        else:
            url += SUFFIX[protocol]
        return cls(url, model, protocol, key)

    def status(self):
        return {"available": True, "provider": "指定 API · " + urlsplit(self.url).hostname,
                "protocol": self.protocol, "model": self.model, "url": self.url,
                "revision": self.revision, "reason": ""}

    def post(self, payload, timeout):
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        request = urllib.request.Request(self.url, json.dumps(payload, ensure_ascii=False).encode(), headers)
        handlers = [NoRedirect()]
        if urlsplit(self.url).hostname in LOCAL_HOSTS:
            handlers.append(urllib.request.ProxyHandler({}))
        try:
            with urllib.request.build_opener(*handlers).open(request, timeout=timeout) as stream:
                body = stream.read(2_000_001)
            if len(body) > 2_000_000:
                raise ResearchError("模型响应过长，已停止。")
            result = json.loads(body)
            if not isinstance(result, dict) or result.get("error"):
                raise ResearchError("接口返回异常，请核对模型 ID、协议与额度。")
            if len(self.key) >= 6 and self.key in json.dumps(result, ensure_ascii=False):
                raise ResearchError("接口返回了敏感数据，已丢弃响应。")
            return result
        except urllib.error.HTTPError as err:
            err.close()
            message = {400: "请核对协议、模型和工具调用支持。", 401: "请核对 API Key。",
                       403: "请核对访问权限。", 404: "请核对地址与模型 ID。", 429: "请检查额度或稍后重试。"}
            hint = "请直接填写最终地址，密钥不会随跳转发送。" if 300 <= err.code < 400 else (
                message.get(err.code, "请检查服务商状态。"))
            raise ResearchError(f"指定 API 返回 HTTP {err.code}。{hint}") from None
        except (HTTPException, OSError, ValueError, RecursionError):
            raise ResearchError("无法取得 API 响应。请检查网络、证书、地址与协议。") from None


class Dialogue:
    """Stateless tool protocol. Keep continuation items only for the lifetime of a single job."""
    def __init__(self, endpoint, instructions, question, definitions):
        self.endpoint = endpoint
        self.instructions = instructions
        self.responses = endpoint.protocol == "responses"
        self.messages = [{"role": "user", "content": question}]
        functions = [{"name": d["name"], "description": d["description"], "parameters": d["inputSchema"]}
                     for d in definitions]
        if self.responses:
            self.tools = [dict(type="function", strict=False, **f) for f in functions]
        else:
            self.tools = [{"type": "function", "function": f} for f in functions]
        self.usage = {}

    def result(self, cid, text):
        if self.responses:
            item = {"type": "function_call_output", "call_id": cid, "output": text}
        else:
            item = {"role": "tool", "tool_call_id": cid, "content": text}
        self.messages.append(item)

    def ask(self, text):
        self.messages.append({"role": "user", "content": text})

    def next(self, timeout=120):
        body = {"model": self.endpoint.model, "tools": self.tools}
        if self.responses:
            body.update(store=False, instructions=self.instructions, input=self.messages,
                        include=["reasoning.encrypted_content"])
        else:
            body.update(messages=[{"role": "system", "content": self.instructions}, *self.messages])
        answer = self.endpoint.post(body, timeout)
        try:
            for name, count in (answer.get("usage") or {}).items():
                if name in ("input_tokens", "output_tokens", "prompt_tokens", "completion_tokens", "total_tokens") \
                        and type(count) is int:
                    self.usage[name] = self.usage.get(name, 0) + count
            if self.responses:
                if answer.get("status", "completed") != "completed":
                    raise ResearchError("模型未完成响应，已保存已取得的证据。")
                items = answer["output"]
                if any(i["type"] not in {"message", "function_call", "reasoning"} for i in items):
                    raise ResearchError("模型返回了范围之外的工具。")
                self.messages.extend(items)
                calls = [(i["call_id"], i["name"], i["arguments"]) for i in items if i["type"] == "function_call"]
                text = "".join(v["text"] for i in items if i["type"] == "message"
                               for v in i["content"] if v["type"] == "output_text")
            else:
                choice = answer["choices"][0]
                if choice.get("finish_reason") in {"length", "content_filter"}:
                    raise ResearchError("模型输出被截断，已保留此前证据。")
                msg = choice["message"]
                self.messages.append({"role": "assistant", **{k: msg[k] for k in (
                    "content", "tool_calls", "reasoning_content") if k in msg}})
                calls = [(i["id"], i["function"]["name"], i["function"]["arguments"])
                         for i in msg.get("tool_calls") or []]
                text = msg.get("content") or ""
            if not isinstance(text, str) or not all(isinstance(k, str) and 0 < len(k) <= 512
                                                    and isinstance(n, str) and isinstance(a, str)
                                                    and len(a) <= 4096 for k, n, a in calls):
                raise ValueError
            if len({c[0] for c in calls}) != len(calls):
                raise ValueError
            return calls, text.strip()
        except (ValueError, TypeError, IndexError, KeyError, AttributeError):
            raise ResearchError("返回格式不符合所选协议，无法核对工具调用。") from None


class Settings:
    def __init__(self):
        self._endpoint = None
        self._lock = threading.Lock()

    def status(self):
        with self._lock:
            if self._endpoint:
                return self._endpoint.status()
            return {"available": False, "provider": "未配置 API", "model": "", "protocol": "chat",
                    "url": "", "revision": "", "reason": "请先配置支持工具调用的模型 API。"}

    def get(self, revision):
        with self._lock:
            if not self._endpoint or revision != self._endpoint.revision:
                raise ResearchError("API 配置已改变，请刷新工作台。")
            return self._endpoint

    def set(self, endpoint):
        with self._lock:
            self._endpoint = endpoint


def test_endpoint(endpoint):
    probe = {"name": "check_connection", "description": "Check function calling.",
             "inputSchema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}}
    calls, _ = Dialogue(endpoint, "Only call check_connection once.", "Call check_connection now.", [probe]).next(40)
    if len(calls) == 1 and calls[0][1] == probe["name"]:
        try:
            if json.loads(calls[0][2]) == {}:
                return
        except ValueError:
            pass
    raise ResearchError("接口已响应，但未通过工具调用测试。请选用支持函数调用的模型。")


SETTINGS = Settings()
