# 公开研究台使用与复现

[返回项目](../README.md) · [实验研究台](experiments.md) · [跨胚胎试验设计](benchmark.md) · [参与协作](../CONTRIBUTING.md)

## 先看一个有分歧的群

从仓库根目录运行 `python3 server.py`，打开 [127.0.0.1:8770](http://127.0.0.1:8770)。Windows 也可以使用 `py -3 server.py`。端口被占用时加 `--port 8771`。Ctrl+C 停止。

1. 选 **L26**，点“共检出”。175 个细胞核中有 129 个同时检出 NTRK3 和 RUNX3，每个基因的原始 UMI 均大于零。
2. 点“身份依据”。加入神经元与感觉组合，并排除运动神经元和胶质组合后，99 个核满足本体感觉候选条件。超过九成核来自同一个样本，需检查阶段和样本效应。两项数字回答不同的问题。
3. 切到 **L1**。表达组合提示伤害感受候选，但 636 个核中有 547 个的原标注为 `precursor2`。点“下载报告”，核对与邻群的差异、待验证问题和文献出处。
4. 在下方点击 **h9b**，查看另一个数据集的头部样本。它与 h9a 同属 emb6。两个数据集没有逐核对应关系。

这里的 L 编号只对随附示例有意义。更换抽样、质控阈值、平台或依赖版本都可能改变群号，比较运行时请以组成、标记和原标注为准。

## 联合标记筛选

启动服务后，点顶部的[联合标记](http://127.0.0.1:8770/#screen)。保留默认的 POU4F1 和 ISL1，先选全部阶段，再切换到 CS12。表格会同时显示单基因和同一细胞内的联合计数。联合条件有命中时，程序会再用更高的门槛计算一次。

![同一标记组合在两个计数门槛下的命中、漏检和非目标检出情况](marker-screen.png)

| Xu 头部相关样本 | 每个基因至少几个计数 | 筛出中符合标注 | 原标注目标中找回 | 漏掉目标 | 命中的其他标注 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 全部阶段 | 1 | 202 / 291 | 202 / 422 | 220 | 89 |
| 全部阶段 | 2 | 122 / 148 | 122 / 422 | 300 | 26 |
| CS12 | 1 | 32 / 53 | 32 / 95 | 63 | 21 |
| CS12 | 2 | 18 / 20 | 18 / 95 | 77 | 2 |

点“按胚胎查看”可分别检查 5 个胚胎。h9a 和 h9b 同属 emb6，合在一行。CS12 只有一个胚胎，其结果还需要其他胚胎复核。切换到三叉神经节时，原标注的目标从 422 个变为 239 个，仍用同一批 50,059 个细胞做比较。

离线面板包含 POU4F1、ISL1、NEUROD1、NEUROG1 和 TUBB3，可任选 1–5 个。每个基因必须在**同一个细胞或细胞核**里达到门槛。原作者可能也参考过这些标记，测序深度还会影响检出。这里衡量与已有标注的一致程度，不能据此判断模型在新胚胎上的表现。

“下载结果”保存 JSON，含筛选条件、按生物样本分组的分母、最多五类命中的其他标注，以及来源文件的 SHA-256。每行计数依次为目标中命中、目标总数、其他中命中和其他总数。点击 PubMed 链接才会在浏览器打开检索页，检索式只包含选定基因、已收录别名和感觉系统关键词。

## 三份公开输入

| 来源 | 研究台使用的内容 | 怎样复核 |
| --- | --- | --- |
| [Xu 等，Nature Cell Biology 2023](https://doi.org/10.1038/s41556-023-01108-w) · [GSE157329](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE157329) | `dissection_part` 以 `head` 起始的样本。展示每个样本的细胞与原标注计数。 | `python3 scripts/cohort.py --download` 会校验公开注释文件并按胚胎统计。[选择口径及离线方法](benchmark.md) |
| [Lu 等，Cell 2024](https://pubmed.ncbi.nlm.nih.gov/39536745/) · [GSE245310](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE245310) | 人类发育期背根神经节单核 RNA 计数。选择 GW7 至 GW14 的 10 份样本，每份最多抽 1,800 个核，种子为 245310。 | `python agent.py public` 下载并校验元数据与表达矩阵，重算从原始计数到地图的全过程。 |
| [人颅面发育图谱](https://cellxgene.cziscience.com/collections/690fb28b-e364-4d3d-8934-bae50ae93857) · [论文](https://www.nature.com/articles/s41467-026-70232-6) | 从 95,892 个核中分别核对原作者的 `sensory.CNCC` 亚群或 `neuroplacodal cell` 标签。 | 按 CS 分期和供体汇总，使用 H5AD 中的原始计数。[重建标记汇总](#重建标记汇总) |

联合标记筛选使用 Lu 图谱的全部 123,370 个核，目标包括 `nociceptor`、`proprioceptor`、`mechanoreceptor` 和 `C-LTMR`。上方地图和 L 群问答使用该研究的抽样分析集。两个入口的分母不同。三份图谱分别统计，不把它们连成同一条发育轨迹。

`examples/` 下的 JSON 存放公开汇总，`synthetic.csv` 是实验研究台的模拟输入。默认图上的一个点表示同群、同一网格中的核，点越大表示核越多。按基因着色显示**各群检出比例**。图中两点的距离不能解释为解剖距离。地图问答支持面板内单基因和预设的二基因组合，每个邻群只带前五条差异记录。缺失统计不会被当作零。

## 重建标记汇总

默认运行不需要下载数据。如需检查汇总生成过程，先用 Python 3.12 安装下节的分析依赖，再在项目根目录运行以下命令。首次最多下载约 3 GB，输出到本地后可与发布的汇总逐字节比较。

~~~bash
python -m scripts.build_screen --download --output .local/rebuilt-screen.json
python -c "import filecmp; print(filecmp.cmp('.local/rebuilt-screen.json', 'examples/marker_screen.json', shallow=False))"
~~~

如果已有文件，把 Xu 的 `GSE157329_cell_annotate.txt.gz`、`GSE157329_gene_annotate.txt.gz`、`GSE157329_raw_counts.mtx.gz` 和[颅面原始文件](https://datasets.cellxgene.cziscience.com/0ba987e4-3040-448d-a3db-49e0ea73c80b.h5ad)（命名为 `face_all.h5ad`）放在 `.local/screen/`。Lu 的两份压缩文件按下节放置。省略 `--download` 即可离线重建。省略 `--output` 则会覆盖随附示例。

[生成脚本](../scripts/build_screen.py)先校验文件摘要，再核对计数与注释的顺序。按阶段、胚胎或样本、标注和目标分组，统计五个基因各自为 0、1 或至少 2 个计数的组合频次。只保存汇总，不保存细胞编号或逐细胞矩阵。[筛选工具](../marker_screen.py)在读取时核对文件摘要和基因顺序。

## 重算 DRG

使用 64 位 Python 3.12，依赖版本见 [requirements.txt](../requirements.txt)。首次运行会下载约 301 MiB 压缩文件，流式读取表达表，生成稀疏 H5AD、分析记录与地图。下载及解压需要一些时间。数据和结果只保存在仓库的 `.local/` 下。

**macOS / Linux**

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python agent.py public
python server.py --run latest
~~~

**Windows PowerShell**

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe agent.py public
.\.venv\Scripts\python.exe server.py --run latest
~~~

如果已安装 uv，也可用 `uv venv --python 3.12` 和 `uv pip install -r requirements.txt` 准备虚拟环境。在该环境中执行后续命令。

**已有压缩文件时**，请按下表放置。保持原始压缩格式，不要重新打包。原始文件的 SHA-256 见 [public_drg.py](../public_drg.py)。

| 从 GEO 获取的公开文件 | 文件放置位置 |
| --- | --- |
| [GSE245310_human_DRG_meta.txt.gz](https://ftp.ncbi.nlm.nih.gov/geo/series/GSE245nnn/GSE245310/suppl/GSE245310_human_DRG_meta.txt.gz) | `.local/GSE245310_meta.txt.gz` |
| [GSE245310_human_DRG_gene_expr.txt.gz](https://ftp.ncbi.nlm.nih.gov/geo/series/GSE245nnn/GSE245310/suppl/GSE245310_human_DRG_gene_expr.txt.gz) | `.local/GSE245310_gene_expr.txt.gz` |

已有分区会核对摘要和抽样参数。改变抽样数时使用 `python agent.py public --cap 900 --rebuild`，这会覆盖缓存分区，保留之前的任务记录。要回到默认设置，请执行 `python agent.py public --rebuild`。

每次分析在 `.local/runs/<任务编号>/` 下写入进度 `status.json`、完整结果 `report.json`、逐核索引 `cells.tsv.gz` 和地图 `atlas.json.gz`。`--run latest` 读取最近启动且已完成的公开任务，也接受具体任务编号。省略 `--run` 始终使用随附示例。完整模式显示逐核投影，支持在地图基因面板内查询最多三个基因的同核检出。

## 怎么理解结果

- **分区**。分析集为 GW7_1、GW8_1、GW9、GW10_1、GW12_1、GW14。参考集为 GW7_2、GW8_2、GW10_2、GW12_2。两边样本名互斥。现有元数据不足以据此认定供体完全独立。
- **质控和分群**。默认阈值为 500 UMI、200 个检出基因和 20% 线粒体比例。仅剔除明确标为双细胞的核及未通过计数质控的核。示例中双细胞状态未知。分析集经过 log1p(CP10k)、PCA、近邻图和 Leiden 聚类。UMAP 基于同一近邻图。
- **参考投票**。特征选择和投影轴由参考集拟合。只考虑同阶段、同部位的参考核。15 个近邻至少有 9 票一致，且邻域距离通过参考分布的第 99 百分位阈值才接受。示例中有 6,744 个核存在适用参考，其中 6,188 个通过阈值。这是同一研究内的映射覆盖，不能用作跨胚胎准确率。
- **身份与差异**。分析集原标注用于事后核对。候选规则见 [identity.py](../identity.py)，分组差异与参考映射见 [analysis.py](../analysis.py)。配对供体少于三名时不报告供体层面的检验 q 值。
- **轨迹**。[trajectory.py](../trajectory.py) 以已有阶段和标记限制图上的方向，检查经过中间态的路径，并移除代表起点测试稳定性。结果用于提出发育假设，不能替代谱系追踪。

## 使用智能体工具

默认界面和 `ask.py` 根据群号、基因、样本名和关键词选择工具。文献检索使用随附卡片，结果给出原始链接和适用范围。查询时可明确指定一个群，或使用“所有群”比较分母。

~~~bash
python3 ask.py "联合标记筛选 CS12 POU4F1 ISL1" --json
python3 ask.py "哪些群的 POU4F1 和 ISL1 共检出比例最高？"
python3 ask.py "L1 的标注有哪些冲突？" --json
python3 ask.py "参考映射通过了多少？"
python3 ask.py "查文献 NTRK3"
python3 ask.py "h9a 和 h9b 有多少感觉类细胞？"
~~~

**接入 MCP 客户端**。指定启动命令为本机 Python 解释器，参数为仓库根目录下 `research_mcp.py` 的绝对路径，传输方式为 stdio。它只读随附公开汇总，提供 `cohort_counts`、`drg_overview`、`drg_group`、`gene_detection`、`marker_screen`、`trajectory` 和 `literature_search`。其中 `marker_screen` 接受空格分隔的 `genes`、目标组 `cohort`（`head`、`tg`、`drg`、`face` 或 `placode`）和 `stage`（`all` 或某一分期）。每次调用都需要说明核对目标 `purpose`。同一会话最多调用 16 次，重复计算返回已有证据编号。

**可选模型问答**。命令行使用 `ask.py --ai` 时会联系你指定的模型服务。它会把问题、工具说明及被调用工具的公开汇总结果发给该服务，可能产生费用。不要把敏感内容写进问题。使用外部接口时，请先确认其数据处理政策。

| 环境变量 | 内容 |
| --- | --- |
| `NEUROATLAS_BASE_URL` | 支持工具调用的 OpenAI 兼容端点，可填以 `/v1` 结尾的基础地址或完整请求地址。远程服务必须使用 HTTPS。 |
| `NEUROATLAS_MODEL` | 服务商指定的模型 ID |
| `NEUROATLAS_PROTOCOL` | `chat`（默认）或 `responses` |
| `NEUROATLAS_API_KEY` | 通过本机环境变量提供，不要写进源码或命令行参数。本机回环服务可留空。 |

配置好环境变量后，运行 `python3 ask.py --ai "请比较 L26 中的双基因共检出与严格候选数，列出局限。"`。报告中的发现必须引用本次会话已返回的 E 编号。程序会校验编号和回执结构，研究者仍需核对每个结论是否得到对应内容的支持。默认网页没有模型密钥输入或调用入口。另行使用 `python server.py --experiments` 启动的[实验研究台](experiments.md)可在网页内独立配置和测试模型服务。

## 测试与重建示例

`python3 -m unittest discover -s tests -v` 在本机运行，含两种模型协议的回环模拟测试。标准库环境跳过矩阵测试，安装完整依赖后再运行可覆盖矩阵、映射和轨迹。

以下维护命令会**覆盖对应的公开示例 JSON**。请在独立副本中运行，重算 DRG 时使用默认参数。提交前检查差异，保持示例只含汇总。

~~~bash
python -m scripts.build_cohort
python agent.py public --rebuild
python -m scripts.build_drg --run latest
~~~
