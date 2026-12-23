"""Offline contract tests for both public examples and all access paths."""

import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from bio_tools import local_answer, run_tool
from knowledge import Index
from report import group_markdown
from research_mcp import Session, definitions
from server import create_server
from workbench import Workspace, workspace


class EvidenceTests(unittest.TestCase):
    def test_no_download_or_local_run_discovery(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError), \
                patch("workbench.list_runs", side_effect=AssertionError):
            ws = Workspace()
            self.assertEqual(len(ws.index.entries), 19)
            self.assertEqual(ws.report["qc"]["after"], 10344)
            self.assertEqual(len(ws.groups), 34)
            self.assertTrue(ws.map["binned"])
            self.assertEqual(sum(r["cells"] for r in ws.samples), 50059)

    def test_cohort_denominators(self):
        result = local_answer("h9a 与 h9b 有多少感觉类标签？")
        self.assertIn("1 个胚胎、2 份样本", result["summary"])
        self.assertIn("53 个", result["summary"])
        self.assertIn("422 个", local_answer("头部样本")["summary"])
        self.assertIn("95 个", local_answer("CS12 头部样本")["summary"])
        with self.assertRaises(ValueError):
            local_answer("ht7 的 NTRK3 检出率")
        with self.assertRaises(ValueError):
            local_answer("emb999 的样本")

    def test_detected_vs_candidate(self):
        group = workspace().group("26")
        self.assertEqual(group["candidates"][0]["count"], 99)
        text = local_answer("L26 的 TrkC RUNX3 共检出多少？")["summary"]
        self.assertIn("129/175", text)
        self.assertIn("precursor2", local_answer("L1 有哪些反例？")["summary"])
        self.assertIn("路径", local_answer("拟时序")["title"])
        self.assertIn("6,188", local_answer("参考映射")["summary"])
        self.assertIn("双细胞", local_answer("双细胞文献")["summary"])

    def test_missing_values_are_not_negatives(self):
        for genes in ("UNMEASURED", "ISL1 NTRK3", "NTRK3 RUNX3 NEUROG2"):
            with self.assertRaises(ValueError):
                run_tool("gene_detection", {"group": "L1", "genes": genes})
        with self.assertRaises(ValueError):
            local_answer("L999 的身份")
        with self.assertRaises(ValueError):
            local_answer("L1 和 L2 的 NTRK3")

    def test_every_group_can_export_a_cited_report(self):
        ws = workspace()
        for group in ws.groups.values():
            result = group_markdown(ws.report, group)
            self.assertIn("https://", result)
            self.assertIn("GSE245310", result)
            self.assertNotIn("matrix_row", result)

    def test_digest_prevents_mutated_cards(self):
        card = next(iter(workspace().index.entries.values()))
        with self.assertRaises(ValueError):
            Index([{**card, "summary": "edited"}])

    def test_mcp_rejects_unknown_tools_and_arguments(self):
        tools = definitions()
        self.assertEqual(len(tools), 7)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] and
                            not t["annotations"]["openWorldHint"] for t in tools))
        session = Session()
        self.assertTrue(session.call("read_file", {"purpose": "read"})["isError"])
        self.assertTrue(session.call("drg_overview", {"purpose": "test", "path": "../"})["isError"])
        self.assertTrue(session.call("drg_overview", {})["isError"])
        args = {"purpose": "核对参考覆盖"}
        first = session.call("drg_overview", args)
        self.assertEqual(json.loads(first["content"][0]["text"])["id"], "E1")
        second = session.call("drg_overview", args)
        self.assertEqual(json.loads(second["content"][0]["text"])["already_available"], "E1")


class LocalServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0, workspace())
        cls.thread = threading.Thread(target=cls.server.serve_forever, kwargs={"poll_interval": .03}, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        cls.client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def test_view_and_question(self):
        with self.client.open(self.url + "/api/view", timeout=4) as res:
            self.assertEqual(json.load(res)["query"], 10344)
        request = urllib.request.Request(self.url + "/api/ask", json.dumps(
            {"question": "NTRK3 RUNX3", "group": "26"}).encode(),
            {"Content-Type": "application/json", "Origin": self.url})
        with self.client.open(request, timeout=4) as res:
            self.assertIn("129/175", json.load(res)["summary"])
        with self.client.open(self.url + "/report/L26.md", timeout=4) as res:
            self.assertIn("L26", res.read().decode())

    def test_experiments_are_opt_in(self):
        with self.client.open(self.url + "/api/view", timeout=4) as res:
            self.assertFalse(json.load(res)["experiments"])
        for path in ("/bench", "/bench.js", "/api/research", "/api/experiments"):
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.client.open(self.url + path, timeout=4)
            self.assertEqual(err.exception.code, 404)
        request = urllib.request.Request(self.url + "/api/experiments/synthetic", b"{}",
                                         {"Content-Type": "application/json", "Origin": self.url})
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.client.open(request, timeout=4)
        self.assertEqual(err.exception.code, 404)

    def test_marker_screen_api(self):
        def post(arguments, origin=self.url):
            request = urllib.request.Request(self.url + "/api/screen", json.dumps(arguments).encode(),
                                             {"Content-Type": "application/json", "Origin": origin})
            with self.client.open(request, timeout=4) as res:
                return json.load(res)

        args = {"cohort": "head", "stage": "CS12", "genes": "POU4F1 ISL1"}
        self.assertEqual(post(args)["details"]["screens"][0]["rules"]["POU4F1 + ISL1"], [32, 95, 21, 14515])
        with self.assertRaises(urllib.error.HTTPError) as err:
            post(args, "https://example.org")
        self.assertEqual(err.exception.code, 403)
        for invalid in (dict(args, stage="GW10"), dict(args, genes=["ISL1"]), dict(args, path="unused")):
            with self.assertRaises(urllib.error.HTTPError) as err:
                post(invalid)
            self.assertEqual(err.exception.code, 400)

    def test_only_allowlisted_views_and_local_origins(self):
        for path in ("/.git/config", "/.local/runs", "/../README.md", "/agent.py", "/api/config", "/report/L99.md"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.client.open(self.url + path, timeout=4)
            self.assertEqual(ctx.exception.code, 404)
        for header in ({"Origin": "https://example.org"}, {"Host": "example.org"}):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.client.open(urllib.request.Request(self.url + "/api/view", headers=header), timeout=4)
            self.assertEqual(ctx.exception.code, 403)
