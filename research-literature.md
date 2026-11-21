# MolHands：近邻工作核查

核查日期：2026-11-11（Asia/Shanghai）。以下为公开论文/官方项目资料核查，未运行任何方法或复现实验。论文中的效果均是原作者报告。

## 最接近的工作与边界

| 工作 / 日期 | 已有能力 | 与拟议 MolHands 的边界及开题措辞 |
| --- | --- | --- |
| **El Agente Estructural: An Artificially Intelligent Molecular Editor**；arXiv 2026-02-04 | VLM + 原子索引，观察 PyMOL 渲染，调用确定性的几何编辑、片段替换和受约束 xTB 优化；明确以工具操纵 3D 结构而非专用生成模型完成编辑。 | 是“多模态 + 直接三维工具编辑”的最近近邻，不能宣称此前没人做。论文示例主要为小分子、反应中间体、配位/有机金属体系；未见以蛋白口袋配体设计为主的系统基准与预算匹配优化实验。其“ligand binding”不应直接译成已完成蛋白—配体设计基准。 |
| **MolecureAI: an agentic AI platform for autonomous drug discovery**；Frontiers in Pharmacology，2026-09-29 | LLM 生成 SMILES，选择设计策略；理化→ADMET/代谢→docking→pose 的成本有序评估，跨 campaign 记忆与 MCP 工具。 | 已有自主闭环和结构评估；主生成接口为 SMILES，不是模型在口袋原位执行三维几何动作。不能把“闭环、工具、记忆”本身作为独占新意。 |
| **Do Language Models Dream of Binding Molecules? Benchmarking LLMs under Spatial Constraints（3D-Fit）**；arXiv 2026-07-20 | 将口袋、锚点片段、药效团及必要相互作用转换为紧凑文本，LLM 输出 Simplified SDF（原子、坐标、键）；对照专用三维模型。 | 已有通用 LLM 直接输出三维配体及多条件基准。主评估禁止 LLM 使用外部工具/网页检索；工具动作闭环应作为不同设置，并与相同预算和同类优化后处理比较。 |
| **ToolMol: Evolutionary Agentic Framework for Multi-objective Drug Discovery**；arXiv 2026-05-12 | 多目标遗传搜索 + LLM 调用 7 个 RDKit 图编辑工具；Boltz-2 affinity、QED、SA 评价，三靶点，另报告 ABFE。 | 已有工具调用驱动的药物优化。动作修改 RDKit 分子图/SMILES，包括原子替换、官能团添加、交叉，而不是在口袋原位持续维护三维坐标并做空间动作。不可宣称首次 agentic 工具优化。 |
| **A Collaborative Framework Integrating Large Language Model and Chemical Fragment Space: Mutual Inspiration for Lead Design（AutoLeadDesign）**；arXiv 2025-07-17，v2 07-22 | 迭代碎片库统计与 LLM 重组，DeepSeek-v3 输出 SMILES；RDKit ETKDG 生成构象，smina docking；10 口袋及 PRMT5/PLpro 案例。 | 已有 fragment-guided LLM 搜索与 docking 反馈，但三维构象由工具生成和 docking，非 LLM 的原位几何动作策略。论文把 docking 描述成活性证据的强说法不宜照搬；没有实验测定就只写计算评价。 |
| **CIDD: Collaborative Intelligence for Structure-Based Drug Design Empowered by LLMs**；NeurIPS 2025 主会 | 先用专用 3D-SBDD 模型生成支持分子，再以 LLM 做相互作用分析、设计、反思和选择；在 CrossDocked2020 评估。 | 已有 LLM 化学推理 + 三维生成器协作和改良闭环；依赖专用三维生成器的初始提案，区别于无专用生成器的几何动作策略。arXiv 早稿标题和结果与 NeurIPS 定稿不同，不混用数值。 |
| **ChatMol Copilot: An Agent for Molecular Modeling and Computation Powered by LLMs**；ACL L+M Workshop，2024-08 | function calling、Redis 数据引用和生成 Python 编排分子建模工具；包括蛋白设计及小分子计算，官方项目含 docking 与小分子生成。 | 证明“自然语言 + 科学工具编排”已有成熟先例，不能作为新意。不要混淆 Bioinformatics 2024 同名 ChatMol（Ellenzzn/ChatMol，对话式分子模型）与这里的 ChatMol/ChatMol copilot。 |
| **Agentic PyMOL: Structural analysis in PyMOL through natural language**；The Stacks，2026-06-03 | MCP 将 PyMOL 暴露为 typed tools，读取坐标、距离、RMSD 等结构化数据，也支持可视化、选择、对齐与渲染。 | 官方明确以轻量结构分析桥为范围，不捆绑 docking/生成器。可复用为环境基础，但不能把 PyMOL agent 接口或“看 + 测量”称为首次。 |
| **Speak to a Protein: An Interactive Multimodal Co-Scientist for Protein Analysis**；JCIM，2026，collection date 2026-10-12 | 文献/结构/配体检索、可见三维场景、工具闭环、代码执行，研究口袋、构象变化与 SAR。 | 是交互多模态结构分析/假设生成近邻；论文主要展示分析，不是受控的蛋白口袋原位配体设计基准。不能写成“目前没有模型能看三维场景并调用工具”。 |

## 3D-Fit 表 1 数值核验

原文 Table 1，**Pocket-only / CrossDocked2020**；R = Raw，O = 经 UniDock 局部 pose optimization。UniDock 值为中位数、单位 kcal/mol，越低越好；PB Intra 是通过全部论文列出的分子内部几何检查的比例，PB Inter 是通过口袋相容性检查的比例。

| 模型 | UniDock R | UniDock O | PB Intra R | PB Intra O | PB Inter R | PB Inter O |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GPT 5.5 | +19 | -6.5 | 23% | 30% | 6% | 99% |
| PocketXMol | -6.3 | -8.2 | 89% | 88% | 91% | 93% |

用户材料中的 +19/-6.5/23% 和 -6.3/-8.2/89% **可核验**，但必须明确三列含义。23% 不是总体任务成功率，89% 也不是全条件联合成功率；不能由这些值推出实验亲和力。表中 N Hvy 恰好也为 23，引用时避免列错位。原文同时比较 PLINDER，不能将此表 CrossDocked 行概括为全部数据集。PDF 截图工具不可用，核验依据为 arXiv HTML 与 PDF 提取的完整表格/指标说明。

## 可直接引用的第一方来源

1. El Agente Estructural 原文：https://arxiv.org/html/2602.04849v1
2. El Agente 案例与完整轨迹：https://github.com/aspuru-guzik-group/ElAgenteEstructuralCaseStudies
3. MolecureAI 原文：https://pmc.ncbi.nlm.nih.gov/articles/PMC13658513/
4. 3D-Fit 原文：https://arxiv.org/html/2607.18144v1 （Table 1；§5.1、§5.3；PDF：https://arxiv.org/pdf/2607.18144）
5. ToolMol 原文：https://arxiv.org/html/2605.12784v1
6. AutoLeadDesign 原文：https://arxiv.org/abs/2507.13580 （方法核查：https://arxiv.org/html/2507.13580v1，§3.4–3.5）
7. CIDD 定稿：https://papers.nips.cc/paper_files/paper/2025/hash/14391f8ff68b7c51314f7897c581af9c-Abstract-Conference.html （早稿仅用于方法说明：https://arxiv.org/html/2503.01376v1）
8. ChatMol Copilot 原文：https://aclanthology.org/2024.langmol-1.7/ ，官方代码：https://github.com/ChatMol/ChatMol
9. Agentic PyMOL 官方论文：https://thestacks.org/publications/resource-agentic-pymol ，代码：https://github.com/Arcadia-Science/agentic-pymol
10. Speak to a Protein 原文：https://pmc.ncbi.nlm.nih.gov/articles/PMC13663485/

## 新意应收窄成可检验假设

可辩护的候选研究问题：在不调用专用口袋条件生成器的设定下，让通用多模态模型通过可执行、受约束的三维编辑动作，持续维护蛋白口袋中的配体几何状态，并利用多视角观察与数值反馈，能否提高**原始 pose 的几何有效性、锚点/相互作用约束联合满足率及单位预算收益**？

这仍是待验证假设，不是已确立创新。最近邻组合是 Estructural（动作接口）+ 3D-Fit（任务与评价）+ ToolMol（工具优化闭环）。必要消融至少包括无图像、无数值反馈、无闭环、二维图编辑后重新嵌入/docking；主要贡献应来自严格设定、公平评估、机制分析与可复现轨迹，不能只把现成工具接入 LLM 后声称“首次”。

## 未核验与限制

- 未核验所有原作者代码的可安装性、许可和复现成本；公开案例仓库不等于完整 agent 代码。
- ToolMol 同名 GitHub 搜索出现 JingwenGu/ToolMol，但未证明是 2605.12784 对应作者官方实现，不能直接当作该论文官方代码。
- CIDD NeurIPS PDF 体积超出 web 解析上限；定稿摘要已核验，细节对照的是早期 arXiv v1。开题优先引用定稿，不复用 v1 的效果数字。
- 未获得 MolHands 自身代码、数据或实验日志，不能写成已完成原型/实验。
