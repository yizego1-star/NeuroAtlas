"""Offline checks for the three public annotation screens and their shared evidence tool."""

import json
import unittest
from unittest.mock import patch

from bio_tools import local_answer, run_tool
from marker_screen import COHORTS, GENES, SOURCES, example, marker_report, screen
from research_mcp import Session

PAIR = ["POU4F1", "ISL1"]
JOINT = "POU4F1 + ISL1"


class MarkerScreenTests(unittest.TestCase):
    def test_joint_rule_and_stricter_cutoff(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            report = local_answer("POU4F1 和 ISL1 一起出现，能帮助识别感觉神经元吗？")
        first, strict = report["details"]["screens"]
        self.assertEqual(first["rules"], {
            "POU4F1": [225, 422, 746, 49637], "ISL1": [316, 422, 2019, 49637],
            JOINT: [202, 422, 89, 49637],
        })
        self.assertEqual(strict["rules"][JOINT], [122, 422, 26, 49637])
        self.assertEqual(first["branches"], {"TG": [149, 239], "DRG": [53, 183]})
        self.assertEqual(len(first["units"]), 5)
        self.assertEqual(first["units"]["CS15-16 / emb6"][1], 53)
        self.assertIn("漏掉 220", report["summary"])

    def test_cs12_and_aliases(self):
        first, strict = local_answer("CS12 中 Brn3a、Islet1 的识别效果？")["details"]["screens"]
        self.assertEqual(first["rules"][JOINT], [32, 95, 21, 14515])
        self.assertEqual(strict["rules"][JOINT], [18, 95, 2, 14515])
        tg = local_answer("CS12 三叉神经节中 POU4F1 和 ISL1 共检出多少？")
        self.assertEqual(tg["details"]["screens"][0]["rules"][JOINT], [20, 41, 33, 14569])

    def test_different_assays_and_populations(self):
        for cohort, expected in [
            ("drg", [3379, 24840, 4882, 98530]), ("face", [1, 70, 74, 95822]),
            ("placode", [2, 1790, 73, 94102]),
        ]:
            self.assertEqual(screen(PAIR, cohort, "all", 1)["rules"][JOINT], expected)
        self.assertIn("129/175", local_answer("L26 的 TrkC RUNX3 共检出多少？")["summary"])

    def test_units_and_stages_partition_each_dataset(self):
        for cohort, (key, _, _) in COHORTS.items():
            for threshold in (1, 2):
                overall = screen(GENES, cohort, "all", threshold)["rules"]
                rows = []
                for stage in SOURCES[key]["stages"]:
                    part = screen(GENES, cohort, stage, threshold)
                    rows.append(part["rules"])
                    self.assertEqual(list(map(sum, zip(*part["units"].values()))), part["rules"][" + ".join(GENES)])
                for rule in overall:
                    self.assertEqual(list(map(sum, zip(*(row[rule] for row in rows)))), overall[rule])

    def test_no_hits_and_missing_values(self):
        report = marker_report(" ".join(GENES), "placode", "CS12")
        self.assertEqual(len(report["details"]["screens"]), 1)
        self.assertIn("筛出 0 个", report["summary"])
        for q in ("联合标记 POU4F1 FAKE999", "联合标记 ISL1 CS99", "CS12 CS13-14 联合标记 ISL1",
                  "联合标记 ht7 ISL1", "联合标记 ISL1 或者 POU4F1", "联合标记 头部 DRG ISL1"):
            with self.subTest(question=q), self.assertRaises(ValueError):
                local_answer(q)
        for genes in ("", "Brn3a POU4F1", "ISL1 NTRK3"):
            with self.assertRaises(ValueError):
                run_tool("marker_screen", {"genes": genes, "cohort": "head", "stage": "all"})

    def test_read_only_mcp_tool(self):
        args = {"genes": "POU4F1 ISL1", "stage": "all", "cohort": "head", "purpose": "核对分母"}
        session = Session()
        out = json.loads(session.call("marker_screen", args)["content"][0]["text"])
        self.assertEqual(out["id"], "E1")
        self.assertEqual(out["details"]["screens"][0]["rules"][JOINT], [202, 422, 89, 49637])
        self.assertTrue(session.call("marker_screen", dict(args, path="unused"))["isError"])

    def test_aggregate_schema(self):
        data = example()
        self.assertEqual(data["columns"], ["stage", "unit", "label", "target", "histogram"])
        for key, groups in data["studies"].items():
            for stage, unit, label, target, histogram in groups:
                self.assertIn(stage, SOURCES[key]["stages"])
                self.assertRegex(unit, r"^(emb\d+|(?:GW|CS)\d+(?:_\d+)?)$")
                for pattern, n in histogram.items():
                    self.assertRegex(pattern, r"^[012]{5}$")
                    self.assertGreater(n, 0)
