"""Synthetic matrix invariants. Only the full installation needs scientific packages."""

import unittest
from importlib.util import find_spec

if not all(find_spec(module) for module in ("anndata", "sklearn", "leidenalg", "igraph")):
    raise unittest.SkipTest("Optional analysis dependencies are not installed")

import numpy as np
import pandas as pd
from scipy import sparse

from analysis import contrast, match_reference, normalize
from cohort import assemble, quality_control
from identity import Signals, characterize
from knowledge import sources
from public_drg import QUERY, REFERENCE, select_cells
from trajectory import infer_paths, route_graph, trace


def fixture(counts, genes, **columns):
    n = len(counts)
    obs = pd.DataFrame({"sample": "s1", "stage": "GW7", "region": "DRG", **columns},
                       index=[f"b{i}" for i in range(n)])
    return assemble(np.array(counts), genes, obs.index, obs, {})


class MatrixTests(unittest.TestCase):
    def test_qc_and_matched_donors(self):
        rng = np.random.default_rng(1234)
        n = 60
        counts = rng.integers(1, 5, (n, 4))
        groups = np.tile(["a", "b"], n // 2)
        counts[groups == "a", 0] += 5
        values = np.repeat(["x", "y", "z"], 20)
        data = fixture(counts, ["A", "B", "C", "D"], donor=values, sample=values,
                       predict_doublet=["True"] + ["False"] * (n - 1))
        selected, qc = quality_control(data, 1, 1, 100)
        self.assertEqual(qc["after"], 59)
        comp = contrast(selected, normalize(selected.counts), groups[1:], "a", "b", ["A"])
        self.assertEqual(comp["paired_donors"], 3)
        self.assertGreater(comp["panel"][0]["log2fc"], 0)
        self.assertTrue(0 <= comp["panel"][0]["q"] <= 1)
        selected.obs["donor"] = ""
        self.assertIsNone(contrast(selected, normalize(selected.counts), groups[1:], "a", "b", ["A"])["panel"][0]["q"])

    def test_reference_disjoint_and_stage_gated(self):
        rng = np.random.default_rng(1)
        genes = [f"GENE{i}" for i in range(55)]
        data = fixture(rng.poisson(2, (18, 55)), genes, sample="s1")
        ref = fixture(rng.poisson(2, (20, 55)), genes, sample="s1", annotation="test", stage="GW8")
        with self.assertRaises(ValueError):
            match_reference(data, ref)
        ref.obs["sample"] = "s2"
        predicted, eligible, result = match_reference(data, ref)
        self.assertFalse(eligible.any())
        self.assertFalse((predicted != "").any())
        self.assertEqual(result["accepted"], 0)

    def test_no_subtype_from_one_gene_and_coexpression_requires_same_cell(self):
        data = fixture([[20, 0, 30]] * 8 + [[0, 10, 20]] * 8, ["ISL1", "POU4F1", "NTRK3"], region="DRG")
        signals = Signals(data)
        self.assertFalse(signals.pair(("ISL1", "POU4F1")).any())
        mask = np.ones(16, bool)
        pred = np.array(["proprioceptor"] * 16)
        result = characterize(data, mask, signals, [], pred, mask, sources())
        self.assertEqual(result["title"], "身份待定")
        self.assertFalse(infer_paths(data, signals, pred, None, None, pred)["paths"])

    def test_graph_does_not_bridge_missing_middle_or_skip_a_stage(self):
        data = fixture([[1]] * 5, ["A"], sample=["a","b","c","c","c"], stage=["GW7","GW8","GW9","GW9","GW9"])
        rank = np.array([0, 1, 2, 2, 2])
        graph = route_graph(np.arange(5).reshape(-1, 1), sparse.csr_matrix(np.ones((5, 5)) - np.eye(5)),
                            rank, rank+7, np.ones(5, bool))
        self.assertEqual(graph[0, 2], 0)
        self.assertEqual(graph[1, 0], 0)
        result = trace(data.obs, rank, graph, rank == 0, rank == 1, rank == 2, rank)
        self.assertEqual(result["reachable"], 3)
        self.assertIsNone(trace(data.obs, rank, graph, rank == 0, rank == 4, rank == 2, rank))

    def test_bad_counts_or_disagreement(self):
        for invalid in (-1, np.nan, 0.3):
            with self.assertRaises(ValueError):
                fixture([[invalid]], ["ACTB"])
        with self.assertRaises(ValueError):
            fixture([[2]], ["ACTB"], total_counts=[1])

    def test_pinned_split_uses_samples_and_ignores_annotation(self):
        self.assertFalse(set(QUERY) & set(REFERENCE))
        names = (QUERY + REFERENCE) * 3
        meta = pd.DataFrame({"sample": names, "stage": [s.split("_")[0] for s in names],
                             "annotation": ["one"] * len(names)})
        positions, selection = select_cells(meta, meta.index, 2)
        meta["annotation"] = "two"
        again, _ = select_cells(meta, meta.index, 2)
        self.assertTrue(np.array_equal(positions, again))
        self.assertTrue((selection["sample"].value_counts() == 2).all())
        with self.assertRaises(ValueError):
            select_cells(meta, meta.index[:-1], 2)
