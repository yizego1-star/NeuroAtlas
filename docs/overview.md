# NeuroAtlas

[中文主页](../README.md) · [Open tasks](https://github.com/yizego1-star/NeuroAtlas/issues) · [Propose a collaboration](https://github.com/yizego1-star/NeuroAtlas/issues/new/choose)

**Can a model recognize sensory neurons in an embryo it has never seen?** We are building a research assistant that helps developmental biologists review candidate cells, inspect conflicting evidence and trace claims back to data and papers.

Our research prototype supports atlas exploration, gene expression comparisons and literature retrieval. This repository currently contains a reproducible public cohort audit and a proposed evaluation design. The full workbench and trained model weights are not included. The proposed benchmark has no model scores yet.

## Reproduce the first cohort

Use Python 3.9 or newer from the repository root. No third-party packages are required.

```bash
python3 scripts/cohort.py --download
python3 -m unittest discover -s tests -v
```

The first command reads the public annotation file from [GSE157329](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE157329), verifies its checksum and prints aggregate counts. For offline use, run `python3 scripts/cohort.py --input GSE157329_cell_annotate.txt.gz`. The second command uses synthetic examples and runs offline.

![Author labels by embryo for the six head-associated samples](cohort.svg)

The cohort has 50,059 cells across six samples from five embryos. Of 422 sensory neuron labels, 239 are annotated as trigeminal ganglia and 183 as dorsal root ganglia. One sample includes the upper trunk. These counts describe the original annotations. Anatomical origin and developmental fate require separate evidence.

## How to get involved

We plan to compare nearest-neighbor voting with logistic regression, holding out one embryo at a time. Two samples from the same embryo must always stay together. We will report recall, precision, abstentions and the cell types behind false positives at a shared review budget.

Contributions in English or Chinese are welcome. You can [review ambiguous labels](https://github.com/yizego1-star/NeuroAtlas/issues/1), [test embryo-level splits](https://github.com/yizego1-star/NeuroAtlas/issues/2) or [design a traceable evidence card](https://github.com/yizego1-star/NeuroAtlas/issues/3). Comment on an issue with your proposed contribution. Please use public references, aggregate counts and synthetic examples only.

The data come from [Xu et al., Nature Cell Biology (2023)](https://doi.org/10.1038/s41556-023-01108-w).
