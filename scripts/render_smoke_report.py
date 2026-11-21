#!/usr/bin/env python3
"""Build an offline result page from evaluation_summary.json and raw run artifacts."""
from pathlib import Path
import json,html,base64
ROOT=Path(__file__).resolve().parents[1]
RUNS=ROOT/'runs/astra-smoke-20261111'
s=json.loads((RUNS/'evaluation_summary.json').read_text())
esc=lambda x:html.escape(str(x))
labels={'fragment_001':('片段生长 01','PAK4 口袋 · 固定六元环'), 'fragment_002':('片段生长 02','BAZ2A 口袋 · 固定六元环'), 'denovo_001':('从头设计 01','PAK4 口袋 · 无配体起点')}
def flag(v):return '通过' if v is True else ('未通过' if v is False else '未评')
rows=[];cards=[]
for r in s['results']:
 rid=r['run_id'];label,target=labels[rid];p=RUNS/rid
 rows.append(f'<tr><td>{label}<small>{target}</small></td><td>{r.get("heavy_atoms","—")}</td><td>{flag(r.get("chemical_validity"))}</td><td>{flag(r.get("task_constraints_pass"))}</td><td>{flag(r.get("posebusters_all_configured_checks_pass"))}</td><td>{r["counts"]["edit_actions"]}</td></tr>')
 if not r['submitted']:cards.append(f'<article><h3>{label}</h3><p>尚无最终提交；此前被外部中断。计入已启动尝试，不作为已完成设计。</p></article>');continue
 pic=''
 if (p/'candidate.png').exists():
  b64=base64.b64encode((p/'candidate.png').read_bytes()).decode()
  pic=f'<img src="data:image/png;base64,{b64}" alt="{label} 的真实 PyMOL 输出">'
 note=json.loads((p/'design_note.json').read_text()) if (p/'design_note.json').exists() else {}
 reason=note.get('public_design_basis',note.get('brief_public_rationale',''))
 if not isinstance(reason,str):reason=json.dumps(reason,ensure_ascii=False)
 d=r.get('diagnostics',{})
 details=f'<p>锚点最大位移：{r.get("anchor_max_displacement_angstrom","不适用")} Å；蛋白碰撞对数：{d.get("num_pairwise_clashes_protein","—")}；能量比：{d.get("energy_ratio","—")}。</p>'
 failures=', '.join(r.get('posebusters_failed_or_missing',[])) or '无'
 cards.append(f'''<article><h3>{label} <small>{target}</small></h3>{pic}<code>{esc(r.get('smiles','无法生成 SMILES'))}</code><p>{esc(reason)}</p>{details}<p>未通过／缺失的 PoseBusters 检查：{esc(failures)}</p><p><a href="{rid}/candidate.sdf">原始 SDF</a> · <a href="{rid}/actions.jsonl">动作日志</a> · <a href="{rid}/evaluation.json">独立检查</a> · <a href="{rid}/posebusters_full.csv">完整 PoseBusters 表</a></p></article>''')
page=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MolHands · Astra 实际试跑结果</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f6fa;color:#182235;font:15px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif}}main{{max-width:1160px;margin:36px auto;padding:0 24px}}header{{background:linear-gradient(120deg,#123a66,#0b8f7c);color:white;border-radius:18px;padding:36px}}h1{{margin:8px 0;font-size:32px;line-height:1.4}}h2{{font-size:23px}}h3{{font-size:19px}}small{{display:block;font-size:12px;font-weight:400;opacity:.72}}section,article{{background:white;border:1px solid #e4e9f1;border-radius:16px;padding:25px;margin-top:20px}}.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:20px 0}}.stat{{background:#ffffff17;border:1px solid #ffffff33;border-radius:12px;padding:16px}}.stat strong{{display:block;font-size:26px}}.notice{{padding:16px;border-left:4px solid #d97706;background:#fff9ed}}.wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;min-width:700px;text-align:left}}th,td{{padding:13px;border-bottom:1px solid #e4e9f1}}th{{background:#f4f7fc}}a{{color:#2563c9}}.cards{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}article{{margin-top:0}}img{{width:100%;height:auto;display:block}}code{{display:block;overflow-wrap:anywhere;background:#f4f7fc;padding:10px}}li{{margin:7px 0}}footer{{color:#667085;font-size:12px;padding:20px 0}}@media(max-width:700px){{main{{padding:0 14px;margin:16px auto}}header{{padding:23px}}h1{{font-size:26px}}.stats{{grid-template-columns:1fr 1fr}}.cards{{grid-template-columns:1fr}}section,article{{padding:18px}}}}@media print{{body{{background:white}}main{{max-width:none;margin:0;padding:0}}header{{print-color-adjust:exact}}article{{break-inside:avoid}}}}
</style></head><body><main><header><small>ACTUAL SMOKE TEST · 核对日期 2026-11-12</small><h1>Astra 能否实际操作分子工作台？</h1><p>已运行的少量能力试验。模型配置为 gpt-6-astra，实际使用 PyMOL 渲染、确定性图／坐标编辑和提交后独立结构检查。</p><div class="stats"><div class="stat"><strong>3</strong>已启动设计尝试</div><div class="stat"><strong>{s['submitted']}</strong>最终 SDF 提交</div><div class="stat"><strong>{s['qualifying_raw_outputs']}</strong>同时满足任务与质检</div><div class="stat"><strong>2</strong>独立蛋白口袋</div></div></header>
<section><h2>本轮能说明什么</h2><p>通用模型已实际调用工具构建分子，留下原始三维结构、截图与动作记录。两个片段任务都采用“固定六元环 + 新增 3 个重原子”的简单扩展；相同的酰胺策略不能证明模型已形成针对不同靶点的设计能力。三次均只执行一批化学编辑，未展示多轮修正。从头设计产物的化学有效性与内部几何通过，但蛋白距离及体积重叠检查未通过，说明本次摆放存在蛋白碰撞。</p><div class="notice">本轮是小规模试跑，不是正式 benchmark 成绩。尚无 Vina Score / Min / Dock、专用生成模型对照、T/S/I 消融或真实结合活性结果，不能据此宣称有效药物设计或通用成功率。</div></section>
<section><h2>逐尝试结果</h2><div class="wrap"><table><thead><tr><th>任务</th><th>重原子</th><th>化学有效</th><th>任务约束</th><th>PoseBusters</th><th>编辑动作</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div><p>分母保留全部 3 次启动；从头设计与第一个片段任务共享口袋。片段锚点来自已有配体，仅新增部分由模型构建。PoseBusters 使用 dock 配置、无参考配体身份或参考 RMSD 要求；缺少水、辅因子或对应环系时，相应通过项不构成这些相互作用的证据。</p></section>
<section><h2>原始产物与可复核记录</h2><div class="cards">{''.join(cards)}</div></section>
<section><h2>数据、模型与方法边界</h2><ul><li>来源：CBGBench 作者公开的 CrossDocked 测试结构包，包含 100 对口袋／配体；本轮选其中 2 个口袋。自行切出的片段条件属于派生任务，未运行正式 CBGBench fragment mask 或完整榜单。</li><li>模型：通过 collaboration 工具显式配置 gpt-6-astra；没有独立 API 响应中的 backend snapshot、token 用量或费用记录。从头设计在外部中断后由新 Astra 上下文恢复，须单独披露。</li><li>实现：PyMOL 负责可视化；RDKit 适配层按模型给定的原子、键和坐标执行。未调用专用生成器，也未在设计阶段嵌入、力场优化或对接。</li><li>评价：RDKit {esc(s['versions']['rdkit'])}；PoseBusters {esc(s['versions']['posebusters'])}。能量比检查会在 evaluator 内生成参考构象，但不改动提交 SDF、不向设计代理反馈结果。</li></ul><p><a href="evaluation_summary.json">汇总 JSON</a> · <a href="../../data/smoke/manifest.json">冻结任务 manifest</a> · <a href="../../data/benchmarks/cbgbench/provenance.json">原始数据来源</a> · <a href="../../scripts/evaluate_smoke.py">评价脚本</a> · <a href="../../index.html">原开题方案</a></p></section><footer>下一步需验证目标信息是否带来收益，并扩展候选规模与同条件基线；这 3 次试跑只用于判断工具与最小构建能力。</footer></main></body></html>'''
(RUNS/'report.html').write_text(page)
print(RUNS/'report.html')
