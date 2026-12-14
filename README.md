# NeuroAtlas · 胚胎感觉神经元科研智能体

**换一个胚胎，模型还能认出感觉神经元吗？如果认错了，研究者能看出原因吗？**

NeuroAtlas 帮助发育生物学研究者逐群检查感觉神经元的候选身份。选中一个细胞群，就能对照标记组合、参考投票和作者注释，追查分歧，导出带出处的复核报告。

[使用与复现](docs/workbench.md) · [参与协作](https://github.com/yizego1-star/NeuroAtlas/issues) · [试验设计](docs/benchmark.md) · [贡献指南](CONTRIBUTING.md) · [English](docs/overview.md)

## 先用公开数据跑起来

安装 Python 3.9 或更高版本后，在终端运行以下命令。也可通过 GitHub 的 **Code → Download ZIP** 下载，解压后在项目根目录执行最后一行。

~~~bash
git clone https://github.com/yizego1-star/NeuroAtlas.git
cd NeuroAtlas
python3 server.py
~~~

在浏览器打开 [127.0.0.1:8770](http://127.0.0.1:8770)。研究台自带两份公开数据的汇总和 19 张文献证据卡。默认离线运行，无需安装第三方包、准备 GPU 或配置模型密钥。

![NeuroAtlas 公开研究台，左侧为人类背根神经节的 UMAP 与群内标记检出率，右侧为候选身份、反例与出处。](docs/workbench.png)

**先试 L26。** 选择“共检出”，看 NTRK3 和 RUNX3 同时出现于多少个细胞核。再点“身份依据”，检查额外条件怎样影响候选数。切到 L1，可以看到标记组合和作者注释的分歧。

也可以直接在终端提问。

~~~bash
python3 ask.py "L26 中 NTRK3 和 RUNX3 共检出多少？"
python3 ask.py "h9a 和 h9b 来自同一个胚胎吗？"
python3 ask.py "双细胞会怎样影响标记解读？查文献"
~~~

## 当前能做什么

| 入口 | 可复核的内容 |
| --- | --- |
| [背根神经节 · GSE245310](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE245310) | 从 Lu 等公开的单核 RNA 计数中按样本抽取分析集和参考集。示例含 10,344 个分析核、7,059 个参考核和 34 个 Leiden 群。可以检查共检出、映射分歧、邻群对照和发育路径假设。 |
| [头部队列 · GSE157329](docs/benchmark.md) | 检查 Xu 等的作者标签、胚胎分组和统计分母。示例只提供注释汇总，不支持查询这批细胞的基因表达。 |
| [智能体工具](docs/workbench.md#使用智能体工具) | 本地规则问答、文献检索、只读 MCP 服务，以及可选的模型工具调用与引用编号校验。 |
| 细胞身份识别模型 | 正在审核标签并设计跨胚胎验证。尚未发布训练权重或跨胚胎成绩。 |

## 从原始数据重算

完整分析使用 Python 3.12 和 CPU。以下为 macOS 或 Linux 命令，Windows 用法及离线输入见[复现指南](docs/workbench.md)。

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python agent.py public
python server.py --run latest
~~~

首次分析从 NCBI GEO 下载约 301 MiB 压缩文件，校验 SHA-256 后在本机生成分区、逐核地图和分析记录。打开新版研究台前，请先用 Ctrl+C 停止占用同一端口的服务。默认示例使用按网格汇总的地图。

## 第一个问题有多难

从 [Xu 等人的公开图谱](https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE157329) 中选出 6 份头部相关样本，一共 50,059 个细胞。作者将其中 422 个标为感觉神经元。**即使把每个细胞都判成“其他”，准确率也有 99.16%，却找不回一个目标。**

![5 个胚胎的作者注释分布。三叉神经节 239 个，背根神经节 183 个，共 422 个感觉类标签。](docs/cohort.svg)

图中是原作者的注释数量。TG 代表三叉神经节，DRG 代表背根神经节。有一份样本同时包含头部和上躯干，因此两类要分开报告。

我们准备**每次留出一个完整胚胎**，看模型能找回多少目标、推荐中有多少误报、哪些细胞应该暂缓判断。最终希望研究者点开每个候选时，都能看到这次判断的依据和局限。

在项目根目录运行 `python3 scripts/cohort.py --download`，可以直接从 GEO 校验并复现表格。`h9a` 和 `h9b` 来自同一个胚胎。

## 一起做什么

| 你感兴趣的方向 | 可以从哪一步开始 |
| --- | --- |
| 发育生物学、单细胞分析 | [审核容易混淆的细胞标签](https://github.com/yizego1-star/NeuroAtlas/issues/1)，先从耳泡、嗅上皮等具体例子开始。 |
| 机器学习、统计 | [实现按胚胎划分的验证集](https://github.com/yizego1-star/NeuroAtlas/issues/2)，用测试证明同一胚胎不会同时出现在训练和测试中。 |
| 科研智能体、交互设计 | [设计一张可追溯的候选细胞证据卡](https://github.com/yizego1-star/NeuroAtlas/issues/3)，展示证据分歧时怎样向研究者解释。 |

不写代码也可以参与。欢迎在对应 Issue 留言，说明想解决的问题和准备交付的内容。也可以[提出新方向](https://github.com/yizego1-star/NeuroAtlas/issues/new/choose)。中英文均可。

## 接下来

1. **先做感觉神经元筛选。** 固定标签规则，比较两个基线，公开逐胚胎结果和误判例子。
2. **再区分易混细胞。** 检查其他神经元、上皮、神经前体等群体的误报，评估跨图谱迁移。
3. **由研究者复核。** 在现有群体报告上增加单细胞候选复核与分歧记录。只有大类识别稳定后，再单独评估感觉神经元亚型。

表达相似性无法单独证明解剖来源、谱系或发育去向。公开协作请仅使用可公开引用的资料和合成示例，不要上传受限数据、可识别信息或访问凭据。
