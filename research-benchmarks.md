# MolHands：Benchmark / baseline / evaluation 调研笔记

核查日期：2026-11-11（Asia/Shanghai）。本文件是文献核查与拟议协议；没有下载运行模型、没有生成或评测任何实验分子。

## 1. 选择结论

**P0 主实验：采用 Pocket2Mol / TargetDiff 使用的 CrossDocked2020 处理版及固定 100 个测试条目，评价 de novo SBDD；以 CBGBench 的 fragment growing 协议承担首个受约束设计实验。** 两者的 split 分别核验，不能默认片段任务也有 100 条目。原始 CrossDocked2020、处理版以及自己的二次过滤不是同一份数据；锁定文件、split、mask、哈希与排除清单。

**P1 强化验证按论文主张选择：MolGenBench 的 de novo 场景补充目标相关性与已知活性化学空间分析，或经作者存档核验后的 Binding MOAD / DiffSBDD split 提供第二结构来源复验。** 首篇不额外展开完整 hit-to-lead / lead optimization 主任务。PLINDER 可补相似性与泛化审计；SMDD-Bench 移至 agent 任务参考，MOSES / GuacaMol 提供二维指标补充。PoseBusters / GenBench3D 是统一 evaluator 与协议，不是同类设计任务数据集。几何合格是 SBDD 的必要门槛，不足以独立证明靶点相关设计有效。

| 资源 | 原始证据 | 用途与限制 |
| --- | --- | --- |
| CrossDocked2020 | [原始论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC8902699/)；[原作者数据说明](https://github.com/gnina/models/blob/master/data/CrossDocked2020/README.md) | 原始集包含对同源/相似口袋进行交叉对接得到的构象，并非所有姿势都来自晶体真值；原论文提供 clustered cross-validation。采用处理版测试集时不可混称全量基准。 |
| Pocket2Mol / TargetDiff split | [Pocket2Mol 官方仓库](https://github.com/pengxingang/Pocket2Mol)；[TargetDiff 官方仓库](https://github.com/guanjq/targetdiff) | 两仓库都明确测试索引为 0–99。TargetDiff 明确使用与 AR / Pocket2Mol 相同的 split_by_name.pt，且清理 RMSD < 1 Å、裁剪到配体周围 10 Å；数据目录提供 test_set.zip。参考配体只可由 evaluator 用于定义统一口袋，不提供给 de novo agent。100 个测试条目不自动等于100个完全独立靶点家族。 |
| CBGBench · fragment growing | [论文](https://arxiv.org/abs/2406.10840)；[官方仓库](https://github.com/EDAPINENUT/CBGBench)；[片段任务配置](https://github.com/EDAPINENUT/CBGBench/blob/master/configs/frag/test/targetdiff.yml) | P0 受约束设计协议。官方提供 fragment 数据及 context / generation mask 配置；核验实际 split、固定原子坐标、连接条件与任务 checkpoint，不假定等同 de novo 的 100 条目。改变锚点或条件时标明“基于 CBGBench 的派生协议”，各方法共用 manifest。 |
| MolGenBench | [Nature Communications 论文](https://www.nature.com/articles/s41467-026-78105-8)；[官方代码与规则](https://github.com/Intelligent-Drug-Discovery-Lab/MolGenBench) | P1 可选：优先 de novo 场景，补目标相关性、已知活性分子再发现及化学空间分析。官方每目标 1,000 样本，覆盖 120 目标即每路线计划 120,000 样本；缩减子集或样本量须标派生评测，全部方法同预算重评。参考活性库仅对 evaluator 开放；再发现／相似性不是新分子的实测活性证据，未复现已知活性分子也不等于设计失败。 |
| Binding MOAD | [DiffSBDD 原论文数据声明](https://pmc.ncbi.nlm.nih.gov/articles/PMC11659159/)；[官方仓库](https://github.com/arneschneuing/DiffSBDD) | P1 可选：晶体来源的第二结构集。须核验作者存档中所选输入数据、split、版本与条款，不将公开权重或已采样分子误当完整输入数据。当前原域页面已不是原数据主页，不依赖旧 README 下载地址；本轮未下载数据。外部数据不保证专用基线或通用 LLM 从未见过。 |
| PDBbind | [PDBbind+ 官方网站](https://pdbbind-plus.org.cn/)；[订阅页](https://www.pdbbind-plus.org.cn/subscribe) | 带亲和力的结构资源，适合补充独立靶点/参考分析；不是现成的无泄漏分子生成排行榜。PDBbind+ 为商业化门户，不能默认免费公开再分发；需核实所选版本授权。该页面依赖 JavaScript，本轮未读取完整许可条款。 |
| SMDD-Bench | [预印本，2026-05-20](https://arxiv.org/abs/2605.21740)；[官方仓库](https://github.com/t7rs/SMDD-Bench) | 仅作 agent 任务补充。论文称502实例、5类任务、102靶点；包括 Interaction Point Discovery、Scaffold Hopping、Lead Optimization、Fragment Assembly。**仓库README却写500任务文件夹：运行前需核对发布版本和实际task manifest，不能假设总数已一致。** 工具包含结构预测与RDKit，部分目标使用Boltz2预测量；若换成纯PyMOL工具，应标“派生子协议”，不冒充原榜成绩。 |
| PoseBusters | [官方仓库](https://github.com/maabuu/posebusters)；[论文 DOI](https://doi.org/10.1039/D3SC04185A) | 官方支持新配体与蛋白检查：`bust ligand_pred.sdf -p protein.pdb`；不传reference ligand。de novo生成的是新分子，不能要求其与原配体化学身份一致或晶体RMSD<2Å。需要锁定版本、checklist和缺失检查的处理规则。 |
| GenBench3D | [原文](https://arxiv.org/abs/2407.04424)；[官方仓库](https://github.com/bbaillif/genbench3d) | 评测内部几何、应变、蛋白碰撞以及口袋分数。原文0–11%仅针对当时六种模型与该几何标准，不能写成当前SOTA普遍水平。仓库2025-04-12更改 generalized pattern 默认，影响Validity3D；CSD参考数据与商业scorer可能需授权，选择公开替代参考必须注明协议变化。 |
| MOSES / GuacaMol | [MOSES 官方](https://github.com/molecularsets/moses)；[GuacaMol 官方](https://github.com/BenevolentAI/guacamol) | 可借鉴validity、uniqueness、diversity、novelty、分布学习和多目标优化指标；不包含足以直接衡量蛋白口袋3D姿势质量的主任务。MolHands不能只靠这两者主张SBDD有效。 |

## 2. 专用基线层级

| 基线 | 已核实证据 | 对照意义 |
| --- | --- | --- |
| Pocket2Mol（ICML 2022） | [论文](https://proceedings.mlr.press/v162/peng22b/peng22b.pdf)；[代码](https://github.com/pengxingang/Pocket2Mol) | 等变图网络逐步采样原子/键；经典逐原子设计基线。 |
| TargetDiff（ICLR 2023） | [官方代码和论文入口](https://github.com/guanjq/targetdiff) | 等变扩散，采用同一100口袋split；已公开生成样本便于核查，但正式同协议对比最好统一运行或重评。 |
| MolCRAFT（ICML 2024） | [论文](https://arxiv.org/abs/2404.12141)；[官方代码，已迁移](https://github.com/GenSI-THUAIR/MolCRAFT) | Bayesian Flow Network，结构质量较强的后续基线；锁定MolCRAFT子目录/对应checkpoint，避免与MolJO或MolPilot混用。 |
| DiffSBDD（Nature Computational Science 2024） | [论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC11659159/)；[官方代码](https://github.com/arneschneuing/DiffSBDD) | 支持de novo、inpainting、片段连接、分子优化；在片段任务中可用相同固定原子及初始坐标，而不是与无条件生成结果混比。 |
| PocketXMol（Cell 2026） | [官方代码](https://github.com/pengxingang/PocketXMol)；[论文 DOI](https://doi.org/10.1016/j.cell.2026.01.003) | 公开训练/测试数据与weights，支持SBDD、片段链接/生长、docking等；建议作为当前较强模型扩展，不只对比2022/23模型。不同任务使用不同配置，训练数据重叠需披露。 |

最小主比较：完整 MolHands（I）、同条件专用生成模型、同一通用模型的 LLM→SMILES→构象／docking 路线。de novo 优先 TargetDiff + MolCRAFT；片段任务优先 DiffSBDD / PocketXMol 的受约束配置，或核验 CBGBench 对应任务权重。原始 de novo checkpoint 不能直接冒充 fragment growing 基线；CBGBench 实现与原作者实现分别标识。SMILES 路线计入构象搜索成本，并在片段任务复核锚点图和坐标。

## 3. 拟议实验协议（研究设计建议，非文献结论）

### 任务与信息边界

- **主任务 de novo**：只给统一预处理的受体口袋、中心、约束和原子/残基坐标；去掉完整参考配体及其名称、SMILES、隐藏对象、文件路径提示。口袋由参考配体中心定义需在论文明确，这不等于给完整配体，也不等于blind pocket discovery。
- **首个能力实验 fragment growing**：沿用经核验的 CBGBench 片段条件，所有方法得到相同固定片段、3D坐标、冻结原子和允许修改范围；隐藏其余参考配体。须真实扩展分子，不能仅输出原片段。与 de novo 分开表格；首篇不增加完整配体 lead optimization 主任务。
- 若同一口袋有多个 mask，预先冻结选择或全部保留并分层统计，报告“口袋—片段条件数”和独立口袋数；多个 mask 不是多个独立靶点。
- 统一氢原子、质子化/互变异构、金属/水处理、元素范围、大小范围、受体刚性、docking box与文件转换；主实验先明确排除复杂金属配位和共价结合，记录原因，不因某模型失败临时剔除。
- 坐标+分子图为可审计状态；输出必须含原子、键级、形式电荷、立体化学、3D坐标的SDF，以及完整action log。截图不是分子结果。
- 通用片段模板是化学/几何先验，必须公开库和理想化规则；禁止目标相关配体检索、隐藏自动构象搜索或修复。首轮只返回 schema、ID 和执行错误；RDKit / PoseBusters 质量评价放在结束后。若加入在线价态等化学合法性反馈，须作为明确、统一的工具条件披露，不能悄悄替模型选择结构。

### 方法机制的内部对照（不替代完整设计路线主比较）

1. T：同一LLM、坐标文本、相同编辑工具与操作额度。
2. S：T + 固定多视图；每次结构编辑后按固定相机重新渲染，禁用主动选视角。
3. I：同样的基础信息 + 主动旋转、缩放和局部观测。
4. N：无口袋 / 置换口袋负对照，验证模型确实利用靶点；具体冻结定义需提前制定。

不要让 I 同时多获得坐标信息、更多编辑步骤或更多模型tokens，否则不能归因为交互。设相同总模型/工具调用上限，记录图像数量与分辨率；增加等图像预算或等耗时敏感性对照。所有主组只在结束后由统一evaluator评分；若加入在线Vina/PoseBusters反馈，应作为独立后续因子。

### 样本量与阶段

- **片段开发 pilot（拟议）**：独立开发集 10 口袋 × 20 尝试 × T/S/I = 600 条轨迹。开发集与两个最终任务的测试口袋及近邻分离；不得用最终测试集选 prompt / 阈值。
- **de novo 确认实验（拟议）**：CrossDocked 100 测试条目 × 20 尝试 × T/S/I = 6,000 条轨迹，其中完整 MolHands（I）2,000 次；各专用模型与 SMILES 路线各 2,000 次，另计预算。冻结协议后可先运行每条目 5 次，即 T/S/I 共 1,500 条，作为预注册首批样本；不根据显著性更换策略或选择性追加。
- **片段确认实验（拟议）**：按 CBGBench 实际核验 manifest 的 N 个“口袋—片段条件”计算，T/S/I 共 N × 20 × 3 条轨迹，各完整设计路线为 N × 20 次。N 不默认等于 100；独立口袋数另报。
- **强化验证另立预算**：MolGenBench 官方 de novo 每目标 1,000 样本 × 120 目标 = 每路线计划 120,000 样本，不保证全部有效；保留全部尝试日志并注明实际交付有效数。小子集／低预算须标派生评测，同预算重评所有方法，不能与官方不同样本量的再发现率直接排名。MolGenBench 或 MOAD 优先比较完整 MolHands 与主要路线，不自动重复全部 T/S/I。先估计单条 token、秒数及费用再扩量，不编造美元成本。
- 同一口袋的20分子不是20个独立靶点。先算每口袋指标，再做方法配对差值；按蛋白/口袋家族聚类重采样，给95% bootstrap CI。汇报口袋数量和有效家族数量。pilot效应量仅用来讨论样本量，不承诺一定达到显著。

### SBDD 主结果与可行性门槛

主结果联合呈现设计可行性、目标约束／相互作用、计算适配、性质／多样性及成本，并用无／错配口袋对照检验目标依赖。预注册完整 MolHands 与同任务基线的主要比较、各比较终点及多重比较处理；T/S/I 是机制分析。**原始姿势合格产出率是必要门槛，不能独立充当有效 SBDD 的证明**：

`Y_raw = (# 同时满足化学有效、内部3D合格、口袋碰撞合格及任务硬约束的最终输出) / (# 全部启动的设计尝试)`

任务硬约束包括冻结的大小、连通性、口袋内定位要求；fragment growing 还必须保持锚点图和坐标并产生真实扩展，不要求唯一恢复被删除的参考分子。目标相互作用与计算评分独立报告，避免把“无碰撞”当作结合充分证据。

合格阈值与checklist在开发集冻结。进一步报告每层条件通过率，防止一种汇总率掩盖失效原因。无效、无输出、超时都在分母；重复结构计入已发起尝试，但另报告“去重合格产出率”，不要把所有重复都删掉再算成功率。异常工具故障预先定义是否允许重试及记账方式。

次终点：QED、SA、分子量/logP、重原子数、骨架多样性、训练/参考集新颖性、蛋白相互作用指纹；QED/SA是代理，不能代表可成药/实际可合成。新颖性只针对可访问参考库，不声称相对闭源LLM预训练集全新。

### Vina 三层结果：必须拆开

官方教程清楚区分 `score()`、`optimize()` 和 `dock()`：[Vina Python scripting](https://autodock-vina.readthedocs.io/en/latest/docking_python.html)。[Vina advanced manual](https://vina.scripps.edu/manual/)列出 score_only 与 local_only。

| 项 | 输入处理 | 可回答的问题 |
| --- | --- | --- |
| Score | 保留agent原始坐标，完成必要且记录的格式/氢/电荷准备后直接评分 | 原始结构放置是否合理；不允许转换时重新嵌入坐标 |
| Min | 从同一原始坐标做统一局部优化，另保存结果 | 局部位姿与可转键调整能改善多少；不默认修复内部键长、键角或环几何 |
| Dock | 从同一原始分子出发重新搜索结合姿势，另保存结果 | 分子图在外部姿势搜索支持下的计算适配潜力 |

三支从原始产物独立分支，避免把前一支局部优化的结果默认为后一支原始结果。所有方法用同一receptor准备、box、seed规则、exhaustiveness和scorer版本；分别报告原始/Min/Dock的3D通过率和分数。高分原始无效构象不可当成功；分数表注明可评样本数与失败率，并同时报告合格子集，避免只筛掉失败样本后获得虚高平均。新分子没有真实pose真值，不能用与原参考配体RMSD衡量de novo成功；可测同一生成分子原始与优化后位移，需说明其含义。

**Dock改善不证明LLM会摆放；Vina改善不等于实测亲和力或药效改善。** 不将kcal/mol分差换算成真实活性倍数。

fragment growing 的 Min / Dock 必须保持或复核锚点约束；若所用工具无法冻结锚点，无约束结果只能单列诊断，不能计入受约束任务成功。

### 泄漏与成本

- 固定split是与历史方法可比的必要条件，不证明通用LLM无污染。移除PDB ID/配体名称可降低显式检索提示，但不能消除记忆；补充去重、相似性分析、较新结构的时间外推集合，明确残余不确定性。
- 现有专用baseline在CrossDocked/MOAD等上的训练暴露不同，应记录其训练集与已知重叠；“外部集”也必须做训练重叠检查。
- MolGenBench 活性参考库仅对 evaluator 开放，冻结数据版本和每目标样本量；参考配体只用于定义统一口袋，不能向 de novo agent 暴露完整结构。已知活性分子再发现可能受记忆影响，不能直接归因为设计能力。
- 比较固定尝试数与固定推理预算两条曲线。所有成功与失败均计tokens、图像数、编辑动作、评分调用、墙钟时间、硬件和API费用；不能用LLM best-of-100对比专用模型全体均值。
- GenBench3D历史样本不应直接与自己重评结果拼表：版本、原始/后处理状态、有效集分母、scorer及受体准备均可能不同。

## 4. 可直接写进开题的判断

本项目无需新建大规模数据集即可开展：先以 CBGBench 片段生长验证受约束设计，以 CrossDocked 固定 100 测试条目承担 de novo 主比较；各自冻结条件和预算，不混表。完整 MolHands 与同任务专用模型、同基座 SMILES 路线共同回答通用模型直接做 SBDD 的能力与差距，T/S/I 解释方法机制。按主张和预算选择 MolGenBench 的目标相关性验证或经核验的 MOAD 第二结构集复验，不将 SMDD 或完整 H2L 扩为首篇主任务。第一阶段应得到可信的能力和失败模式证据，不预设击败专用模型；只有跨口袋、等预算的稳定改善才能支持“三维交互提升设计”。

## 最终审稿补充

- 公开 SDF 可能只含成功或过滤后的产物，仅可做注明筛选状态的条件质量重评；成功产出率与成本对比须重跑或取得完整尝试日志。
- 无碰撞不等于适配良好；主指标加入冻结的大小、连通性、口袋内定位要求，相互作用约束单独报告。
- T/S/I 只识别图像与主动观察的增益；闭环与直接3D编辑本身的作用需独立开环/二维编辑对照。
- 错配口袋须统一中心及规范坐标框架，并匹配口袋规模，避免坐标错位混淆。
