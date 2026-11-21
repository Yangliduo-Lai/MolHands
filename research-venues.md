# MolHands：会议核查与研究日程

核查时间：2026-11-11，Asia/Shanghai。本文区分**官方已公布日期**与**本项目内部计划**。未见正式 CFP 的年份不预测具体截稿日；往届日期只作为已经结束的周期记录。

## 可用于开题的结论

建议把 **NeurIPS 2027 作为主目标，ICML 2027 作为条件性冲刺目标**。这是一项从零开始、尚无实验结果的研究，先完成可复现的能力评测与因果对照，再依据证据强度和正式 CFP 选择主会或 evaluation 方向。ICLR 2027 和 AAAI 2027 的主会投稿均已截止，不应再列为本项目可投的下一站。

## 官方日期与状态

| 会议 | 投稿日期（官方） | 会议日期（与投稿日期分开） | 截至 2026-11-11 的判断 | 一手来源 |
|---|---|---|---|---|
| ICLR 2027 | 摘要 2026-09-18 AoE；全文 2026-09-25 AoE | 主会 2027-04-26—28，workshop 04-29—30 | 主会已截止；不要将会期误认为仍可投稿 | [CFP](https://iclr.cc/Conferences/2027/CallForPapers)、[Dates](https://iclr.cc/Conferences/2027/Dates) |
| ICML 2027 | **尚未公布**；CFP 页面仍表示将发布 | 2027-07-31—08-06，里约；主会 08-02—04 | 可作为条件性冲刺目标，不能承诺某个 2027 年 1 月日期 | [CFP](https://icml.cc/Conferences/2027/CallForPapers)、[Dates](https://icml.cc/Conferences/2027/Dates)、[首页](https://icml.cc/) |
| NeurIPS 2027 | **本轮未查到正式 CFP 或已公布截止日** | 官方 Future Meetings 仅列 Europe；城市和会期未列出 | 主目标；具体 track 与日程等待当届 CFP | [Future Meetings](https://neurips.cc/Conferences/FutureMeetings) |
| AAAI 2027 主技术轨 | 摘要 2026-07-21 23:59 UTC−12；全文 2026-07-28 23:59 UTC−12 | 2027-02-16—23，Montréal | 主会已截止 | [官方主技术轨 CFP](https://aaai.org/conference/aaai/aaai-27/main-technical-track-call/) |
| ICML 2026（历史周期） | 摘要 2026-01-23 AoE；全文 2026-01-28 AoE | 2026-07-06—11，首尔 | 已结束；不能把往届日期平移成 ICML 2027 的官方 deadline | [官方 CFP](https://icml.cc/Conferences/2026/CallForPapers)、[Dates](https://icml.cc/Conferences/2026/Dates) |
| NeurIPS 2026（历史周期） | 摘要 2026-05-04 AoE；全文含补充材料 2026-05-06 AoE | Sydney 主会所在地的整体活动 2026-12-06—12；卫星会场日程不同 | 投稿已结束；不能据此预测 2027 的确切日期 | [官方 CFP](https://neurips.cc/Conferences/2026/CallForPapers)、[首页](https://neurips.cc/) |

**时区换算：**AoE = UTC−12，上海 = UTC+8，相差 20 小时。因此某日 23:59 AoE 对应上海次日 19:59。只公布 AoE 日期而未列精确时刻时，页面应保留官方日期，说明按日末换算，不额外把推算时间标成官方时间。AAAI 全文的明确时刻对应上海 2026-07-29 19:59。

## Track 适配：事实与判断分开

- **ICML 的适配依据（2026 CFP，不能当作 2027 最终规则）：**官方主题明确包括 evaluation（评测方法、有效性、可复现性、人机协同）及 application-driven ML（包括 biosciences/physical sciences）。因此，MolHands 若对三维交互的作用提供可泛化、可复现的实验证据，主题上有合理匹配；单个 agent demo 或仅换基座模型不构成这个判断的充分证据。[ICML 2026 CFP](https://icml.cc/Conferences/2026/CallForPapers)
- **NeurIPS 主会的适配依据（2026 CFP）：**主题包含语言与多模态模型、AI/ML for physical sciences、health and biotechnology，并欢迎揭示既有方法能力和局限的深入分析。MolHands 可以以三维工具交互的机制和跨靶点收益为主会定位。[NeurIPS 2026 CFP](https://neurips.cc/Conferences/2026/CallForPapers)
- **重要名称更新：**NeurIPS 在 2026 年把 Datasets & Benchmarks 改名为 **Evaluations & Datasets（ED/E&D）**。该轨接受评测协议、交互评测、现有评测的审计与失败分析；不要求一定提出新模型或打败 baseline，但要说明评测贡献支持什么科学判断。[官方说明](https://blog.neurips.cc/2026/03/23/introducing-the-evaluations-datasets-track-at-neurips-2026/)、[2026 E&D CFP](https://neurips.cc/Conferences/2026/CallForEvaluationsDatasets)
- **2027 年 E&D 是否沿用、具体要求和日期，均需当届 CFP 确认。**不能把“NeurIPS 2027 D&B”当成已经公布的 track。若最终主要贡献是可复现工作台、交互能力诊断和评测协议，届时优先评估 E&D；若主要贡献是可泛化的交互方法与机制证据，评估主会。
- **可复现交付的含义：**2026 E&D CFP 对作为主要贡献的可执行 benchmark、环境、软件工具要求投稿时可执行代码可访问；FAQ 说明仅使用现有公开数据、未引入新数据的评测环境，无需满足新数据集的 hosting/Croissant 要求，但仍应遵守代码要求。这提示 MolHands 应提前准备匿名、可运行评测包，而不是把日志或网站当作 benchmark 已完成。[CFP](https://neurips.cc/Conferences/2026/CallForEvaluationsDatasets)、[FAQ](https://neurips.cc/Conferences/2026/EvaluationsDatasetsFAQ)

## 16 周主线（本项目建议，不是会议官方日期）

假设 2026-11-11 启动，至少有持续可用的多模态模型接口与基础计算预算。具体人力、费用、模型快照和工具许可证应在第一阶段记录。

| 周次 / 上海日期 | 工作 | 可验收交付物 / 决策门槛 |
|---|---|---|
| W1–2：2026-11-11—11-24 | 完成查新、任务边界、数据/代码访问；冻结工具动作与状态表示，搭建最小 PyMOL 观察—编辑—导出链路 | 能重放 1 条完整轨迹并导出含连接关系、键级、坐标的有效 SDF；无专用生成器和在线 docking 反馈；预注册主指标与失败分母 |
| W3–4：11-25—12-08 | 10 个预先固定口袋 pilot；同一模型做文本、静态视图、交互 3D 对照；定位化学/几何/工具失败 | 全量失败日志、原始姿态指标、单样本成本；若导出与工具稳定性不足，先修工具再做能力结论 |
| W5–6：12-09—12-22 | 固定数据切分、预算、提示词、评分版本；复现至少 2 个专用基线；扩到 30 口袋 | 冻结评测 manifest；基线复现差异表；确定 full study 费用与运行时间，不用挑出的最佳分子替代全样本 |
| W7–8：12-23—2027-01-05 | 扩展至计划的 100 口袋主体实验，保存所有 attempts；同时起草方法与实验部分 | 主对照完整表与按靶点分层结果；冻结模型快照；明确交互收益是否超过仅加图像/增加预算 |
| W9–10：01-06—01-19 | 第二个模型复验；口袋打乱/无口袋、固定多视图、交互动作等消融；成本匹配 | 跨模型、跨靶点稳健性；配对置信区间；识别结果受几何工具、后处理还是目标信息驱动 |
| W11–12：01-20—02-02 | 统一 Score/Min/Dock 分开评估，PoseBusters/几何/碰撞审计；失败分类 | 原始与修复后结果表；无效/超时/重复都纳入分母；不将 docking 评分等同真实亲和力 |
| W13–14：02-03—02-16 | 分布外口袋或独立复验集；整理可重放轨迹与反例；论文全文 | 主张—证据映射、局限与失败案例、独立数据/工具版本清单；不足则缩小结论 |
| W15–16：02-17—03-02 | 冻结结果；内部复现、匿名代码包、补充材料；选择当届正式 track | 同事可从 manifest 重跑最小子集；每条摘要主张有对应证据；得到可投稿版本 |

W17–20（03-03—03-30）可以留作补充稳健性实验与外部反馈缓冲，不作为承诺有收益的追加实验。任何超出完整审稿证据要求的实验都应有明确问题。

## 三条投稿路径

1. **主投：NeurIPS 2027（正式 track 与日期待定）。**目标在 2027-03-02 形成可复现稿件，留出补充实验空间。主会门槛是解释三维交互何时有用、为什么有用、边界在哪里；E&D 候选门槛是可复用评测环境与严谨的能力诊断。两者均不能仅靠包装名词或一个好看的案例。
2. **条件性冲刺：ICML 2027。**设置 2027-01-08 内部检查点（不是会议 deadline）：只有主对照/基线已经完整，且正式公布的投稿截止日仍留出至少两周用于完整写作和复核时才切换快线；否则保留 NeurIPS 主线。日期未公布前不制造倒计时，也不为赶会改变预注册协议或省略失败样本。
3. **备选：当届官方公布的 AI for Science / agents / ML for molecules workshop，或下一届主会。**Workshop 的名称、日期、论文归档与双投规则需当届核实。适合汇报严谨 pilot 或负结果；它不是主会已接收，也不应承诺“只要跑通就可发表”。如果最终只是没有显著收益，仍可形成可复现的能力边界研究，但是否足够某个 track 取决于证据与新见解。

## 引用清单

1. https://iclr.cc/Conferences/2027/CallForPapers
2. https://iclr.cc/Conferences/2027/Dates
3. https://icml.cc/Conferences/2027/CallForPapers
4. https://icml.cc/Conferences/2027/Dates
5. https://icml.cc/
6. https://neurips.cc/Conferences/FutureMeetings
7. https://aaai.org/conference/aaai/aaai-27/main-technical-track-call/
8. https://icml.cc/Conferences/2026/CallForPapers
9. https://icml.cc/Conferences/2026/Dates
10. https://neurips.cc/Conferences/2026/CallForPapers
11. https://neurips.cc/
12. https://blog.neurips.cc/2026/03/23/introducing-the-evaluations-datasets-track-at-neurips-2026/
13. https://neurips.cc/Conferences/2026/CallForEvaluationsDatasets
14. https://neurips.cc/Conferences/2026/EvaluationsDatasetsFAQ

## 排期衔接说明

2027-01-08 明确为是否启动加速排期的预检查，不是最终投稿决定。主线关键消融与后处理评测在后续周次完成；最终冲刺须等完整证据齐备且正式截稿前仍有至少两周。主线不保证赶上 ICML。
