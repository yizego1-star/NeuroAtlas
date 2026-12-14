"""Small synthetic records keep the unit tests offline."""

import unittest
from unittest.mock import Mock

from scripts.cohort import load, summarize


def example(sample="part_a", embryo="one", site="head", label="other"):
    return {
        "sample": sample,
        "embryo": embryo,
        "stage": "early",
        "dissection_part": site,
        "developmental system": "neuron" if label == "other" else "sensory neuron",
        "final_annotation": label,
    }


class CohortTests(unittest.TestCase):
    def test_groups_samples_and_retains_background_cells(self):
        records = [
            example(label="trigeminal ganglia (TG)-1"),
            example("part_b", label="dorsal root ganglia (DRG)-2"),
            example("part_b"),
            example("part_c", "two", "head-upperTrunk"),
            example("part_d", "two", "trunk"),
        ]
        self.assertEqual(list(summarize(records)), [
            ("one", "early", "part_a,part_b", 3, 1, 1, 2),
            ("two", "early", "part_c", 1, 0, 0, 0),
        ])

    def test_invalid_sample_owner(self):
        with self.assertRaisesRegex(ValueError, "multiple embryos"):
            list(summarize([example(), example(embryo="two")]))

    def test_conflicting_labels_require_review(self):
        with self.assertRaisesRegex(ValueError, "sensory label"):
            list(summarize([example(label="unexpected subtype")]))

    def test_missing_stage(self):
        with self.assertRaisesRegex(ValueError, "Missing annotation"):
            list(summarize([{**example(), "stage": ""}]))

    def test_rejects_an_unknown_source_version(self):
        source = Mock()
        source.read_bytes.return_value = b"unrecognized version"
        with self.assertRaisesRegex(ValueError, "checksum"):
            load(source)


if __name__ == "__main__":
    unittest.main()
