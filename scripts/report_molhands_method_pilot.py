#!/usr/bin/env python3
"""Report the completed single-arm MolHands refinement pilot, without new runs."""
import base64
import csv
import hashlib
from html import escape
import json
import posixpath
from pathlib import Path
import re
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/molhands-method-pilot-20261112'
OLD = ROOT / 'runs/astra-pymol-pilot-20261112'


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def uri(path):
    return 'data:image/png;base64,' + base64.b64encode(path.read_bytes()).decode()


def fmt(value, digits=2):
    return f'{value:.{digits}f}' if value is not None else '—'


def change(value):
    return f'{value:+.3f}' if value is not None else '—'


def docking_links(row):
    cid = row['case']
    if row.get('dock') is None:
        return ''
    sdf = RUN / 'final' / cid / 'dock.sdf'
    pose = 'dock.sdf' if sdf.exists() else 'dock.pdbqt'
    return f' · <a href="final/{cid}/{pose}">Dock 后的结构</a> · <a href="final/{cid}/dock.json">Dock 评价记录</a>'


def csv_file(path, rows, keys):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=keys, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def integrated_section():
    """Embed the detailed results in the Astra report with working file links."""
    html = (RUN / 'report.html').read_text()
    section = html.split('<h2>逐口袋结果</h2>', 1)[1].split('<footer>', 1)[0]
    start = '<details><summary>与此前专用模型样本的分数相比，仍有多少差距？</summary>'
    before, found, rest = section.partition(start)
    if found:
        section = before + rest.split('</details>', 1)[1]
    section = section.replace(
        '<h2>实际跑了哪些方法步骤？</h2>', '<h3>实际跑了哪些方法步骤？</h3>'
    ).replace('<h2>最终结构</h2>', '<h3>MolHands 最终结构</h3>')
    section = section.replace(
        ' · <a href="../astra-pymol-pilot-20261112/report.html">此前 Astra + PyMOL 报告</a>', ''
    )
    prefix = posixpath.relpath(RUN, OLD)
    def relocate(match):
        href = match.group(1)
        if href.startswith(('https://', 'http://', '#', 'data:')):
            return match.group(0)
        return f'href="{posixpath.normpath(posixpath.join(prefix, href))}"'
    section = re.sub(r'href="([^"]+)"', relocate, section)
    return (
        '<section id="molhands-test"><h2>MolHands 方法测试</h2>'
        '<p>沿用上述 5 个 Astra 起始分子，每个口袋跑 2 个分支、2 轮修改，'
        '共 20 个候选，最终每口袋保留 1 个。输入为相同蛋白口袋与已有分子，'
        '执行“提出空间目标 → 受约束构建 → 检查反馈 → 修改与保留”。</p>'
        '<p>MolHands 的提交包含内部几何优化；下面将它与之前的 Astra 提交分别报告，'
        '并对双方做相同的 Vina 局部优化（Min）与对接搜索（Dock）。本次只运行 MolHands，沿用已有结果作比较。</p>'
        '<h3>逐口袋结果</h3>' + section + '</section>'
    )


def main():
    run = read(RUN / 'evaluation_summary.json')
    finals = run['results']
    prior = read(OLD / 'evaluation/summary.json')
    attempts = [read(p) for p in sorted((RUN / 'candidates').glob('*/*/result.json'))]
    assert len(finals) == 5 and len(attempts) == 20
    assert all(x['status'] == 'ok' for x in finals)
    old_rows = {x['case_id']: x for x in prior['rows'] if x['method'] == 'astra'}
    for row in finals:
        selected = next(x for x in attempts if x['case'] == row['case'] and x['candidate'] == row['selected'])
        row['graph_changed'] = selected['graph_after'] != old_rows[row['case']]['smiles']
        row['geometry_pass'] = row['posebusters']['pass']
        row['prior_smiles'] = old_rows[row['case']]['smiles']
        dock_file = RUN / 'final' / row['case'] / 'dock.json'
        dock = read(dock_file) if dock_file.exists() else {}
        if dock:
            assert dock['input_sha256'] == row['submission_sha256']
        row['dock_status'] = dock.get('status', 'not_run')
        row['dock'] = dock.get('dock') if dock.get('status') == 'ok' else None
        row['prior_dock'] = old_rows[row['case']]['dock']
        row['dock_change'] = row['dock'] - row['prior_dock'] if row['dock'] is not None else None
        assert row['heavy_atoms'] == old_rows[row['case']]['heavy_atoms']
        assert row['submission_sha256'] == hashlib.sha256((RUN / 'final' / row['case'] / 'candidate.sdf').read_bytes()).hexdigest()

    means = {k: mean(x[k] for x in finals) for k in ['score', 'min', 'prior_score', 'prior_min', 'score_change', 'min_change', 'heavy_atoms']}
    dock_rows = [x for x in finals if x['dock'] is not None]
    means.update({k: mean(x[k] for x in dock_rows) if dock_rows else None for k in ['dock', 'prior_dock', 'dock_change']})
    summary = {
        'scope': 'single-arm, same-start refinement; five pockets, two branches, two rounds; no new controls',
        'interpretation': 'Descriptive comparison with previously evaluated seeds, not fresh de novo generation or full 3D-Fit results. Submitted structures already include bounded internal geometry optimization.',
        'means': means,
        'final_geometry_pass': sum(x['geometry_pass'] for x in finals),
        'prior_geometry_pass': prior['methods']['astra']['pb_pass'],
        'final_graph_changes': sum(x['graph_changed'] for x in finals),
        'min_improved_pockets': sum(x['min_change'] < 0 for x in finals),
        'dock_improved_pockets': sum(x['dock_change'] < 0 for x in dock_rows),
        'dock_coverage': {'molecules': len(dock_rows), 'pockets': len(dock_rows), 'total': len(finals)},
        'dock_statuses': {x['case']: x['dock_status'] for x in finals},
        'attempts': len(attempts),
        'fast_geometry_pass': sum(x.get('feasible', False) for x in attempts),
        'optimizer_converged': sum(x.get('optimizer_converged', False) for x in attempts),
        'selected': finals,
        'cached_specialist_context': {m: prior['methods'][m] for m in ['targetdiff', 'molcraft']},
        'artifacts_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in [RUN/'protocol.json', RUN/'round1_actions.json', RUN/'round2_actions.json', ROOT/'scripts/run_molhands_method_pilot.py', RUN/'dock_settings.json', ROOT/'scripts/dock_molhands_method_pilot.py'] if p.exists()},
    }
    write(RUN / 'comparison.json', summary)
    csv_file(RUN / 'comparison.csv', finals, ['case', 'selected', 'prior_score', 'score', 'score_change', 'prior_min', 'min', 'min_change', 'prior_dock', 'dock', 'dock_change', 'dock_status', 'geometry_pass', 'heavy_atoms', 'graph_changed', 'prior_smiles', 'smiles'])
    csv_file(RUN / 'all_candidates.csv', attempts, ['case', 'candidate', 'status', 'feasible', 'score', 'mean_goal_error', 'relaxation_penalty', 'optimizer_converged', 'iterations', 'heavy_atoms', 'graph_before', 'graph_after'])

    final_rows = ''.join(
        f'<tr><td>{x["case"]}<small>保留 {x["selected"]}</small></td>'
        f'<td>{x["prior_score"]:.2f} → <b>{x["score"]:.2f}</b></td>'
        f'<td>{x["prior_min"]:.2f} → <b>{x["min"]:.2f}</b></td>'
        f'<td class="{("good" if x["min_change"] < 0 else "muted")}">{x["min_change"]:+.3f}</td>'
        f'<td>{fmt(x["prior_dock"])} → <b>{fmt(x["dock"])}</b></td>'
        f'<td class="{("good" if x["dock_change"] is not None and x["dock_change"] < 0 else "muted")}">{change(x["dock_change"])}</td>'
        f'<td>{x["heavy_atoms"]} → {x["heavy_atoms"]}<small>{"O → N 替换" if x["graph_changed"] else "分子图不变"}</small></td>'
        f'<td>{"通过" if x["geometry_pass"] else "未通过"}</td></tr>' for x in finals
    )
    history_rows = ''.join(
        f'<tr><td>{x["case"]}</td><td>{x["candidate"]}</td><td>{x["score"]:.3f}</td>'
        f'<td>{x["mean_goal_error"]:.3f} Å</td><td>{x["relaxation_penalty"]:.2f}</td>'
        f'<td>{"通过" if x["feasible"] else "未通过"}</td></tr>' for x in attempts
    )
    context_rows = ''.join(
        f'<tr><td>{name}<small>复用此前公开样本重评结果</small></td>'
        f'<td>{prior["methods"][key]["score"]["value"]:.2f}<small>{prior["methods"][key]["score"]["molecules"]}/15 个有分数</small></td>'
        f'<td>{prior["methods"][key]["min"]["value"]:.2f}</td>'
        f'<td>{prior["methods"][key]["dock"]["value"]:.2f}</td>'
        f'<td>{prior["methods"][key]["heavy_atoms"]["value"]:.1f}</td></tr>'
        for key, name in [('targetdiff', 'TargetDiff'), ('molcraft', 'MolCRAFT')]
    )
    pictures = ''.join(
        f'<details><summary>{x["case"]} · 最终保留 {x["selected"]}</summary><div class="pictures">'
        f'<figure><img loading="lazy" src="{uri(OLD/"astra"/x["case"]/"candidate.png")}" alt="{x["case"]} 原始 Astra 分子"><figcaption>此前 Astra + PyMOL 提交</figcaption></figure>'
        f'<figure><img loading="lazy" src="{uri(RUN/"final"/x["case"]/"candidate.png")}" alt="{x["case"]} MolHands 最终分子"><figcaption>MolHands 本轮最终提交</figcaption></figure>'
        f'</div><p><a href="final/{x["case"]}/candidate.sdf">下载最终分子 SDF</a> · <a href="final/{x["case"]}/evaluation.json">查看提交结构评价</a>{docking_links(x)}</p>'
        f'<p class="muted">两幅图均为真实 PyMOL 渲染，取景方式可能不同；位置变化以 SDF 三维坐标为准。</p></details>' for x in finals
    )
    html = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>MolHands · 方法小规模实测</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f6fb;color:#1d2c42;font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}}main{{max-width:1120px;margin:auto;padding:36px 24px 70px}}header{{background:linear-gradient(120deg,#14365c,#106b75);color:white;padding:30px;border-radius:20px}}h1{{font-size:30px;line-height:1.4;margin:8px 0}}h2{{font-size:23px;margin:30px 0 14px}}p{{margin:12px 0}}.tag{{font-size:13px;opacity:.8}}.cards,.pictures{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}}article,details,.box{{background:white;border:1px solid #dce4f0;border-radius:14px;padding:20px;margin:18px 0}}article b{{font-size:29px;color:#12646b;display:block}}article p{{margin:0}}.note{{background:#fff7e4;border-left:4px solid #dda837;padding:16px 20px;border-radius:8px;margin:20px 0}}.scroll{{overflow:auto;border:1px solid #dce4f0;border-radius:12px}}table{{width:100%;border-collapse:collapse;background:white;font-size:14px}}th,td{{text-align:left;padding:12px;border-bottom:1px solid #dce4f0;vertical-align:top}}th{{background:#edf2f9;white-space:nowrap}}tr:last-child td{{border-bottom:0}}small{{display:block;color:#6a7890;font-size:12px;line-height:1.6}}a{{color:#1764c0}}summary{{cursor:pointer;font-weight:650}}.muted{{color:#64748b}}.good{{color:#167666}}figure{{margin:16px 0}}img{{width:100%;height:auto;border-radius:8px}}figcaption{{font-size:13px;color:#64748b}}li{{margin:8px 0}}code{{background:#eef2f7;padding:2px 5px;border-radius:4px}}footer{{font-size:13px;color:#69798f;margin-top:30px}}@media(max-width:680px){{main{{padding:16px 12px 40px}}header{{padding:22px}}h1{{font-size:25px}}.cards,.pictures{{grid-template-columns:1fr}}article{{margin:6px 0}}}}
</style></head><body><main>
<header><span class="tag">2026-11-12 · 已完成 · 5 个口袋 / 20 个候选 / 5 个最终结构</span><h1>MolHands 方法：一次小规模实测</h1><p>沿用此前 Astra 的分子，实际运行“提出空间目标 → 受约束构建 → 检查反馈 → 修改与保留”。本轮只运行 MolHands，未新增对照组。</p></header>

<h2>逐口袋结果</h2>
<p>Score：给提交时的摆放直接打分；Min：统一调用 Vina 做局部调整后再评分；Dock：从提交结构重新搜索位置、方向和可转键，取最佳对接姿势的评分。以下均为 kcal/mol，越负越好。<a href="https://autodock-vina.readthedocs.io/en/latest/docking_python.html">评分定义</a></p>
<div class="scroll"><table><thead><tr><th>口袋 / 保留候选</th><th>Score · 之前 → 本轮 ↓</th><th>Min · 之前 → 本轮 ↓</th><th>Min 变化</th><th>Dock · 之前 → 本轮 ↓</th><th>Dock 变化</th><th>重原子数 / 化学修改</th><th>完整几何检查</th></tr></thead><tbody>{final_rows}</tbody></table></div>
<p>全部 20 个中间候选通过了快速几何检查；选出的 5 个最终结构全部通过完整 PoseBusters 检查。之前的 5 个起始分子也全部通过，因此本次没有观察到几何通过率提升。快速检查不含耗时的能量比检查，最终检查包含该项。</p>
<p><a href="comparison.csv">下载逐口袋 CSV</a> · <a href="all_candidates.csv">全部 20 个候选 CSV</a> · <a href="comparison.json">完整对比 JSON</a> · <a href="../astra-pymol-pilot-20261112/report.html">此前 Astra + PyMOL 报告</a></p>

<h2>实际跑了哪些方法步骤？</h2>
<ol>
<li><strong>观察与提案：</strong>当前 Astra 会话读取口袋、原子坐标与 PyMOL 图，分别提出两个分支。提案明确指定原子替换、配体原子与蛋白原子之间的目标距离。每个分子保持原有重原子数。</li>
<li><strong>受约束的几何执行：</strong>工具平衡分子内部能量、与蛋白的排斥、模型指定的距离目标，以及偏离当前结构的代价。先做有限的整体平移，再调整坐标；每轮各坐标轴最多移动 1.5 Å，相对最初结构最多 3 Å。</li>
<li><strong>反馈与修订：</strong>第一轮实际获得几何检查、原位评分、目标误差和局部松弛诊断，再由当前模型制定第二轮动作。例如，case_001 / case_002 的 B 分支撤回不利的 C → N 替换；case_004 修改接触目标以减少冲突。</li>
<li><strong>存档与选择：</strong>每个口袋保存两分支 × 两轮的全部 4 个候选，并保留起始结构用于回退。在可行候选中保留评分、局部松弛代价、目标误差的非支配集合，再优先选择原位评分更低且通过完整几何检查的候选。case_001 / case_003 保留第一轮结果，其他口袋保留第二轮结果。</li>
<li><strong>统一最终评价：</strong>5 个最终结构重新计算 Score，并各做一次 Vina Min。随后补充 Dock：保持最终分子不变，从提交结构重新进行对接搜索，使用与此前相同的受体、24 Å 评分盒、随机种子 20261112、exhaustiveness 8、5 个候选姿势、每个任务 1 个 CPU。Dock 仅用于最终评价，未反馈给设计过程。已获得 {len(dock_rows)}/5 个 Dock 分数。</li>
</ol>
<details><summary>计算边界与完整记录</summary>
<p>执行器采用 MMFF94 内部能量 + 50 × 碰撞惩罚 + 8 × 距离目标误差平方 + 0.05 × 坐标偏移平方；碰撞阈值为双方范德华半径之和的 0.9 倍。刚体平移最多 40 步，坐标优化最多 100 步。全部 20 次坐标优化都达到迭代上限而未满足收敛标准，报告的是有限预算下的输出。</p>
<p>空间目标是模型提出、可以修改的假设，不是数据集提供的真值约束；仅满足距离不能证明形成了氢键。局部松弛代价是同一分子在真空中做有限 MMFF 优化前后的能量差，只作为诊断，不是严格的构象应变或不同分子之间的能量排名。</p>
<p>本次属于开发过程中的试跑：当前会话已经看到之前的结果，没有隔离的模型 API 请求，也没有独立的 token / 费用计量。工具执行的是当前模型明确提出的动作；没有专用学习型分子生成器、活性配体检索或参考配体坐标输入。任务仍包含已知口袋中心条件。完整几何检查针对提交结构，Min 和 Dock 后的姿势未再做完整 PoseBusters 检查。</p>
<p>用户要求不增加对照，因此不能把收益分别归因于空间目标、几何工具、额外搜索或评分反馈。本轮没有测试从零构建、固定片段生长、锚点或药效团条件。评分被用于候选选择，最终评分改善也不代表在未使用的评价标准上同样改善。</p>
<p><a href="protocol.json">运行设置</a> · <a href="dock_settings.json">补充 Dock 设置与输入锁定</a> · <a href="round1_actions.json">第一轮模型动作</a> · <a href="round2_actions.json">第二轮模型动作</a> · <a href="round1_feedback.json">第一轮反馈</a> · <a href="round2_feedback.json">第二轮反馈</a> · <a href="../../scripts/run_molhands_method_pilot.py">执行脚本</a> · <a href="../../scripts/dock_molhands_method_pilot.py">Dock 评价脚本</a></p>
</details>

<details><summary>与此前专用模型样本的分数相比，仍有多少差距？</summary>
<div class="scroll"><table><thead><tr><th>来源</th><th>Score ↓</th><th>Min ↓</th><th>Dock ↓</th><th>平均重原子数</th></tr></thead><tbody>
<tr><td>本轮 MolHands<small>每口袋 4 个候选中保留 1 个</small></td><td>{means['score']:.2f}</td><td>{means['min']:.2f}</td><td>{fmt(means['dock'])}<small>{len(dock_rows)}/5 个分子</small></td><td>{means['heavy_atoms']:.1f}</td></tr>{context_rows}</tbody></table></div>
<p>本轮 Min 平均仍比 TargetDiff 高 {means['min'] - prior['methods']['targetdiff']['min']['value']:.2f}，比 MolCRAFT 高 {means['min'] - prior['methods']['molcraft']['min']['value']:.2f}。这些值只提供粗略背景：专用模型采用此前选定的公开存档，每口袋 3 个，分子更大，部分样本缺少有效分数；不是本次重新运行。双方任务起点、候选选择和计算预算不同，不能据此形成正式方法排名。</p>
<p>专用模型统计沿用此前规则：先对每个口袋中有分数的样本求平均，再对 5 个口袋等权平均。分数未按 PoseBusters 通过结果二次筛选。公开样本来源和制备异常见<a href="../astra-pymol-pilot-20261112/report.html">此前完整报告</a>。</p>
</details>

<details><summary>查看全部 20 个候选，包含未保留的分支</summary><div class="scroll"><table><thead><tr><th>口袋</th><th>候选</th><th>中间 Score ↓</th><th>平均目标距离误差</th><th>局部松弛代价</th><th>快速几何</th></tr></thead><tbody>{history_rows}</tbody></table></div><p class="muted">中间 Score 在保存 SDF 前计算；最终提交从保存后的 SDF 重新读取并评价，坐标小数精度可造成约 0.001 的差异。目标条件在两轮之间可能改变，目标误差不能作为独立的统一性能指标。</p></details>

<h2>最终结构</h2>{pictures}
<footer>结果来自本地实际执行记录。完整 PoseBusters 使用 dock 配置及能量检查；Vina 1.2.7、RDKit 2026.03.1、PoseBusters 0.6.5。开题 HTML 未在本轮改动。</footer>
</main></body></html>'''
    (RUN / 'report.html').write_text(html)
    print(json.dumps({'report': str(RUN / 'report.html'), 'means': means, 'final_geometry_pass': summary['final_geometry_pass'], 'graph_changes': summary['final_graph_changes']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
