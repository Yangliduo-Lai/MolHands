#!/usr/bin/env python3
"""Read frozen/pending pilot records and write a separate, explicit comparison.

No generation, evaluation, source mutation, or archived specialist samples.
Final submission slots and the refinement methods' internal proposals retain
separate denominators. Unfinished evaluations remain unknown, never failures.
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
from html import escape
import json
import math
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
METRICS = ('score', 'min', 'dock')
METHODS = {
    'astra': ('Astra + PyMOL', '通用模型新生成', 'runs/astra-pymol-pilot-20261112/evaluation/primary_results.csv'),
    'v1': ('MolHands V1', '给定 Astra 配体后优化', 'runs/molhands-method-pilot-20261112/comparison.json'),
    'v2': ('MolHands V2', '给定 V1 配体后优化', 'runs/molhands-method-v2-20261112/comparison.json'),
    'lddm': ('LDDM', '官方权重真实新推理', 'runs/sota-fresh-20261113/actual_fresh_results.json'),
    'pocketxmol': ('PocketXMol', '官方权重真实新推理', 'runs/pocketxmol-pilot-20261113/actual_fresh_results.json'),
}
FINAL_EVALUATED = {'evaluated', 'completed', 'ok', 'evaluation_complete'}
CHEMICAL_TERMINAL_FAILURES = {'chemical_serialization_failed', 'molecule_construction_failed', 'ineligible_chemical_structure'}
STATES = {
    'evaluated': '已评价', 'ok': '已完成', 'completed': '已完成',
    'sampling': '生成中', 'sampling_failed': '生成失败',
    'sampled_pending_common_evaluation': '已生成，待评价',
    'preparing': '准备输入中',
    'reconstruction_failed_pending_common_evaluation': '重构失败，等待共同评价确认',
    'chemical_serialization_failed': '化学导出失败',
    'molecule_construction_failed': '分子构建失败',
    'not_started': '尚无运行记录', 'not_recorded': '尚无该名额记录',
    'completed_fresh_pilot': '新采样与评价完成',
    'completed_fresh_pilot_with_one_failed_submission': '新采样与评价完成，含 1 次导出失败',
    'sampling_complete_pending_common_evaluation': '采样完成，评价尚未齐备',
    'error': '执行错误',
}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def boolean(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in {'true', 'false'}:
        return value.lower() == 'true'
    return None


def avg(values):
    values = [x for x in values if finite(x)]
    return statistics.mean(values) if values else None


def fmt(value, places=2):
    return f'{value:.{places}f}' if finite(value) else '—'


def read_json(path, warnings):
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        warnings.append(f'{path}: 读取时文件尚未完整，保留缺失（{exc.__class__.__name__}）')
        return {}


def chemical_checks(checks):
    values = [boolean(checks.get(k)) for k in ('sanitization', 'all_atoms_connected', 'no_radicals')]
    if any(v is False for v in values):
        return False
    return True if all(v is True for v in values) else None


def fresh_row(record):
    """Do not promote pending/default values into completed evaluation results."""
    state = str(record.get('status', 'unknown'))
    evaluated = state in FINAL_EVALUATED
    chemistry_ready = evaluated and record.get('chemistry_status', 'ok') == 'ok'
    chemical = boolean(record.get('chemical_pass')) if chemistry_ready else None
    if state in CHEMICAL_TERMINAL_FAILURES and record.get('chemical_pass') is False:
        chemical = False
    pb = boolean(record.get('pb_pass')) if chemistry_ready else None
    return {
        'case': record.get('case', record.get('case_id', 'unknown')),
        'status': state, 'chemical_pass': chemical, 'pb_pass': pb,
        **{k: number(record.get(k)) if evaluated else None for k in METRICS},
        'heavy_atoms': number(record.get('heavy_atoms')),
        'sampling_seconds': number(record.get('sampling_seconds')),
        'forward_passes': number(record.get('forward_passes')),
        'effective_sampling_steps': number(record.get('effective_sampling_steps')),
        'rounds': number(record.get('rounds')),
        'total_case_seconds': number(record.get('total_case_seconds')),
        'official_reconstruction': record.get('official_reconstruction'),
        'error': record.get('failure_reason', record.get('error')),
        'sdf': record.get('sdf'), 'seed': record.get('seed'),
        'evaluation_ready': evaluated,
        'chemistry_status': record.get('chemistry_status'),
        'vina_status': record.get('vina_status'),
    }


def counts(rows, key, denominator):
    passed = sum(r.get(key) is True for r in rows)
    failed = sum(r.get(key) is False for r in rows)
    return {'passed': passed, 'failed': failed, 'known': passed + failed,
            'missing_or_pending': denominator - passed - failed, 'total_slots': denominator}


def macro(rows, key, cases=None):
    groups = defaultdict(list)
    for row in rows:
        if finite(row.get(key)) and (cases is None or row['case'] in cases):
            groups[row['case']].append(row[key])
    by_case = {case: avg(values) for case, values in sorted(groups.items())}
    return {'mean': avg(list(by_case.values())), 'pocket_coverage': len(by_case),
            'record_coverage': sum(map(len, groups.values())), 'by_case': by_case}


def summarize(rows, slots):
    return {
        'slots': slots, 'recorded_attempts': len(rows),
        'unrecorded_slots': max(0, slots - len(rows)),
        'statuses': dict(Counter(r['status'] for r in rows)),
        'chemical': counts(rows, 'chemical_pass', slots),
        'posebusters': counts(rows, 'pb_pass', slots),
        'metrics': {k: macro(rows, k) for k in (*METRICS, 'heavy_atoms')},
    }


def load_methods(root, warnings):
    protocol = read_json(root / 'runs/astra-pymol-pilot-20261112/protocol.json', warnings)
    cases = [c['id'] for c in protocol.get('cases', [])] or [f'case_{i:03d}' for i in range(1, 6)]
    result = {}
    for key, (label, task, source) in METHODS.items():
        path = root / source
        raw = {} if key == 'astra' else read_json(path, warnings)
        rows = []
        proposals = []
        planned_proposals = None
        if key == 'astra' and path.exists():
            with path.open(newline='') as stream:
                for record in csv.DictReader(stream):
                    if record.get('method') != 'astra':
                        continue  # Deliberately exclude all archived specialist/reference rows.
                    rows.append({'case': record['case_id'], 'status': record.get('vina_status', 'unknown'),
                                 'chemical_pass': boolean(record.get('chemical_pass')),
                                 'pb_pass': boolean(record.get('pb_pass')) if boolean(record.get('pb_known')) else None,
                                 **{k: number(record.get(k)) for k in (*METRICS, 'heavy_atoms')},
                                 'sampling_seconds': None, 'sdf': record.get('sdf')})
        elif key in {'v1', 'v2'}:
            for record in raw.get('selected', []):
                pb = record.get('posebusters', {})
                rows.append({'case': record['case'], 'status': record.get('status', 'unknown'),
                             'chemical_pass': chemical_checks(pb.get('checks', {})),
                             'pb_pass': boolean(pb.get('pass')) if pb.get('checks') else None,
                             **{k: number(record.get(k)) for k in (*METRICS, 'heavy_atoms')},
                             'sampling_seconds': None, 'selected': record.get('selected'),
                             'sdf': str(path.parent.relative_to(root) / 'final' / record['case'] / 'candidate.sdf')})
            planned_proposals = raw.get('attempts') if key == 'v1' else raw.get('planned_candidates')
            for candidate_file in sorted(path.parent.glob('candidates/*/*/result.json')):
                record = read_json(candidate_file, warnings)
                if not record:
                    continue
                fast = record.get('fast_geometry', {})
                full = record.get('posebusters', {})
                proposals.append({'case': record.get('case', candidate_file.parent.parent.name),
                                  'candidate': record.get('candidate', candidate_file.parent.name),
                                  'status': record.get('status', 'unknown'),
                                  'chemical_pass': chemical_checks(fast.get('checks', {})),
                                  'pb_pass': boolean(full.get('pass')) if full.get('checks') else None,
                                  'fast_geometry_pass': boolean(fast.get('pass')),
                                  'sampling_seconds': number(record.get('elapsed_seconds')),
                                  'heavy_atoms': number(record.get('heavy_atoms')),
                                  'error': record.get('error')})
        elif key in {'lddm', 'pocketxmol'}:
            rows = [fresh_row(r) for r in raw.get('records', [])]
        slots = max(len(cases), len(rows), int(raw.get('planned_sample_slots', 0) or 0),
                    int(raw.get('sample_attempts', 0) or 0))
        summary = summarize(rows, slots)
        timerows = proposals if key in {'v1', 'v2'} else rows
        times = [r['sampling_seconds'] for r in timerows if finite(r.get('sampling_seconds'))]
        timing = {'sum_seconds': sum(times) if times else None, 'mean_seconds': avg(times),
                  'record_coverage': len(times),
                  'denominator': max(len(proposals), planned_proposals or 0) if proposals else slots,
                  'scope': '修改执行器时间（不含 LLM 思考及完整终评）' if proposals else '模型采样时间（不含共同终评）',
                  'directly_comparable': False}
        if key == 'astra':
            timing['scope'] = '未记录隔离的模型设计耗时/费用'
        proposal_summary = None
        if planned_proposals is not None or proposals:
            n = max(planned_proposals or 0, len(proposals))
            proposal_summary = {**summarize(proposals, n),
                                'fast_geometry': counts(proposals, 'fast_geometry_pass', n), 'rows': proposals}
        result[key] = {'label': label, 'task': task, 'source': source,
                       'source_exists': path.exists(),
                       'source_sha256': hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None,
                       'state': raw.get('status', 'completed' if rows else 'not_started'),
                       'summary': summary, 'timing': timing, 'rows': rows,
                       'internal_proposals': proposal_summary,
                       'runtime': {k: raw.get(k) for k in ['method', 'device', 'hardware', 'torch_threads', 'checkpoint', 'checkpoint_sha256',
                           'official_commit', 'checkpoint_loaded', 'forward_passes', 'requested_n_steps',
                           'effective_sampling_steps', 'notes', 'started_at', 'completed_at']},
                       'step_counts_from_records': sorted({r['effective_sampling_steps'] for r in rows if finite(r.get('effective_sampling_steps'))}),
                       'round_counts_from_records': {r['case']: r['rounds'] for r in rows if finite(r.get('rounds'))},
                       'forward_counts_from_records': {r['case']: r['forward_passes'] for r in rows if finite(r.get('forward_passes'))}}
    return result, cases


def paired_group(methods, keys):
    """One common case set with all three scores; no partial-score imputation."""
    available = []
    for key in keys:
        available.append({r['case'] for r in methods[key]['rows'] if all(finite(r.get(k)) for k in METRICS)})
    cases = sorted(set.intersection(*available)) if available else []
    table = {key: {metric: macro(methods[key]['rows'], metric, cases) for metric in (*METRICS, 'heavy_atoms')} for key in keys}
    gaps = {}
    if 'astra' in keys:
        for key in keys:
            if key == 'astra':
                continue
            gaps[key] = {}
            for metric in METRICS:
                a, b = table['astra'][metric]['by_case'], table[key][metric]['by_case']
                values = {case: a[case] - b[case] for case in cases}
                gaps[key][metric] = {'mean_astra_minus_comparator': avg(list(values.values())), 'by_case': values}
    return {'methods': keys, 'common_complete_score_cases': cases, 'pocket_count': len(cases),
            'means': table, 'astra_minus_comparator': gaps,
            'interpretation': 'Conditional means on common pockets with all three finite scores; missing/failed submissions remain in the all-slot coverage table. Not a full-attempt mean or equal-budget model ranking.'}


def stat_cell(stat):
    return f'<b>{stat["passed"]}/{stat["total_slots"]}</b><small>未通过 {stat["failed"]} · 缺失/待评 {stat["missing_or_pending"]}<br>已检查 {stat["known"]}/{stat["total_slots"]}</small>'


def metric_cell(stat, total, places=2):
    return f'<b>{fmt(stat["mean"], places)}</b><small>{stat["record_coverage"]}/{total} 个记录 · {stat["pocket_coverage"]} 个口袋</small>'


def paired_html(group, methods, title, opened=False):
    cases = group['common_complete_score_cases']
    prefix = f'<details {"open" if opened else ""}><summary>{escape(title)} · {len(cases)} 个共同可评分口袋</summary>'
    if not cases:
        return prefix + '<p>尚无同时具备所有方法 Score / Min / Dock 的共同口袋；不计算配对均值。</p></details>'
    body = prefix + '<p>固定共同集合：<code>' + ', '.join(cases) + '</code>。下表各均值只描述该集合，不含被排除的失败或未完成名额。</p><div class="scroll"><table><tr><th>方法与任务起点</th><th>Score ↓</th><th>Min ↓</th><th>Dock ↓</th><th>重原子数</th></tr>'
    for key in group['methods']:
        method = methods[key]
        body += f'<tr><td><b>{method["label"]}</b><small>{method["task"]}</small></td>'
        body += ''.join('<td>' + metric_cell(group['means'][key][metric], len(cases), 1 if metric == 'heavy_atoms' else 2) + '</td>' for metric in (*METRICS, 'heavy_atoms')) + '</tr>'
    body += '</table></div><p>逐口袋差距统一定义为 <b>Astra − 比较对象</b>；正值表示 Astra 评分更高、计算上较不利。下表不按分数排序。</p><div class="scroll"><table><tr><th>口袋</th><th>比较对象</th><th>Δ Score</th><th>Δ Min</th><th>Δ Dock</th></tr>'
    for case in cases:
        for key, gaps in group['astra_minus_comparator'].items():
            body += f'<tr><td>{case}</td><td>{methods[key]["label"]}</td>' + ''.join(f'<td>{fmt(gaps[k]["by_case"][case])}</td>' for k in METRICS) + '</tr>'
    body += '</table></div></details>'
    return body


def render(data):
    methods = data['methods']
    status = ''
    outcomes = ''
    metrics = ''
    proposals = ''
    provenance = ''
    records = ''
    audit_html = ''
    for key, method in methods.items():
        s, timing = method['summary'], method['timing']
        status += f'<article><h3>{method["label"]}</h3><p>{method["task"]}</p><b>{s["recorded_attempts"]}/{s["slots"]} 个提交记录</b><small>{escape(STATES.get(method["state"], method["state"]))}</small></article>'
        outcomes += f'<tr><td><b>{method["label"]}</b><small>{method["task"]}<br>{s["slots"]} 个最终提交名额</small></td><td>{stat_cell(s["chemical"])}</td><td>{stat_cell(s["posebusters"])}</td><td>{metric_cell(s["metrics"]["heavy_atoms"],s["slots"],1)}</td><td><b>{fmt(timing["sum_seconds"],1)} 秒</b><small>{timing["record_coverage"]}/{timing["denominator"]} 个计时记录<br>{timing["scope"]}</small></td></tr>'
        metrics += f'<tr><td><b>{method["label"]}</b><small>{method["task"]}</small></td>' + ''.join('<td>' + metric_cell(s['metrics'][k],s['slots']) + '</td>' for k in METRICS) + '</tr>'
        if method['internal_proposals']:
            p = method['internal_proposals']
            proposals += f'<tr><td>{method["label"]}</td><td>{p["recorded_attempts"]}/{p["slots"]}<small>最终保留 {len(method["rows"])} 个</small></td><td>{stat_cell(p["chemical"])}</td><td>{stat_cell(p["posebusters"])}</td><td>{stat_cell(p["fast_geometry"])}</td></tr>'
        rt = method['runtime']
        step_text = ', '.join(str(int(x)) for x in method['step_counts_from_records']) or '—'
        forward_text = escape(json.dumps(method['forward_counts_from_records'],ensure_ascii=False)) if method['forward_counts_from_records'] else '—'
        rounds_text = escape(json.dumps(method['round_counts_from_records'],ensure_ascii=False)) if method['round_counts_from_records'] else '—'
        provenance += f'<details><summary>{method["label"]} · 来源、预算与真实执行信息</summary><p>源文件：<code>{escape(method["source"])}</code></p><p>逐记录实际步数：{step_text}；逐口袋 forward hook：<code>{forward_text}</code>；逐口袋轮数：<code>{rounds_text}</code>。</p><pre>{escape(json.dumps(rt,ensure_ascii=False,indent=2))}</pre></details>'
        for row in method['rows']:
            check = lambda value: '通过' if value is True else '未通过' if value is False else '—'
            records += f'<tr><td>{method["label"]}</td><td>{escape(str(row["case"]))}</td><td>{escape(STATES.get(row["status"],row["status"]))}<small>{escape(str(row.get("error") or ""))}</small></td><td>{check(row.get("chemical_pass"))}</td><td>{check(row.get("pb_pass"))}</td>' + ''.join(f'<td>{fmt(row.get(k),1 if k=="heavy_atoms" else 2)}</td>' for k in (*METRICS,'heavy_atoms')) + '</tr>'
    paired = ''.join(paired_html(data['paired_groups'][key],methods,title,opened=key=='all_five') for key,title in [('all_five','全部五种方法，同一共同集合'),('lddm','Astra / V1 / V2 与 LDDM'),('pocketxmol','Astra / V1 / V2 与 PocketXMol')])
    audited = data.get('pocketxmol_reconstruction_audit',{}).get('records',[])
    if audited:
        raw_n=sum(r.get('raw_graph_chemical_valid') is True for r in audited)
        final_n=sum(r.get('official_reconstructed_chemical_valid') is True for r in audited)
        changed=[f'{r["case"]}：{len(r.get("bond_changes",[]))} 条键' for r in audited if r.get('bond_changes')]
        coord=[r.get('max_coordinate_difference_A') for r in audited if finite(r.get('max_coordinate_difference_A'))]
        delta=f'{max(coord):.2e}' if coord else '—'
        audit_html=f'<h2>PocketXMol：原始预测图与官方重构后的提交要区分</h2><div class="note"><b>原始预测图的 RDKit 合法性：{raw_n}/{len(audited)}；官方重构后：{final_n}/{len(audited)}。</b>本报告主表评价的是官方重构后的提交结构，不能把它称作模型原始图全部合格。</div><p>键表示或键级改变：{escape("；".join(changed) or "未发现")}。已核对原子顺序和元素；最大坐标差为 {delta} Å，与 SDF 小数位舍入一致，本轮未见几何优化引起的坐标变化。官方化学重构属于其方法流程；完整化学与 PB 检查仍以上面的共同评价结果为准。</p>'
    warning = '<div class="note">'+'<br>'.join(escape(w) for w in data['warnings'])+'</div>' if data['warnings'] else ''
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MolHands · 真实 SOTA 小样本比较</title><style>
body{{margin:0;background:#f3f6fb;color:#1d2c42;font:16px/1.8 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}}main{{max-width:1180px;margin:auto;padding:36px 24px 80px}}header{{background:linear-gradient(120deg,#14365c,#106b75);color:white;padding:30px;border-radius:18px}}h1{{font-size:30px;margin:4px 0}}h2{{font-size:23px;margin:36px 0 12px}}h3{{font-size:17px;margin:0}}p{{margin:12px 0}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:20px 0}}article,details{{background:white;border:1px solid #dce4f0;border-radius:12px;padding:18px;margin:14px 0}}article{{margin:0}}.note{{background:#fff7e4;border-left:4px solid #dda837;padding:16px 20px;border-radius:8px;margin:18px 0}}.scroll{{overflow:auto}}table{{width:100%;border-collapse:collapse;background:white;font-size:14px}}th,td{{text-align:left;padding:12px;border-bottom:1px solid #dce4f0;vertical-align:top}}th{{background:#edf2f9;white-space:nowrap}}small{{display:block;color:#63758a;font-size:12px;line-height:1.7}}summary{{cursor:pointer;font-weight:650}}code{{background:#eef2f7;padding:2px 5px;border-radius:4px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}}a{{color:#1764c0}}.muted,footer{{color:#65778b;font-size:13px}}footer{{margin-top:30px}}@media(max-width:600px){{main{{padding:16px 12px 40px}}h1{{font-size:24px}}header{{padding:22px}}}}
</style></head><body><main><header><small style="color:#d2e7ec">MOLHANDS / FRESH MODEL PILOTS</small><h1>真实推理与通用模型：先看完整尝试，再看共同口袋差距</h1><p>同一批 5 个开发口袋。Astra 直接生成，V1/V2 优化已有配体，LDDM/PocketXMol 使用官方权重重新生成。公开候选存档重评不进入本报告。</p></header>{warning}<div class="cards">{status}</div>
<div class="note"><b>这是诊断性小试跑，不能作为正式排名。</b>不同方法的分子大小、搜索预算、任务起点与训练暴露不一致；V1/V2 的最终结构已经过内部工具优化。Vina 分数不是真实结合亲和力或药效。进行中的检查显示缺失，不判失败。</div>
<h2>每个最终提交名额是否得到可评价的候选？</h2><p>分母包含全部预定名额，包括失败、未输出和未完成。化学检查为合法性、连通性与无自由基；完整 PB 与化学检查分别统计。<b>通过 4/4 个已检查候选，不等于全部 5 次尝试均成功。</b></p>
<div class="scroll"><table><tr><th>方法 / 提交分母</th><th>化学通过 / 全部名额</th><th>完整 PB 通过 / 全部名额</th><th>平均重原子数</th><th>已记录耗时合计</th></tr>{outcomes}</table></div><p class="muted">大小先在每口袋内平均，再对有记录的口袋等权平均。耗时仅合计已有记录：LLM 设计时间未完整记录，优化器时间与神经网络采样时间不能直接横比；并行任务的时间和也不是端到端墙钟时间。本轮专用模型采样使用 CPU 4 线程，部分评分并行执行，不能据此作正式速度排名。</p>{audit_html}
<h2>各方法已有评分与覆盖</h2><p>Score＝提交姿势原位评分；Min＝外部局部调整后评分；Dock＝外部重新搜索姿势后评分。单位 kcal/mol，越低越有利。<b>各行可用口袋可能不同；此表仅描述现有结果，比较差距请看下一节。</b></p><div class="scroll"><table><tr><th>方法</th><th>Score ↓</th><th>Min ↓</th><th>Dock ↓</th></tr>{metrics}</table></div>
<h2>只在共同可评分口袋上比较</h2><p>每组先取所有参与方法均具备三项有限评分的口袋交集，再算等权均值。分数缺失不会补成 0，也不会用其他方法或旧存档的结果补齐。</p>{paired}
<h2>V1 / V2 内部尝试不能被最终入选掩盖</h2><p>这两种方法先产生修改提案，再选出每口袋的最终结构。下面以全部内部提案为分母；快速几何检查不包含完整 PB 的所有检查，不能互相替代。未做全项检查的候选保留缺失。</p><div class="scroll"><table><tr><th>方法</th><th>内部提案记录</th><th>化学通过</th><th>完整 PB 通过</th><th>快速几何通过</th></tr>{proposals}</table></div>
<details><summary>全部最终提交记录与失败原因</summary><div class="scroll"><table><tr><th>方法</th><th>口袋</th><th>状态</th><th>化学</th><th>PB</th><th>Score</th><th>Min</th><th>Dock</th><th>重原子</th></tr>{records}</table></div></details>
<h2>执行来源与边界</h2><p>LDDM 的实际步数以记录为准（本轮记录为 500）；PocketXMol 的真实步数与 forward 次数读取 hook 记录，不把请求参数当成已执行事实。这里的 PB 通过率不是 3D-Fit 完整官方联合成功率，本轮没有运行其完整条件任务集。</p>{provenance}
<footer>生成于 {escape(data['created_utc'])} · <a href="comparison.json">下载完整统计与逐口袋数据</a> · 仅写入独立汇总目录，不修改开题 HTML、PPT 或原始实验记录。</footer></main></body></html>'''


def build(root, output):
    warnings = []
    methods, cases = load_methods(root, warnings)
    data = {'created_utc': datetime.now(timezone.utc).isoformat(), 'expected_cases': cases,
            'aggregation': 'Within-pocket mean, then equal-weight macro mean over explicitly reported available pockets. Every metric reports coverage. Paired comparisons use one shared complete Score/Min/Dock case set.',
            'denominators': 'Final submission slots are separate from V1/V2 internal proposals. Missing/pending checks are unknown. Explicit terminal chemistry failures remain failures. No archived specialist outputs are imported.',
            'methods': methods, 'warnings': warnings,
            'pocketxmol_reconstruction_audit': read_json(root/'runs/pocketxmol-pilot-20261113/reconstruction_audit.json',warnings),
            'paired_groups': {name: paired_group(methods, keys) for name,keys in {
                'all_five': list(METHODS), 'lddm': ['astra','v1','v2','lddm'],
                'pocketxmol': ['astra','v1','v2','pocketxmol']}.items()}}
    output.mkdir(parents=True,exist_ok=True)
    (output/'comparison.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
    (output/'report.html').write_text(render(data))
    return {'report':str(output/'report.html'),'comparison':str(output/'comparison.json'),
            'common_pockets':{k:v['pocket_count'] for k,v in data['paired_groups'].items()},'warnings':warnings}


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--output-dir',type=Path,default=ROOT/'runs/sota-comparison-20261113')
    args=parser.parse_args()
    print(json.dumps(build(args.root,args.output_dir),ensure_ascii=False,indent=2))
