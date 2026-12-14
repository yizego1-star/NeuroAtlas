"""Loopback-only protocol fixtures. No real model calls."""
import json
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import model_api as api
import research
KEY = "synthetic-fixture-key"
REPORT = {"conclusion": "此为协议测试。", "findings": [{"text": "仅核验记录。", "evidence": ["E1"]}],
          "limitations": ["不用于研究。"], "next_steps": ["验证回执。"]}


@contextmanager
def listener(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http:
        thread = threading.Thread(target=http.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{http.server_port}"
        finally:
            http.shutdown()
            thread.join(1)


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer " + KEY:
            self.send_error(401)
            return
        if data["model"] == "redirect":
            self.send_response(307)
            self.send_header("Location", "/other")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        chat = self.path == "/v1/chat/completions"
        if not chat and (self.path != "/v1/responses" or data.get("store") is not False):
            return
        if KEY in json.dumps(data):
            return
        if data["model"] == "leak":
            self.wfile.write(json.dumps({"secret": KEY}).encode())
            return
        history = data["messages" if chat else "input"]
        tool = "gene_detection"
        args = {"group": "L26", "genes": "NTRK3 RUNX3", "purpose": "核查共检出"}
        finished = history[-1].get("tool_call_id", history[-1].get("call_id")) == "tool1"
        if finished and "129/175" not in str(history[-1]):
            return
        fn = {"name": tool, "arguments": json.dumps(args)}
        if chat:
            msg = ({"content": json.dumps(REPORT)} if finished else {"content": None, "tool_calls": [
                {"type": "function", "id": "tool1", "function": fn}]})
            result = {"choices": [{"message": msg}]}
        else:
            msg = ({"type": "message", "content": [{"type": "output_text", "text": json.dumps(REPORT)}]}
                   if finished else {"type": "function_call", "call_id": "tool1", **fn})
            result = {"output": [msg]}
        self.wfile.write(json.dumps(result).encode())


class EndpointTests(unittest.TestCase):
    def cfg(self, host, protocol="chat", model="provider/model:1"):
        return {"url": host + "/v1", "protocol": protocol, "model": model, "key": KEY}

    def test_explicit_destination(self):
        for invalid in ["https://a:b@host", "https://host?a=2", "http://remote", "file:///tmp",
                        "https://host#frag", "https://host\\evil", "https://host:99999", "https://a/../private"]:
            with self.assertRaises(ValueError):
                api.Endpoint.parse(self.cfg(invalid))
        config = self.cfg("https://example.org")
        endpoint = api.Endpoint.parse(config)
        self.assertNotIn(KEY, repr(endpoint))
        self.assertEqual(endpoint.url, "https://example.org/v1/chat/completions")
        self.assertEqual(endpoint.url, api.Endpoint.parse({**config, "url": endpoint.url}).url)
        with self.assertRaises(ValueError):
            api.Endpoint.parse({**config, "url": endpoint.url, "protocol": "responses"})
        for key in ("", "a\nb"):
            with self.assertRaises(ValueError):
                api.Endpoint.parse({**config, "key": key})
        self.assertFalse(api.Endpoint.parse({**self.cfg("http://127.0.0.1:9078"), "key": ""}).key)

    def test_reject_sensitive_and_redirects(self):
        with listener(Fixture) as url:
            for name in ("leak", "redirect"):
                endpoint = api.Endpoint.parse(self.cfg(url, model=name))
                with self.assertRaises(api.ResearchError) as err:
                    endpoint.post({"model": name}, timeout=5)
                self.assertNotIn(KEY, str(err.exception))

    def test_both_protocols_over_loopback(self):
        with listener(Fixture) as url:
            for protocol in ("chat", "responses"):
                endpoint = api.Endpoint.parse(self.cfg(url, protocol))
                answer = research.investigate("L26 共检出", endpoint)
                self.assertEqual(answer["report"], REPORT)
                self.assertEqual(answer["evidence"][0]["id"], "E1")
                self.assertIn("129/175", answer["evidence"][0]["summary"])
                self.assertNotIn(KEY, json.dumps(answer))

    def test_reject_invented_evidence(self):
        with self.assertRaises(api.ResearchError):
            research.validated_report(REPORT, [{"id": "E2"}])
        with self.assertRaises(api.ResearchError):
            research.validated_report({**REPORT, "conclusion": "E42"}, [{"id": "E1"}])
