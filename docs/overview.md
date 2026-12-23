# NeuroAtlas

[中文主页](../README.md) · [Open tasks](https://github.com/yizego1-star/NeuroAtlas/issues) · [Propose a collaboration](https://github.com/yizego1-star/NeuroAtlas/issues/new/choose)

**Can a model recognize sensory neurons in an embryo it has never seen?** We are building a research assistant that helps developmental biologists review candidate cells, inspect conflicting evidence and trace claims back to data and papers.

## Run the public workbench

The Chinese-language interface works offline on Python 3.9+ with no third-party packages or API key. It includes aggregates from three public atlases, a five-gene marker panel, a binned UMAP, group reports, local question routing and 19 literature cards.

~~~bash
git clone https://github.com/yizego1-star/NeuroAtlas.git
cd NeuroAtlas
python3 ask.py "L26 NTRK3 RUNX3"
python3 server.py
~~~

Open [127.0.0.1:8770](http://127.0.0.1:8770). On the [Lu et al. human DRG data](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE245310), select L26 and compare raw co-detection (129 of 175 nuclei) with the stricter candidate rule (99 of 175). Inspect L1 for a disagreement with the original annotation. Cluster IDs belong to that run. The same-study reference split does not establish performance on unseen donors.

Open [联合标记](http://127.0.0.1:8770/#screen) to compare single markers with a same-cell combination. In the Xu head-associated cohort, 291 cells have at least one count each of POU4F1 and ISL1. Of these, 202 have a sensory neuron annotation. The same rule misses 220 of the 422 annotated targets. Select CS12 to check one embryo, expand the breakdown by embryo or download the aggregate results as JSON. These comparisons use the original labels and cannot establish predictive performance on new embryos. [Methods and reproduction](workbench.md#联合标记筛选).

![Public workbench with selectable groups and a cited evidence panel](workbench.png)

To analyze a selected RNA count matrix, install the Python 3.12 dependencies below and run `python server.py --experiments`. In the [experiment workbench](http://127.0.0.1:8770/bench), choose **试用模拟数据** and **本机计算**. The two example genes should be detected together in 18 of 36 synthetic cells. Five local analyses, HTML reports and evidence replay work offline. Model use is optional and can send questions, group labels and aggregated results to a configured provider. See the [experiment guide](experiments.md).

For a full CPU rerun, stop the server and use Python 3.12. The first run downloads and verifies about 301 MiB of compressed public data. All outputs stay under `.local/`.

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python agent.py public
python server.py --run latest
~~~

See the [workbench guide](workbench.md) for data provenance, offline inputs, optional model calls and the read-only MCP server. No cross-embryo scores or trained weights are released yet.

## Reproduce the first cohort

Use Python 3.9 or newer from the repository root. No third-party packages are required.

```bash
python3 scripts/cohort.py --download
python3 -m unittest discover -s tests -v
```

The first command reads the public annotation file from [GSE157329](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE157329), verifies its checksum and prints aggregate counts. For offline use, run `python3 scripts/cohort.py --input GSE157329_cell_annotate.txt.gz`. The tests run offline with synthetic inputs, public aggregates and local mock endpoints.

![Author labels by embryo for the six head-associated samples](cohort.svg)

The cohort has 50,059 cells across six samples from five embryos. Of 422 sensory neuron labels, 239 are annotated as trigeminal ganglia and 183 as dorsal root ganglia. One sample includes the upper trunk. These counts describe the original annotations. Anatomical origin and developmental fate require separate evidence.

## How to get involved

We plan to compare nearest-neighbor voting with logistic regression, holding out one embryo at a time. Two samples from the same embryo must always stay together. We will report recall, precision, abstentions and the cell types behind false positives at a shared review budget.

Contributions in English or Chinese are welcome. You can [review ambiguous labels](https://github.com/yizego1-star/NeuroAtlas/issues/1), [test embryo-level splits](https://github.com/yizego1-star/NeuroAtlas/issues/2) or [design a traceable evidence card](https://github.com/yizego1-star/NeuroAtlas/issues/3). Comment on an issue with your proposed contribution. Please use public references, aggregate counts and synthetic examples only.

The data come from [Xu et al., Nature Cell Biology (2023)](https://doi.org/10.1038/s41556-023-01108-w).
