#!/usr/bin/env python3
"""Summarize the selected pilot without mixing it with historical paper scores."""
import base64
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
from html import escape
import json
import math
from pathlib import Path
import statistics

from report_molhands_method_pilot import integrated_section
from report_molhands_v2 import iteration_section

ROOT=Path(__file__).resolve().parents[1]
RUN=ROOT/'runs/astra-pymol-pilot-20261112'
EVAL=RUN/'evaluation'
METHOD_RUN=ROOT/'runs/molhands-method-pilot-20261112'
ITERATION_RUN=ROOT/'runs/molhands-method-v2-20261112'
LABEL={'astra':'Astra + PyMOL','targetdiff':'TargetDiff · 公开样本','molcraft':'MolCRAFT · 公开样本','reference':'数据参考配体'}
ORDER=list(LABEL)
def read(p):return json.loads(p.read_text()) if p.exists() else {}
def write(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def mean(xs):return statistics.mean(xs) if xs else None
def fmt(x,n=2):return f'{x:.{n}f}' if finite(x) else '—'
def image_uri(p):return 'data:image/'+('svg+xml' if p.suffix=='.svg' else 'png')+';base64,'+base64.b64encode(p.read_bytes()).decode()

def row(job):
    d=EVAL/'samples'/job['method']/job['case_id']/job['sample_id']
    c=read(d/'chemistry.json');v=read(d/'vina.json')
    return {**job,'chemical_status':c.get('status'),'chemical_valid':c.get('chemical_valid'),
            'chemical_pass':all(c.get(k) is True for k in ['chemical_valid','connected','no_radicals']) if 'chemical_valid' in c else None,
            'pb_known':bool(c.get('pb_checks')),'pb_pass':c.get('raw_pb_pass') if c.get('pb_checks') else None,
            'pb_failures':c.get('pb_failures',[]),'heavy_atoms':c.get('heavy_atoms'),'qed':c.get('qed'),
            'sa':c.get('sa_score_1_easy_10_hard'),'smiles':c.get('smiles'),
            'vina_status':v.get('status','not_run'),'vina_complete':bool(v.get('completed_utc')),
            **{k:v.get(k) for k in ['score','min','dock']}}

def macro(rows,key,median=False):
    groups=defaultdict(list)
    for x in rows:
        if finite(x.get(key)):groups[x['case_id']].append(x[key])
    by_case={c:(statistics.median(v) if median else mean(v)) for c,v in groups.items()}
    return {'value':mean(list(by_case.values())),'molecules':sum(map(len,groups.values())),'pockets':len(groups),'by_case':by_case}

def main():
    jobs=read(EVAL/'jobs.json');rows=[row(j) for j in jobs]
    method_test=read(METHOD_RUN/'comparison.json')
    method_section=integrated_section() if method_test else ''
    iteration_test=read(ITERATION_RUN/'comparison.json')
    iteration_html=iteration_section() if iteration_test else ''
    if not all(x['vina_complete'] for x in rows):
        raise SystemExit(f'Not ready: {sum(x["vina_complete"] for x in rows)}/{len(rows)} selected Vina jobs finished')
    for s in read(RUN/'submissions_frozen.json')['submissions']:
        assert hashlib.sha256((ROOT/s['candidate']).read_bytes()).hexdigest()==s['sha256']
    summary={}
    for method in ORDER:
        subset=[r for r in rows if r['method']==method]
        summary[method]={'n':len(subset),'chemical_pass':sum(r['chemical_pass'] is True for r in subset),
                         'chemical_known':sum(r['chemical_pass'] is not None for r in subset),
                         'pb_pass':sum(r['pb_pass'] is True for r in subset),'pb_known':sum(r['pb_known'] for r in subset),
                         'heavy_atoms':macro(subset,'heavy_atoms'),'qed':macro(subset,'qed'),'sa':macro(subset,'sa'),
                         'vina_statuses':dict(Counter(r['vina_status'] for r in subset)),
                         **{k:macro(subset,k) for k in ['score','min','dock']},
                         'median_within_pocket':{k:macro(subset,k,True) for k in ['score','min','dock']}}
    gaps={}
    for m in ['targetdiff','molcraft']:
        gaps[m]={}
        for key in ['score','min','dock']:
            a=summary['astra'][key]['by_case'];b=summary[m][key]['by_case'];common=sorted(set(a)&set(b));ds={c:a[c]-b[c] for c in common}
            gaps[m][key]={'mean_astra_minus_baseline':mean(list(ds.values())),'pockets':len(common),'by_case':ds}
    out={'created_utc':datetime.now(timezone.utc).isoformat(),'primary_molecules':len(rows),'primary_pockets':5,
         'aggregation':'Mean within each pocket, then equal-weight mean over pockets with an available score. Missing scores are never zero or silently imputed. Each cell reports molecule/pocket coverage.',
         'interpretation':'Small pilot of current-conversation Astra direct editing versus selected archived outputs, not an equal-budget model ranking or a full 3D-Fit run.',
         'methods':summary,'paired_gaps':gaps,'rows':rows}
    out['pb_passing_only']={m:{k:macro([r for r in rows if r['method']==m and r['pb_pass'] is True],k) for k in ['score','min','dock']} for m in ORDER}
    write(EVAL/'summary.json',out)
    keys=['method','case_id','sample_id','chemical_status','chemical_pass','pb_known','pb_pass','heavy_atoms','qed','sa','score','min','dock','vina_status','smiles','sdf']
    with (EVAL/'primary_results.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');w.writeheader();w.writerows(rows)
    all_rows=[row(j) for j in read(EVAL/'jobs_full160.json')]
    write(EVAL/'supplementary_all_outputs.json',all_rows)

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(8.5,4.3))
    colors={'astra':'#1769d1','targetdiff':'#7045a3','molcraft':'#138176','reference':'#8b949e'}
    for m in ORDER:
        values=[summary[m][k]['value'] for k in ['score','min','dock']]
        ax.plot(range(3),values,marker='o',linewidth=2.2,color=colors[m],linestyle='--' if m=='reference' else '-',label={'astra':'Astra + PyMOL','targetdiff':'TargetDiff archive','molcraft':'MolCRAFT archive','reference':'Paired reference'}[m])
    if method_test:
        ax.plot(range(3),[method_test['means'].get(k) for k in ['score','min','dock']],marker='s',linewidth=2.2,color='#dc8531',label='MolHands V1' if iteration_test else 'MolHands refinement')
    if iteration_test:
        ax.plot(range(3),[iteration_test['means'].get(k) for k in ['score','min','dock']],marker='D',linewidth=2.2,color='#c83b70',label='MolHands V2')
    ax.set_xticks(range(3),['Submitted pose\nScore','Local pose optimization\nMin','Pose search\nDock'])
    ax.set_ylabel('Vina score (kcal/mol; lower is favorable)');ax.set_title('Five-pocket pilot: submitted poses and external pose search',loc='left',fontsize=11)
    ax.grid(axis='y',alpha=.2);ax.spines[['top','right']].set_visible(False);ax.legend(fontsize=9);fig.tight_layout()
    fig.savefig(RUN/'vina_comparison.svg');fig.savefig(RUN/'vina_comparison.png',dpi=170);plt.close(fig)

    def cell(s,key):
        x=s[key]
        return f'<strong>{fmt(x["value"])}</strong><small>{x["molecules"]}/{s["n"]} 个分子 · {x["pockets"]}/5 口袋</small>'
    table=''
    for m in ORDER:
        s=summary[m];unknown=s['n']-s['pb_known']
        table+=f'<tr><td><b>{LABEL[m]}</b><small>{s["n"]} 个样本</small></td><td>{s["chemical_pass"]}/{s["chemical_known"]}</td><td>{s["pb_pass"]}/{s["pb_known"]}'+(f'<small>{unknown} 项未完成</small>' if unknown else '')+f'</td><td>{fmt(s["heavy_atoms"]["value"],1)}</td>'+''.join(f'<td>{cell(s,k)}</td>' for k in ['score','min','dock'])+'</tr>'
        if m=='astra' and method_test:
            n=len(method_test['selected']);valid=sum(x['status']=='ok' for x in method_test['selected'])
            dock_n=method_test.get('dock_coverage',{}).get('molecules',0)
            table+=f'<tr class="method-added"><td><b>MolHands · 短轮次优化</b><small>20 个候选中保留 {n} 个 · <a href="#molhands-test">测试详情 ↓</a></small></td><td>{valid}/{n}</td><td>{method_test["final_geometry_pass"]}/{n}</td><td>{fmt(method_test["means"]["heavy_atoms"],1)}</td>'+''.join(f'<td><strong>{fmt(method_test["means"][k])}</strong><small>{n}/{n} 个分子 · 5/5 口袋</small></td>' for k in ['score','min'])+f'<td><strong>{fmt(method_test["means"].get("dock"))}</strong><small>{dock_n}/{n} 个分子 · {dock_n}/5 口袋</small></td></tr>'
        if m=='astra' and iteration_test:
            n=len(iteration_test['selected'])
            table+=f'<tr class="method-v2"><td><b>MolHands V2 · 化学结构迭代</b><small>{iteration_test["recorded_candidates"]}/15 个提案 · <a href="#molhands-v2-test">测试详情 ↓</a></small></td><td>{iteration_test["chemical_pass"]}/{n}</td><td>{iteration_test["final_geometry_pass"]}/{iteration_test["final_geometry_known"]}</td><td>{fmt(iteration_test["means"]["heavy_atoms"],1)}</td>'+''.join(f'<td><strong>{fmt(iteration_test["means"].get(k))}</strong><small>{iteration_test["coverage"][k]["molecules"]}/{n} 个分子 · {iteration_test["coverage"][k]["pockets"]}/5 口袋</small></td>' for k in ['score','min','dock'])+'</tr>'
    case_table='';cards=''
    for c in read(RUN/'protocol.json')['cases']:
        cid=c['id'];a=next(r for r in rows if r['method']=='astra' and r['case_id']==cid)
        name=c['source_ligand'].split('/')[1]
        case_table+=f'<tr><td>{cid}<small>{escape(name)}</small></td><td>{fmt(a["score"])}</td><td>{fmt(a["min"])}</td><td>{fmt(a["dock"])}</td>'+''.join(f'<td>{fmt(summary[m]["dock"]["by_case"].get(cid))}</td>' for m in ['targetdiff','molcraft','reference'])+'</tr>'
        cards+=f'<article><h3>{cid}</h3><img alt="{cid} 的真实 PyMOL 提交截图" src="{image_uri(RUN/"astra"/cid/"candidate.png")}"><p>{a["heavy_atoms"]} 个重原子 · 原始几何检查通过</p><a href="astra/{cid}/candidate.sdf">下载原始三维分子 SDF</a> · <a href="astra/{cid}/actions.jsonl">编辑记录</a></article>'
    gap_text='；'.join(f'{LABEL[m].split(" ·")[0]}：{fmt(gaps[m]["dock"]["mean_astra_minus_baseline"])}（{gaps[m]["dock"]["pockets"]} 个共同口袋）' for m in ['targetdiff','molcraft'])
    astra=summary['astra'];gain=(astra['score']['value']-astra['dock']['value']) if astra['score']['value'] is not None and astra['dock']['value'] is not None else None
    statuses=Counter(r['vina_status'] for r in rows)
    body=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MolHands · Astra + PyMOL 能力试跑</title>
<style>body{{margin:0;background:#f3f6fb;color:#1d2c42;font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}}main{{max-width:1120px;margin:auto;padding:36px 24px 80px}}header{{background:linear-gradient(120deg,#14365c,#106b75);color:white;padding:32px;border-radius:20px}}h1{{font-size:30px;margin:4px 0}}h2{{font-size:23px;margin-top:38px}}h3{{margin:0 0 10px}}p{{margin:12px 0}}.tag{{font-size:13px;letter-spacing:1px;opacity:.8}}.box,article,details{{background:white;border:1px solid #dce4f0;border-radius:14px;padding:22px;margin:18px 0}}.note{{background:#fff7e4;border-left:4px solid #dda837;padding:16px 20px;border-radius:8px}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;background:white;font-size:14px}}th,td{{text-align:left;padding:14px 12px;border-bottom:1px solid #dce4f0;vertical-align:top}}th{{background:#edf2f9;white-space:nowrap}}small{{display:block;color:#6a7890;font-size:12px;line-height:1.6}}a{{color:#1764c0}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}}article{{margin:0}}article img{{width:100%;border-radius:8px}}.chart{{width:100%;max-width:920px;display:block;margin:auto}}summary{{cursor:pointer;font-weight:650}}code{{background:#eef2f7;padding:2px 5px;border-radius:4px}}li{{margin:9px 0}}.muted{{color:#64748b}}footer{{font-size:13px;color:#69798f;margin-top:34px}}@media(max-width:640px){{main{{padding:16px 12px 40px}}header{{padding:24px}}h1{{font-size:24px}}}}</style>
<main><header><div class="tag">MOLHANDS / CAPABILITY PILOT / 2026-11-12</div><h1>Astra + PyMOL，直接做三维分子设计到了哪一步？</h1><p>5 个蛋白口袋；5 个新提交；与 TargetDiff、MolCRAFT 的公开候选在相同口袋、相同评价工具下比较。</p><p>本轮使用直接观察、原子与键编辑、坐标测量，没有加入新设计的搜索或修复框架。</p></header>
<h2>这轮先得到什么结论？</h2><div class="box"><p><b>Astra 的 {astra['chemical_pass']}/5 个候选通过化学与连通检查，{astra['pb_pass']}/5 个候选通过原始 PoseBusters 检查。</b>这说明本轮能够构建基本合理的三维分子；它不等于已经设计出有效药物。</p><p>Astra 的平均原位评分是 <b>{fmt(astra['score']['value'])}</b>，外部对接搜索后为 <b>{fmt(astra['dock']['value'])}</b>，改善约 <b>{fmt(gain)} kcal/mol</b>。这部分收益来自评价阶段的外部姿势搜索。</p><p>对接后，Astra 减去专用模型的同口袋平均分差为：<b>{gap_text}</b> kcal/mol。正值表示 Astra 的分数更高、较不利。</p></div>
<div class="note">这是能力试跑，不是正式模型排名。Astra 每口袋只有 1 个样本，专用模型各 3 个；公开样本已有上游筛选。Astra 平均只有 {fmt(astra['heavy_atoms']['value'],1)} 个重原子，TargetDiff 和 MolCRAFT 分别为 {fmt(summary['targetdiff']['heavy_atoms']['value'],1)}、{fmt(summary['molcraft']['heavy_atoms']['value'],1)}，分子大小与复杂度是明显的混杂因素。</div>
<h2>以前的方法通常怎样评估？</h2><div class="scroll"><table><tr><th>要回答的问题</th><th>怎样测</th><th>这轮是否测了</th></tr><tr><td>是不是合理的分子图？</td><td>原子价态、连接关系、是否连通、是否有自由基</td><td>RDKit 与 PoseBusters</td></tr><tr><td>三维结构有没有搭坏？</td><td>键长、键角、分子内部碰撞、构象能量、与蛋白的重叠</td><td>PoseBusters，保留超时与缺失状态</td></tr><tr><td>与目标口袋的计算匹配怎样？</td><td>Vina Score：原位打分；Min：局部优化姿势；Dock：重新搜索位置、方向和可转键</td><td>三种分数分开报告</td></tr><tr><td>分子性质和生成质量怎样？</td><td>QED、合成难度代理 SA、大小、多样性、新颖性、成本</td><td>测 QED、SA 和大小；没有足够的逐口袋样本估计多样性，也没有可靠的训练集新颖性或生成费用比较</td></tr></table></div><p class="muted">这些维度沿用 <a href="https://arxiv.org/html/2303.03543v1">TargetDiff 的评价思路</a>，补充 <a href="https://github.com/maabuu/posebusters">PoseBusters 的结构检查</a>。Vina 的三个操作见<a href="https://autodock-vina.readthedocs.io/en/latest/docking_python.html">官方说明</a>。三种分数都不是实验结合亲和力。</p>
<h2>同条件重评测结果</h2><p>分数单位为 kcal/mol，越低、越负越有利。先在每个口袋内取均值，再对口袋等权平均。表中的分母明确标出实际获得的结果；缺失值不会补成 0。专用模型名称对应 <a href="https://github.com/EDAPINENUT/CBGBench">CBGBench 作者发布的候选文件</a>，并非本次重新运行了它们的生成模型。</p>
<div class="scroll"><table><tr><th>方法 / 参照</th><th>化学检查通过</th><th>原始几何通过</th><th>平均重原子数</th><th>Score 原位 ↓</th><th>Min 局部调整 ↓</th><th>Dock 重新摆放 ↓</th></tr>{table}</table></div><p class="muted">化学检查包含 RDKit 合法性、单连通和无自由基。几何通过数的分母是完成全项检查的数量；未完成项单列。参考配体是数据中的配对分子，不是性能上限。主比较的工具状态：{escape(json.dumps(dict(statuses),ensure_ascii=False))}。</p>
<div class="box"><img class="chart" src="{image_uri(RUN/'vina_comparison.svg')}" alt="原位、局部调整与重新对接的分数比较"><p><a href="vina_comparison.svg">下载图表 SVG</a> · <a href="evaluation/primary_results.csv">下载逐分子结果 CSV</a> · <a href="evaluation/summary.json">完整统计 JSON</a></p></div>
<h2>逐口袋看差距</h2><div class="scroll"><table><tr><th>口袋</th><th>Astra Score</th><th>Astra Min</th><th>Astra Dock</th><th>TargetDiff Dock</th><th>MolCRAFT Dock</th><th>参考配体 Dock</th></tr>{case_table}</table></div>
<h2>这 5 个分子确实是怎样产生的？</h2><p>从 CBGBench 的 CrossDocked 测试文件中，用固定随机种子选取 5 个不同口袋组，避开此前试跑过的两个组。只向设计过程提供蛋白口袋、已知结合位点中心和边界；中心由参考配体坐标计算，但参考配体的原子、键和坐标没有作为设计输入。</p><p>当前 Astra 会话观察 PyMOL 图像和蛋白坐标，自行选择原子、键与坐标；确定性工具执行编辑并导出 SDF。3 个设计使用相关的稠环骨架，另外 2 个使用不同骨架。观察和测距后，其中 2 个候选各进行了一次整体平移。全部提交并锁定文件哈希后，才执行评分；没有以分数反馈筛选或改造候选。</p><div class="cards">{cards}</div>
<h2>怎样理解这次差距？</h2><ul><li><b>几何合理与口袋匹配是两个问题。</b>通过几何检查，只说明没有触发这套检测的异常；仍需看目标相关评分和最终实验。</li><li><b>原位分数更接近检验直接编辑能力。</b>Dock 会替模型重新寻找姿势；它衡量的是候选分子经过外部搜索后的计算表现，不能全部归功于 Astra。</li><li><b>不能把分差换算成药效倍数。</b>这轮分子大小不同，受体经过裁剪，候选数量也不同，无法把差距完全归因于模型能力。</li><li><b>尚未测到完整的 benchmark 水平。</b>这里只有 5 个口袋，没有完成完整 3D-Fit 或其所有条件任务；也没有无口袋、错配口袋或独立 API 多次重复等对照。</li></ul>
<details><summary>样本缩减、异常文件与复现记录</summary><p>原计划每口袋、每个专用模型 10 个候选。用户要求加速后，主比较固定为文件顺序中的前 3 个，保留全部 5 个口袋。此前额外完成的结果仍保留在<a href="evaluation/supplementary_all_outputs.json">附录数据</a>中，主表不混用不同的样本数量。</p><p>Pocket2Mol 的这批原始存档中，50 个样本有 40 个出现短于 0.8 Å 的键。已经检查过原始文件，但异常来自模型还是存档处理尚未核实，因此只作诊断，不据此宣称 Astra 优于 Pocket2Mol。存档中的 docked_* 文件和已对接参考配体也没有混入原始候选的主比较。</p><p>评价使用 RDKit 2026.03.1、PoseBusters 0.6.5、Meeko 0.8.0、Vina 1.2.7。Vina 使用共同的 24 Å 盒、exhaustiveness 8、随机种子 20261112、每个任务 1 个 CPU；它的局部优化不等于对全部键长、键角做力场修复。受体制备保留已有重原子坐标；case_002 中距中心 12.1–14.7 Å 的残缺 ARG A:329 无法匹配模板，评分时统一去除其 5 个原子。所有方法在同一口袋使用同一受体。</p><p>本次设计来自当前标记为 Astra 的会话，5 个设计共享上下文，并非 5 个隔离 API 请求；没有独立 API 快照、token 或费用记录。PyMOL 提供真实渲染，RDKit 编辑适配器只写入指定的图和坐标；不存在隐藏的分子生成器。</p><p><a href="protocol.json">初始协议</a> · <a href="submissions_frozen.json">提交锁定记录</a> · <a href="baseline_manifest.json">公开样本来源</a> · <a href="evaluation/budget_amendment.json">缩减范围记录</a> · <a href="evaluation/settings.json">评分设置</a> · <a href="../../scripts/evaluate_astra_pilot.py">评价脚本</a></p></details>
<footer>独立试跑报告；不修改开题主 HTML。所有数值来自本轮本地文件重新评价，没有用论文表格替代实测值。</footer></main></html>'''
    body=body.replace('<h2>逐口袋看差距</h2>', '<p class="muted">主表的 Vina 分数只按化学合法性、连通性和无自由基筛选，没有用几何通过结果二次挑样。未通过几何检查的结构也可能得到有利的计算分数，不能直接视为有效候选。仅包含几何通过样本的补充统计见 summary.json 的 pb_passing_only 字段，各组覆盖的样本和口袋可能不同。</p><h2>逐口袋看差距</h2>')
    if method_test:
        body=body.replace('<title>MolHands · Astra + PyMOL 能力试跑</title>', '<title>MolHands · Astra + PyMOL 与方法测试</title>')
        body=body.replace('<h1>Astra + PyMOL，直接做三维分子设计到了哪一步？</h1>', '<h1>Astra + PyMOL 与 MolHands：三维分子设计测试</h1>')
        body=body.replace('5 个蛋白口袋；5 个新提交；与 TargetDiff、MolCRAFT 的公开候选在相同口袋、相同评价工具下比较。', '相同 5 个蛋白口袋：Astra 提交 5 个直接设计分子，MolHands 运行 20 个修改候选并保留 5 个；并列展示 TargetDiff、MolCRAFT 的公开样本评价。')
        body=body.replace('<p>本轮使用直接观察、原子与键编辑、坐标测量，没有加入新设计的搜索或修复框架。</p>', '<p>Astra + PyMOL 采用直接观察与编辑；MolHands 在相同起始分子上运行两分支、两轮修改。两次测试统一展示在本页。</p>')
        body=body.replace('<h2>这轮先得到什么结论？</h2>', '<h2>Astra 直接设计测试得到什么结论？</h2>')
        body=body.replace('<h2>同条件重评测结果</h2>', '<h2>统一评价工具下的测试结果</h2>')
        body=body.replace('<th>原始几何通过</th>', '<th>提交结构几何通过</th>')
        body=body.replace('主比较的工具状态：', 'Astra 直接设计与公开样本的工具状态：')
        body=body.replace('主表的 Vina 分数只按化学合法性、连通性和无自由基筛选', 'Astra 直接设计与公开样本的 Vina 分数只按化学合法性、连通性和无自由基筛选')
        body=body.replace('<h2>逐口袋看差距</h2>', '<p class="muted">MolHands 一行统计每口袋 4 个候选中选出的 1 个最终结构，Score 包含内部几何优化。Min 和 Dock 均从已锁定的最终结构出发，沿用此前的评价设置。<a href="../molhands-method-pilot-20261112/comparison.csv">MolHands 结果 CSV</a> · <a href="../molhands-method-pilot-20261112/comparison.json">MolHands 统计 JSON</a></p>'+method_section+iteration_html+'<h2>Astra 直接设计：逐口袋看差距</h2>')
        body=body.replace('</style>', '.method-added td{background:#eff7fb}.pictures{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}.pictures figure{margin:16px 0}.pictures img{width:100%;height:auto;border-radius:8px}.pictures figcaption{font-size:13px;color:#64748b}#molhands-test h3{margin:24px 0 12px}.good{color:#167666}@media(max-width:640px){.pictures{grid-template-columns:1fr}}</style>')
    if iteration_test:
        body=body.replace('MolHands · 短轮次优化', 'MolHands V1 · 短轮次优化')
        body=body.replace('<h2>MolHands 方法测试</h2>', '<h2>MolHands V1 方法测试</h2>')
        body=body.replace('MolHands 一行统计每口袋 4 个候选中选出的 1 个最终结构', 'MolHands V1 一行统计每口袋 4 个候选中选出的 1 个最终结构')
        body=body.replace('两次测试统一展示在本页。', 'V2 增加化学结构修改，并按统一局部优化后的分数选择候选；各阶段的结果统一展示在本页。')
        body=body.replace('</style>', '.method-v2 td{background:#fff3f8}#molhands-v2-test h3{margin:24px 0 12px}</style>')
    if (ROOT/'runs/sota-comparison-20261113/report.html').exists():
        body=body.replace('<footer>', '<section id="fresh-sota-report"><h2>官方权重新采样：PocketXMol 与 LDDM</h2><p><a href="../sota-comparison-20261113/report.html">查看真实模型推理、共同口袋配对比较和全部失败记录</a>。该报告与本页早期的公开候选文件重评分别记录。</p></section><footer>', 1)
    (RUN/'report.html').write_text(body)
    print(json.dumps({'report':str(RUN/'report.html'),'methods':summary,'paired_gaps':gaps},indent=2,ensure_ascii=False))

if __name__=='__main__':main()
