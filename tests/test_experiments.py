"""Isolated matrix imports, API tool protocol and evidence replay. Only loopback and synthetic data."""

import gzip
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

if sys.version_info < (3, 11) or not all(find_spec(m) for m in ("anndata", "sklearn", "leidenalg", "igraph")):
    raise unittest.SkipTest("Optional analysis dependencies are not installed")

import anndata as ad
import h5py
import numpy as np
import pandas as pd
from scipy import sparse
from test_model_api import KEY, listener

import bench_study
import experiment_server as server
import experiment_store as store
import model_api
import research
from audit_research import verify_experiment
from experiment_data import Dataset, InputError, load
from experiment_tools import ExperimentError, ExperimentTools

MATRIX = b"""cell_id,stage,sample,donor,annotation,FOXL2,ISL1
privateRow1,CS11,opaqueA,patientX,neuron,3,1
privateRow2,CS11,opaqueA,patientX,epithelium,1,0
privateRow3,CS12,opaqueB,patientY,neuron,0,5
privateRow4,CS12,opaqueB,patientY,neuron,1,1
privateRow5,CS12,opaqueB,patientY,neuron,0,0
privateRow6,CS13,opaqueC,patientZ,epithelium,0,8
"""
GENE_ARGS = {"group_by": "stage", "genes": ["FOXL2"], "threshold": 1}
REPORT = {
    "conclusion": "该基因在两个时期的检出率不同。",
    "findings": [{"text": "按两期的原始计数比较。", "evidence": ["E1"]}],
    "limitations": ["不能证明因果。"],
    "next_steps": ["核对样本量 [E1]"],
}


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def matrix(self, value=MATRIX, extra=None):
        names = ["input.csv"]
        (self.path / names[0]).write_bytes(value)
        if extra is not None:
            names.append("meta.csv")
            (self.path / names[1]).write_bytes(extra)
        return Dataset(load(self.path, names, names[1] if extra is not None else ""), "local", names[0], {})

    def test_grouping_denominators_aliases_and_privacy(self):
        d = self.matrix()
        self.assertEqual((d.profile["cells"], d.profile["excluded"]), (5, 1))
        self.assertEqual(d.groups["sample"], {"S1": 2, "S2": 2, "S3": 1})
        tools = ExperimentTools(d)
        step = tools.call("experiment_expression", dict(GENE_ARGS, subset_by="annotation", subset="neuron"))
        info = step["details"]
        self.assertEqual(info["rows"], [["CS11", 1, 1, 100, 7500, 1, 1], ["CS12", 2, 1, 50, 1428.5714, 1, 1]])
        self.assertEqual(info["stages_without_cells"], ["CS13"])
        co = tools.call("experiment_expression", dict(GENE_ARGS, genes=["foxl2", "isl1"], group_by="all"))
        self.assertEqual(co["details"]["hits"], 2)
        self.assertEqual(co["details"]["rows"][0][4:6], [3, 4])
        self.assertEqual(
            tools.call("experiment_expression", dict(GENE_ARGS, threshold=2))["details"]["hits"], 1
        )
        comp = tools.call(
            "experiment_contrast",
            {"group_by": "annotation", "target": "neuron", "control": "*", "genes": ["ISL1"]},
        )
        self.assertEqual(comp["details"]["control_n"], 2)
        self.assertIsNone(comp["details"]["rows"][0][-1])
        for marker in ("privateRow", "opaque", "patient", "input.csv"):
            self.assertNotIn(marker, json.dumps([d.context(), step, comp]))
        with self.assertRaisesRegex(ExperimentError, "缺少基因列"):
            tools.call("experiment_expression", dict(GENE_ARGS, genes=["ABSENT"]))
        for bad in (
            {"genes": ["FOXL2", "foxl2"]},
            {"threshold": True},
            {"group_by": "cell_id"},
            {"path": "outside"},
            {"subset_by": "annotation"},
            {"group_by": "recluster"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ExperimentError):
                tools.call("experiment_expression", {**GENE_ARGS, **bad})

    def test_separate_annotations_and_reordered_rows(self):
        d = self.matrix(
            extra=b"cell_id,leiden,predict_doublet\nprivateRow4,5,false\nprivateRow3,6,true\nprivateRow1,5,false\n"
        )
        self.assertEqual(d.groups["cluster"], {"5": 2})
        self.assertEqual((d.profile["matched"], d.profile["doublets"]), (3, 1))
        self.assertEqual(d.data.counts.toarray().tolist(), [[1, 1], [3, 1]])
        for csv in (
            b"cell_id,stage\nprivateRow1,CS88\n",
            b"cell_id,cluster\nmissing,1\n",
            b"cell_id,cluster\nprivateRow1,1\nprivateRow1,1\n",
            b"cid,stage\na,CS11",
        ):
            with self.subTest(csv=csv), self.assertRaises(InputError):
                self.matrix(extra=csv)

    def test_bad_counts_are_not_silently_replaced(self):
        for raw in (
            b"cell_id,X\nc,0.5\n",
            b"cell_id,X\nc,-2\n",
            b"cell_id,X\nc,0\n",
            b"cell_id,X\nc,1\nc,2\n",
            b"cell_id,X\nc,NA\n",
            b"cell_id,X,X\na,1,2\n",
        ):
            with self.subTest(raw=raw), self.assertRaises(InputError):
                self.matrix(raw)

    def test_transposed_tsv_and_sparse_10x(self):
        (self.path / "a.tsv").write_text("gene\tc1\tc2\nA\t2\t0\na\t1\t3\n")
        obj = load(self.path, ["a.tsv"])
        self.assertEqual(obj.counts.toarray().tolist(), [[3], [3]])
        files = {
            "matrix.mtx": "%%MatrixMarket matrix coordinate integer general\n2 2 3\n1 1 2\n2 1 9\n1 2 5\n",
            "features.tsv": "aa\tBRCA1\tGene Expression\nbb\tpeak\tPeaks\n",
            "barcodes.tsv": "c1\nc2\n",
        }
        for name, text in files.items():
            (self.path / (name + ".gz")).write_bytes(gzip.compress(text.encode()))
        d = load(self.path, [f + ".gz" for f in files])
        self.assertEqual(d.counts.toarray().tolist(), [[2], [5]])
        self.assertEqual(d.genes.tolist(), ["BRCA1"])

    def test_h5ad_uses_counts_and_rejects_external_references(self):
        p = self.path / "x.h5ad"
        data = ad.AnnData(
            X=np.array([[0.1, 1.2], [2.3, 3.4]]),
            obs=pd.DataFrame({"leiden": ["1", "2"]}, index=["c1", "c2"]),
            var=pd.DataFrame({"gene_symbols": ["POU4F1", "ISL1"]}, index=["g1", "g2"]),
        )
        data.layers["counts"] = sparse.csr_matrix([[1, 0], [0, 2]])
        data.write_h5ad(p)
        d = load(self.path, [p.name])
        self.assertEqual(d.source["layer"], "layers/counts")
        self.assertEqual(d.genes.tolist(), ["POU4F1", "ISL1"])
        with self.assertRaisesRegex(InputError, "非负整数"):
            load(self.path, [p.name], options={"layer": "X"})
        with h5py.File(p, "a") as handle:
            handle["unrelated"] = h5py.ExternalLink("unavailable", "/X")
        with self.assertRaisesRegex(InputError, "链接"):
            load(self.path, [p.name])

    def test_10x_h5_keeps_only_rna(self):
        path = self.path / "raw.h5"
        with h5py.File(path, "w") as h:
            group = h.create_group("matrix")
            group["shape"] = [2, 2]
            group["data"] = [2, 8, 3]
            group["indices"] = [0, 1, 0]
            group["indptr"] = [0, 2, 3]
            group["features/name"] = [b"ABCD", b"peak"]
            group["features/feature_type"] = [b"Gene Expression", b"Peaks"]
            group["barcodes"] = [b"bc1", b"bc2"]
        d = load(self.path, [path.name])
        self.assertEqual(d.genes.tolist(), ["ABCD"])
        self.assertEqual(d.counts.toarray().tolist(), [[2], [3]])

    def test_identity_and_reclustering_do_not_override_labels(self):
        genes = ["TUBB3", "STMN2", "ELAVL3", "ISL1", "POU4F1", "PRPH", "MNX1", "LHX3", "SOX10", "MPZ", "PLP1"]
        counts = np.random.default_rng(803).integers(0, 5, size=(22, len(genes)))
        counts[0] = [1, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1]
        table = (
            "cell_id,cluster,"
            + ",".join(genes)
            + "\n"
            + "".join(f"cell_{j},{j % 2}," + ",".join(map(str, row)) + "\n" for j, row in enumerate(counts))
        )
        d = self.matrix(table.encode())
        self.assertTrue(d.can_screen)
        tools = ExperimentTools(d)
        result = tools.call("experiment_identity", {"group_by": "all"})
        row = result["details"]["rows"][0]
        self.assertTrue(row[-1] >= 1 and row[-2] >= 1)
        before = d.data.obs["cluster"].copy()
        initial = tools.call("experiment_cluster", {"resolution": 1})
        applied = tools.call("experiment_overview", {"group_by": "recluster"})
        self.assertEqual(initial["details"]["rows"], applied["details"]["rows"])
        self.assertTrue(d.data.obs["cluster"].equals(before))
        with self.assertRaises(ExperimentError):
            tools.call("experiment_cluster", {"resolution": 1.5})
        with self.assertRaises(ExperimentError):
            ExperimentTools(d).call("experiment_overview", {"group_by": "recluster"})

    def test_cancelled_read_does_not_publish_data(self):
        local = store.Store()
        key = local._reserve("a" * 16)
        local.status(key, cancel=True)
        spec = store.inspect_request({"files": [{"name": "count.csv", "size": len(MATRIX)}]})
        row = local._load(key, "local", spec, io.BytesIO(MATRIX))
        self.assertEqual(row["state"], "cancelled")
        self.assertFalse(local.list()["datasets"])
        self.assertIsNone(local.pending)

    def test_bundled_example_is_synthetic_and_reproducible(self):
        local = store.Store()
        with patch("urllib.request.urlopen", side_effect=AssertionError("offline")):
            job = local._load(local._reserve(), "synthetic", None)
            data = local.get(job["dataset"])
            self.assertEqual(data.origin, "synthetic")
            self.assertEqual((data.profile["cells"], data.profile["genes"]), (36, 12))
            result = ExperimentTools(data).call(
                "experiment_expression", dict(GENE_ARGS, genes=["POU4F1", "ISL1"])
            )
            self.assertEqual([r[:3] for r in result["details"]["rows"]],
                             [["T1", 12, 4], ["T2", 12, 6], ["T3", 12, 8]])

    def test_missing_public_manifest_never_fetches_or_imports_data(self):
        local = store.Store()
        with patch.object(store, "MANIFEST", self.path / "missing.json"), \
                patch("urllib.request.urlopen", side_effect=AssertionError("offline")):
            job = local._load(local._reserve(), "example", None)
            self.assertEqual(job["state"], "failed")
            self.assertIn("public_drg.py", job["phase"])
            self.assertFalse(local.list()["datasets"])

    def test_upload_names_must_be_plain_filenames(self):
        for name in ("../../study.csv", "/study.csv", ".config", "b\\study.csv"):
            with self.assertRaises(InputError):
                store.inspect_request({"files": [{"name": name, "size": 10}]})

    def test_false_references_and_bypassing_matrix_are_rejected(self):
        study = bench_study.Study(self.matrix())
        step = {"id": "E1", "tool": "experiment_expression"}
        for record, out in [
            ({"steps": [{"id": "E1", "tool": "literature_search"}]}, REPORT),
            ({"steps": [step]}, dict(REPORT, next_steps=["没有引用"])),
            ({"steps": [step]}, dict(REPORT, next_steps=["无效引用 [E9]"])),
            (
                {
                    "steps": [{"id": "E1", "tool": "experiment_overview"}],
                    "outline": [{"tool": "experiment_expression"}],
                },
                REPORT,
            ),
        ]:
            with self.assertRaises(model_api.ResearchError):
                study.validate_result(json.dumps(out), record)
        self.assertEqual(study.validate_result(json.dumps(REPORT), {"steps": [step]}), REPORT)


class PlanningFixture(BaseHTTPRequestHandler):
    """Programmed protocol peer. It has no access to files and never contacts a provider."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer " + KEY:
            self.send_error(401)
            return
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.observed.append(data)
        chat = self.path == "/v1/chat/completions"
        messages = data["messages" if chat else "input"]
        names = [t["function"]["name"] if chat else t["name"] for t in data["tools"]]
        output = None
        responses = [m for m in messages if m.get("role") == "tool" or m.get("type") == "function_call_output"]
        if names == ["check_connection"]:
            name, args = "check_connection", {}
        elif names == ["outline_study"] and data["model"] == "public":
            name, args = "outline_study", {"steps": [{"tool": "literature_search", "purpose": "核对文献"}]}
        elif names == ["outline_study"]:
            name, args = (
                "outline_study",
                {
                    "steps": [
                        {"tool": "experiment_overview", "purpose": "核对可用时期"},
                        {"tool": "experiment_expression", "purpose": "分期核对基因检出率"},
                    ]
                },
            )
        elif data["model"] == "public" and not responses:
            name, args = "literature_search", {"query": "MEGF11", "purpose": "查找文献"}
        elif data["model"] == "public":
            output = dict(REPORT, conclusion="公开资料需核对组织背景。")
        elif not responses:
            name, args = "experiment_overview", {"group_by": "stage", "purpose": "清点各时期的细胞数"}
        elif data["model"] == "outside":
            name, args = "read_file", {"purpose": "不在允许范围内"}
        elif len(responses) == 1:
            name, args = "experiment_expression", {**GENE_ARGS, "purpose": "比较各个时期"}
        elif len(responses) == 2 and "literature_search" in names:
            name, args = "literature_search", {"query": "MEGF11", "purpose": "查对照文献"}
        else:
            evidence = json.loads(responses[1].get("content") or responses[1]["output"])
            assert evidence["details"]["hits"] == 3 and evidence["details"]["n"] == 5
            output = dict(
                REPORT,
                conclusion="所选数据中，FOXL2 在 3/5 个细胞中检出。",
                findings=[{"text": "检出率随分组变化。", "evidence": ["E2"]}],
                next_steps=["提高检出门槛再核对 [E2]"],
            )
        cid = "k" + str(len(responses))
        if chat:
            msg = (
                {"content": json.dumps(output)}
                if output
                else {
                    "content": None,
                    "tool_calls": [
                        {
                            "type": "function",
                            "id": cid,
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                }
            )
            result = {"choices": [{"message": msg}]}
        else:
            msg = (
                {"type": "message", "content": [{"type": "output_text", "text": json.dumps(output)}]}
                if output
                else {"type": "function_call", "call_id": cid, "name": name, "arguments": json.dumps(args)}
            )
            result = {"output": [msg]}
        result["usage"] = {"total_tokens": 10}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(result).encode())


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = store.Store()
        self.manager = research.Research(self.temp)
        self.enterContext(patch.object(server, "RESEARCH", self.manager))
        self.enterContext(patch.object(store, "EXPERIMENTS", self.store))
        self.enterContext(patch.object(research, "SETTINGS", model_api.Settings()))
        self.enterContext(patch.object(PlanningFixture, "observed", [], create=True))
        self.url = self.enterContext(listener(server.WorkspaceHandler))

    def request(self, path, data=None, headers=None, origin=None):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        req = urllib.request.Request(
            self.url + "/api/" + path,
            data=data,
            headers={"Content-Type": "application/json", "Origin": origin or self.url, **(headers or {})},
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            return (
                json.load(response)
                if response.headers.get_content_type() == "application/json"
                else response.read().decode()
            )

    def upload(self, value=MATRIX, origin=None):
        manifest = {"files": [{"name": "protected-input.csv", "size": len(value)}]}
        job = self.request(
            "experiments/upload",
            value,
            {"X-Experiment": quote(json.dumps(manifest)), "Content-Type": "application/octet-stream"},
            origin,
        )
        self.assertEqual(job["state"], "ready", job)
        return job["dataset"]

    def wait_record(self, run):
        self.manager.thread.join(10)
        return self.request("research?id=" + run["id"])

    def test_import_requires_same_origin_and_bounded_manifest(self):
        request = urllib.request.Request(self.url + "/api/experiments/synthetic", b"{}",
                                         {"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(request, timeout=4)
        self.assertEqual(err.exception.code, 403)
        for item in ({"name": "counts.csv", "size": store.LIMIT + 1},
                     {"name": "counts.csv", "size": 300, "path": "data/counts.csv"}):
            with self.assertRaises(InputError):
                store.inspect_request({"files": [item]})
        self.assertFalse(self.store.list()["datasets"])

    def test_export_escapes_user_and_model_text(self):
        body = {
            "dataset": self.upload(), "engine": "local", "question": "<script>demo()</script>",
            "analysis": {"tool": "experiment_expression", "arguments": GENE_ARGS},
        }
        row = self.wait_record(self.request("experiments/start", body))
        row["result"]["conclusion"] = "<img src=x>"
        html = server.render(row)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;img src=x&gt;", html)
        self.assertNotIn("<script", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("patientX", html)

    def test_local_full_lifecycle_and_replay(self):
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.upload(origin="http://other.invalid")
        self.assertEqual(err.exception.code, 403)
        first = self.upload()
        self.assertEqual(self.upload(), first)
        self.assertEqual(self.request("experiments?id=" + first + "&genes=FO"), ["FOXL2"])
        self.assertIn("patientX", self.request("experiments?id=" + first + "&labels=1")["donor"].values())
        self.assertNotIn("patientX", json.dumps(self.request("experiments")))
        body = {
            "dataset": first,
            "engine": "local",
            "question": "比较 FOXL2",
            "analysis": {"tool": "experiment_expression", "arguments": GENE_ARGS},
        }
        with patch.object(model_api.Endpoint, "post", side_effect=AssertionError("offline")):
            row = self.wait_record(self.request("experiments/start", body))
            self.assertEqual(row["status"], "complete", row.get("error"))
            self.assertIn("3/5", row["result"]["conclusion"])
            self.assertTrue(
                self.request("experiments/recheck", {"id": row["id"], "dataset": first})["all_results_match"]
            )
            row["steps"][0]["summary"] = "changed"
            self.assertFalse(verify_experiment(row, self.store.get(first))["all_results_match"])
            changed = self.upload(MATRIX.replace(b"3,1", b"2,1"))
            with self.assertRaisesRegex(ValueError, "相同注释"):
                verify_experiment(row, self.store.get(changed))
            self.request("experiments/remove", {"id": first})
            self.assertEqual(self.request("experiments")["datasets"][0]["id"], changed)
            self.assertIn("FOXL2", self.request("research/report?id=" + row["id"]))
            with self.assertRaises(urllib.error.HTTPError):
                self.request("experiments/start", body)

    def model(self, protocol, model):
        base = self.enterContext(listener(PlanningFixture))
        return self.request(
            "research/settings", {"url": base + "/v1", "model": model, "key": KEY, "protocol": protocol}
        )

    def test_planning_tools_and_followup_use_compatible_apis(self):
        dataset = self.upload()
        for protocol in ("chat", "responses"):
            with self.subTest(protocol=protocol):
                PlanningFixture.observed.clear()
                cfg = self.model(protocol, "local-test")
                body = {
                    "dataset": dataset,
                    "question": "比较 FOXL2 的分期差异",
                    "revision": cfg["revision"],
                    "engine": "model",
                    "sources": ["rag"],
                }
                with self.assertRaises(urllib.error.HTTPError):
                    self.request("experiments/start", body)
                body["share"] = True
                row = self.wait_record(self.request("experiments/start", body))
                self.assertEqual(row["status"], "complete", row.get("error"))
                self.assertEqual(
                    [s["tool"] for s in row["steps"]],
                    ["experiment_overview", "experiment_expression", "literature_search"],
                )
                self.assertEqual(
                    [v["tool"] for v in row["outline"]], ["experiment_overview", "experiment_expression"]
                )
                self.assertEqual(row["usage"]["total_tokens"], 50)
                self.assertIn("3/5", self.request("research/report?id=" + row["id"]))
                messages = json.dumps(PlanningFixture.observed, ensure_ascii=False)
                for protected in (
                    "patientX",
                    "privateRow",
                    "opaqueA",
                    "protected-input",
                    "read_file",
                    "search_web",
                    KEY,
                ):
                    self.assertNotIn(protected, messages)
                self.assertNotIn(KEY, json.dumps(row))
                self.assertNotIn("FOXL2", json.dumps(PlanningFixture.observed[0]))
                self.assertIn("outline_study", json.dumps(PlanningFixture.observed[1]))
                other = self.upload(MATRIX.replace(b"3,1", b"2,1"))
                with self.assertRaises(urllib.error.HTTPError):
                    self.request("experiments/start", dict(body, parent=row["id"], dataset=other))
                follow = self.wait_record(
                    self.request("experiments/start", dict(body, parent=row["id"], question="检查门槛"))
                )
                self.assertEqual(follow["status"], "complete")
                self.assertIn("追问背景", json.dumps(PlanningFixture.observed, ensure_ascii=False))

    def test_an_out_of_scope_request_never_runs(self):
        cfg = self.model("chat", "outside")
        body = {
            "dataset": self.upload(),
            "engine": "model",
            "revision": cfg["revision"],
            "share": True,
            "sources": [],
            "question": "比较分期",
        }
        with patch("bio_tools.run_tool", side_effect=AssertionError("out of scope")) as run:
            r = self.wait_record(self.request("experiments/start", body))
        run.assert_not_called()
        self.assertEqual(r["status"], "failed")
        self.assertIn("超出允许", r["error"])
        self.assertIsNone(r["result"])
        self.assertEqual(len(r["steps"]), 1)

    def test_reference_only_never_assumes_a_previously_loaded_file(self):
        self.upload()
        cfg = self.model("responses", "public")
        row = self.wait_record(
            self.request(
                "experiments/start",
                {"question": "MEGF11 文献", "sources": ["rag"], "engine": "model", "revision": cfg["revision"]},
            )
        )
        self.assertEqual(row["status"], "complete")
        self.assertNotIn("dataset", row["plan"])
        self.assertEqual(row["steps"][0]["tool"], "literature_search")
        self.assertNotIn("experiment_", json.dumps(PlanningFixture.observed))
        self.assertNotIn("patientX", json.dumps(PlanningFixture.observed))
        self.assertIn("未选择实验矩阵", self.request("research/report?id=" + row["id"]))
