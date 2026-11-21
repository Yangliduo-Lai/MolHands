#!/usr/bin/env python3
"""Summarize recorded V2 experiments and embed them in the existing pilot report."""
import base64
from collections import Counter
import csv
import hashlib
from html import escape
import json
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/molhands-method-v2-20261112'
V1 = ROOT / 'runs/molhands-method-pilot-20261112'
PREFIX = '../molhands-method-v2-20261112'


def read(path):
    return json.loads(path.read_text())


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def fmt(value, digits=2):
    return f'{value:.{digits}f}' if finite(value) else '—'


def delta(value):
    return f'{value:+.3f}' if finite(value) else '—'


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def write_csv(path, rows, fields):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def summarize():
    source = RUN / 'summary.json'
    if not source.exists():
        raise SystemExit('V2 summary.json is not available; no results were generated.')
    run = read(source)
    rows = [dict(row) for row in run['results']]
    candidates = run.get('candidates', [])
    assert len(rows) == 5 and len({row['case'] for row in rows}) == 5
    for row in rows:
        folder = RUN / 'final' / row['case']
        if row.get('submission_sha256'):
            assert hashlib.sha256((folder / 'candidate.sdf').read_bytes()).hexdigest() == row['submission_sha256']
        dock_path = folder / 'dock.json'
        dock = read(dock_path) if dock_path.exists() else {}
        if dock.get('input_sha256') and row.get('submission_sha256'):
            assert dock['input_sha256'] == row['submission_sha256']
        if dock:
            row['dock_status'] = dock.get('status', 'unknown')
            row['dock'] = dock.get('dock') if row['dock_status'] == 'ok' else None
        else:
            row['dock_status'] = 'ok' if finite(row.get('dock')) else 'not_run'
        row['geometry_pass'] = row.get('posebusters', {}).get('pass')
        row['fallback_to_v1'] = bool(row.get('fallback_to_v1')) or row.get('selected') in {'rollback_v1', 'fallback_v1', 'rollback', 'v1'}
        for key in ['score', 'min', 'dock']:
            row[key + '_change'] = row[key] - row['prior_' + key] if finite(row.get(key)) and finite(row.get('prior_' + key)) else None
    keys = ['score', 'min', 'dock', 'heavy_atoms', 'qed', 'sa']
    means = {key: mean([row[key] for row in rows if finite(row.get(key))]) if any(finite(row.get(key)) for row in rows) else None for key in keys}
    coverage = {key: {'molecules': sum(finite(row.get(key)) for row in rows), 'pockets': sum(finite(row.get(key)) for row in rows), 'total': len(rows)} for key in keys}
    for key in ['score', 'min', 'dock']:
        paired = [row for row in rows if finite(row.get(key + '_change'))]
        means['prior_' + key] = mean(row['prior_' + key] for row in paired) if paired else None
        means[key + '_change'] = mean(row[key + '_change'] for row in paired) if paired else None
    summary = {
        'scope': 'Five-pocket development iteration: 15 predeclared proposals, fixed heavy-atom counts, same V1 starting molecules; no new control arms.',
        'prior_definition': 'prior_* refers to the V1 final submissions, not the original direct Astra submissions.',
        'source_summary_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'protocol': run.get('protocol', {}), 'means': means, 'coverage': coverage,
        'selected': rows, 'planned_candidates': 15, 'recorded_candidates': len(candidates),
        'candidate_statuses': dict(Counter(row.get('status', 'unknown') for row in candidates)),
        'constructed_candidates': sum(row.get('status') == 'ok' for row in candidates),
        'feasible_candidates': sum(row.get('feasible') is True for row in candidates),
        'unique_candidate_graphs_per_case': {row['case']: len({c['smiles'] for c in candidates if c.get('case') == row['case'] and c.get('smiles')}) for row in rows},
        'final_geometry_pass': sum(row['geometry_pass'] is True for row in rows),
        'final_geometry_known': sum(isinstance(row['geometry_pass'], bool) for row in rows),
        'chemical_pass': sum(row.get('status') == 'ok' for row in rows),
        'fallback_count': sum(row['fallback_to_v1'] for row in rows),
        'final_graph_changes': sum(row.get('graph_changed') is True for row in rows),
        'min_improved_pockets': sum(finite(row['min_change']) and row['min_change'] < 0 for row in rows),
        'dock_improved_pockets': sum(finite(row['dock_change']) and row['dock_change'] < 0 for row in rows),
    }
    write_json(RUN / 'comparison.json', summary)
    write_csv(RUN / 'comparison.csv', rows, ['case', 'status', 'selected', 'fallback_to_v1', 'graph_changed', 'prior_score', 'score', 'score_change', 'prior_min', 'min', 'min_change', 'prior_dock', 'dock', 'dock_change', 'dock_status', 'geometry_pass', 'heavy_atoms', 'qed', 'sa', 'prior_smiles', 'smiles'])
    write_csv(RUN / 'all_candidates.csv', candidates, ['case', 'candidate', 'status', 'feasible', 'score', 'min', 'qed', 'sa', 'relaxation_penalty', 'smiles', 'error'])
    return summary


def iteration_section():
    """Return an HTML fragment whose relative links target the Astra report folder."""
    path = RUN / 'comparison.json'
    if not path.exists():
        return ''
    summary = read(path)
    rows = summary['selected']
    v1 = read(V1 / 'comparison.json')
    means = summary['means']
    if finite(means.get('dock_change')) and means['dock_change'] > 0:
        outcome = (
            f'<p><strong>本轮 V2 没有改善 Dock。</strong>虽然平均 Min 从 {fmt(means["prior_min"])} 改善到 {fmt(means["min"])}，'
            f'Dock 却从 {fmt(means["prior_dock"])} 变为 {fmt(means["dock"])}，平均变差 {fmt(means["dock_change"])} kcal/mol。'
            '这说明本轮按局部优化分数选出的化学修改，没有转化为统一对接搜索后的收益；不能把 Min 提升直接当成方法成功。</p>'
        )
    else:
        outcome = ''
    pose_diagnostic = ''
    diagnostic_path = RUN / 'pose_shift_diagnostic.json'
    if diagnostic_path.exists():
        diagnostic = read(diagnostic_path)
        rmsds = [row['v2_submitted_to_dock_rmsd_A'] for row in diagnostic['rows'] if finite(row.get('v2_submitted_to_dock_rmsd_A'))]
        if rmsds:
            pose_diagnostic = (
                f'<p>补充检查发现，{len(rmsds)} 个 V2 最终提交与各自 Dock 搜索所得姿势之间的重原子 RMSD 为 '
                f'<b>{fmt(min(rmsds))}–{fmt(max(rmsds))} Å</b>。计算固定蛋白坐标系，校正分子图对称性，但没有对两种姿势做空间对齐；'
                '因此这里记录的是提交姿势与计算搜索姿势的差异。Dock 姿势不是实验真值，这个 RMSD 也不是相对晶体配体的误差。'
                f'这一观察提示，初始放置和朝向值得优先检验。<a href="{PREFIX}/pose_shift_diagnostic.json">逐口袋姿势差异数据</a></p>'
            )
    candidates = read(RUN / 'summary.json').get('candidates', [])
    table = ''
    pictures = ''
    for row in rows:
        cid = row['case']
        decision = '回退 V1' if row['fallback_to_v1'] else '采用新提案'
        table += (
            f'<tr><td>{escape(cid)}<small>{escape(str(row.get("selected", "—")))} · {decision}</small></td>'
            f'<td>{fmt(row.get("prior_score"))} → <b>{fmt(row.get("score"))}</b></td>'
            f'<td>{fmt(row.get("prior_min"))} → <b>{fmt(row.get("min"))}</b><small>变化 {delta(row.get("min_change"))}</small></td>'
            f'<td>{fmt(row.get("prior_dock"))} → <b>{fmt(row.get("dock"))}</b><small>变化 {delta(row.get("dock_change"))}</small></td>'
            f'<td>{"改变" if row.get("graph_changed") else "保留"}<small>{fmt(row.get("heavy_atoms"), 0)} 个重原子</small></td>'
            f'<td>{fmt(row.get("qed"))} / {fmt(row.get("sa"))}</td>'
            f'<td>{"通过" if row.get("geometry_pass") is True else "未通过" if row.get("geometry_pass") is False else "未完成"}</td></tr>'
        )
        image_path = RUN / 'final' / cid / 'candidate.png'
        if image_path.exists():
            image = 'data:image/png;base64,' + base64.b64encode(image_path.read_bytes()).decode()
            dock_link = f' · <a href="{PREFIX}/final/{cid}/dock.sdf">Dock 后的结构</a>' if (image_path.parent / 'dock.sdf').exists() else ''
            pictures += f'<details><summary>{escape(cid)} · {decision}</summary><div class="pictures"><figure><img loading="lazy" src="{image}" alt="{escape(cid)} 的 V2 最终提交"><figcaption>V2 最终提交 · {escape(str(row.get("selected", "")))}</figcaption></figure></div><p><a href="{PREFIX}/final/{cid}/candidate.sdf">提交结构 SDF</a>{dock_link}</p></details>'
    all_rows = ''.join(
        f'<tr><td>{escape(str(row.get("case", "")))}</td><td>{escape(str(row.get("candidate", "")))}</td><td>{escape(str(row.get("status", "unknown")))}<small>{escape(str(row.get("error", "")))}</small></td><td>{fmt(row.get("score"))}</td><td>{fmt(row.get("min"))}</td><td>{fmt(row.get("qed"))} / {fmt(row.get("sa"))}</td><td>{fmt(row.get("relaxation_penalty"))}</td><td>{"通过" if row.get("feasible") is True else "未通过"}</td></tr>' for row in candidates
    )
    return f'''<section id="molhands-v2-test"><h2>MolHands V2：扩大化学修改范围</h2>
<p>V1 最终有 {v1['final_graph_changes']}/5 个分子改变了化学连接结构。其平均 Score 从 {fmt(v1['means']['prior_score'])} 到 {fmt(v1['means']['score'])}，而 Dock 从 {fmt(v1['means']['prior_dock'])} 到 {fmt(v1['means']['dock'])}，表明这次局部摆放的收益在统一对接搜索后基本消失。V2 因此增加了完整基团搬位与连接关系修改，并改变候选选择方式。</p>
<div class="scroll"><table><tr><th>要改的环节</th><th>V2 本轮怎样做</th></tr><tr><td>化学提案</td><td>每个口袋预先固定 3 个提案，移动完整取代基、改变连接位点或调整元素；保持每个分子的重原子数。共 15 个提案，全部尝试都计入记录。</td></tr><tr><td>三维执行</td><td>复用 V1 的 100 步几何执行预算。搬位片段以提案后的坐标为局部修复起点；保留核心继续受原始 Astra 坐标各轴 ±3 Å 的限制。按新提案更新接触目标。</td></tr><tr><td>候选选择</td><td>先检查几何与性质，再按 Vina Min 选择。要求 Min 比 V1 改善至少 0.2 kcal/mol、QED ≥ max(0.4, V1−0.1)、SA ≤ 4、局部松弛代价 ≤ 10；不满足则回退 V1。</td></tr><tr><td>最终评价</td><td>最终候选锁定后再做 Dock，沿用此前设置；Dock 分数不参与本轮候选选择。</td></tr></table></div>
<h3>V1 → V2 的逐口袋结果</h3>
<p>已记录 {summary['recorded_candidates']}/15 个提案，成功构建 {summary['constructed_candidates']} 个候选，对应逐口袋去重后的 {sum(summary['unique_candidate_graphs_per_case'].values())} 个新分子图；{summary['feasible_candidates']} 个通过快速质量门槛。case_005/c 因对称位点搬位后仍为相同分子图而被拒绝，计入失败，没有补跑替代提案。最终保留 {summary['final_graph_changes']}/5 个改变分子图的结构，回退 V1 {summary['fallback_count']}/5 个。Dock 已获得 {summary['coverage']['dock']['molecules']}/5 个分数。评分单位均为 kcal/mol，越低越好。</p>
<div class="scroll"><table><thead><tr><th>口袋 / 选择</th><th>Score ↓</th><th>Min ↓</th><th>Dock ↓</th><th>分子图 / 大小</th><th>QED / SA</th><th>提交结构几何</th></tr></thead><tbody>{table}</tbody></table></div>
<p>平均 Score：{fmt(means['prior_score'])} → {fmt(means['score'])}；Min：{fmt(means['prior_min'])} → {fmt(means['min'])}；Dock：{fmt(means['prior_dock'])} → {fmt(means['dock'])}。Min 和 Dock 分别有 {summary['min_improved_pockets']}/5、{summary['dock_improved_pockets']}/{summary['coverage']['dock']['molecules']} 个口袋改善。缺失分数不补零；均值仅覆盖同列有结果的口袋。</p>
{outcome}
{pose_diagnostic}
<p>根据现有结果，下一版拟优先让 LLM 提出 <b>2–4 个不同的放置与朝向假设</b>，由工具为每个化学图维护多个可行姿势，再迭代化学修改并做共同评价，扩大目前围绕首次摆放各轴 ±3 Å 局部修补的搜索范围。这是尚待验证的改法。需要分别记录化学图修改与姿势搜索的表现，联合选择分子图和姿势；Min 只反映局部调整后的表现，不宜作为设计质量的唯一选择依据。一旦 Dock 参与设计或筛选，它就应明确标为搜索目标，后续还需不同评分方法与新口袋上的验证，不能把同一个分数的提升宣称为独立验证效果。</p>
<p><a href="{PREFIX}/comparison.csv">V2 逐口袋 CSV</a> · <a href="{PREFIX}/comparison.json">V2 统计 JSON</a> · <a href="{PREFIX}/all_candidates.csv">全部候选 CSV</a> · <a href="{PREFIX}/actions.json">预先固定的提案</a> · <a href="{PREFIX}/summary.json">原始执行结果与协议</a></p>
<details><summary>这轮结果能回答什么？</summary><p>这是在已看过结果的同一批 5 个口袋上进行的开发迭代，比较的是 V2 整体流程。动作空间和选择规则同时变化，无法单独归因给某个组件。Min 已参与选择，其改善属于优化目标上的收益；Dock 未参与选择，但两者仍使用 Vina 评分函数，不能当作实测结合能力。</p><p>保留每个分子的重原子数有助于减少大小混杂；几何检查针对最终提交结构。QED 是类药性代理分数，SA 是合成难度代理分数，局部松弛代价是有限 MMFF 优化前后的能量差，这些门槛不等于实验可行性。完整的从头设计、其他 3D-Fit 条件任务和独立测试口袋仍未覆盖。</p></details>
<details><summary>查看全部 V2 提案，包括失败和未采用的候选</summary><div class="scroll"><table><thead><tr><th>口袋</th><th>候选</th><th>状态</th><th>Score ↓</th><th>Min ↓</th><th>QED / SA</th><th>局部松弛代价</th><th>快速质量门槛</th></tr></thead><tbody>{all_rows}</tbody></table></div><p>质量门槛通过后，还需满足 Min 至少改善 0.2 kcal/mol 和最终完整几何检查，才能替换 V1 结果。</p></details>
<h3>V2 最终结构</h3>{pictures}</section>'''


if __name__ == '__main__':
    result = summarize()
    print(json.dumps({'comparison': str(RUN / 'comparison.json'), 'means': result['means'], 'fallback_count': result['fallback_count'], 'graph_changes': result['final_graph_changes']}, ensure_ascii=False, indent=2))
