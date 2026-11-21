#!/usr/bin/env python3
"""Compare the fresh five-pocket run with frozen local submissions.

This is descriptive pilot analysis, not a size/budget-matched benchmark.
Missing scores stay missing and every paired comparison records its cases.
"""
import csv
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/sota-fresh-20261113'
KEYS = ('score', 'min', 'dock', 'heavy_atoms')


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def load(path):
    return json.loads(path.read_text())


def summary(rows):
    return {
        'submitted_records': len(rows),
        'geometry_passed': sum(r.get('pb_pass') is True for r in rows),
        'geometry_checked': sum(isinstance(r.get('pb_pass'), bool) for r in rows),
        'metrics': {k: {
            'mean': mean([r[k] for r in rows if finite(r.get(k))]) if any(finite(r.get(k)) for r in rows) else None,
            'coverage': sum(finite(r.get(k)) for r in rows),
        } for k in KEYS},
    }


def main():
    fresh_path = RUN / 'actual_fresh_results.json'
    fresh = load(fresh_path)
    if fresh.get('status') not in ('completed_fresh_pilot', 'completed_fresh_pilot_with_one_failed_submission'):
        raise SystemExit('Wait until sampling and common evaluation have completed.')
    astra_path = ROOT / 'runs/astra-pymol-pilot-20261112/evaluation/primary_results.csv'
    with astra_path.open() as stream:
        astra = []
        for row in csv.DictReader(stream):
            if row['method'] != 'astra':
                continue
            astra.append({'case': row['case_id'], 'pb_pass': row['pb_pass'] == 'True',
                          **{k: float(row[k]) if row[k] else None for k in KEYS}})
    sources = [fresh_path, astra_path]
    groups = {'astra_direct': astra}
    for name, directory in [('molhands_v1', 'molhands-method-pilot-20261112'),
                            ('molhands_v2', 'molhands-method-v2-20261112')]:
        path = ROOT / 'runs' / directory / 'comparison.json'
        sources.append(path)
        groups[name] = [{**r, 'pb_pass': r.get('geometry_pass')} for r in load(path)['selected']]
    groups['lddm_fresh'] = fresh['records']
    specialist = {r['case']: r for r in fresh['records']}
    paired = {}
    for method, rows in groups.items():
        if method == 'lddm_fresh':
            continue
        paired[method] = {}
        for metric in ('score', 'min', 'dock'):
            common = [r for r in rows if r['case'] in specialist and finite(r.get(metric))
                      and finite(specialist[r['case']].get(metric))]
            differences = {r['case']: r[metric] - specialist[r['case']][metric] for r in common}
            pb_common = {r['case']: differences[r['case']] for r in common
                         if r.get('pb_pass') is True and specialist[r['case']].get('pb_pass') is True}
            paired[method][metric] = {
                'method_minus_lddm_mean': mean(differences.values()) if differences else None,
                'cases': list(differences), 'by_case': differences,
                'both_geometry_passed_mean': mean(pb_common.values()) if pb_common else None,
                'both_geometry_passed_cases': list(pb_common),
            }
    output = {
        'scope': 'Five development pockets; descriptive pilot, not full 3D-Fit or a controlled ranking.',
        'score_sign': 'Lower is favorable. Positive method-minus-LDDM means the method scored worse.',
        'boundaries': [
            'Astra and LDDM each have one de novo sample per pocket; V1/V2 refine existing candidates.',
            'Molecule size, compute, model training and search budgets differ; scores are not causal effects.',
            'LDDM uses the official checkpoint with 500 actual ForwardEuler steps and pocket size prior.',
            'No failed attempts replaced; chemistry, geometry and score coverage are retained.',
            'Vina scores are computational proxies, not measured affinity or drug efficacy.',
        ],
        'sources_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
        'summaries': {name: summary(rows) for name, rows in groups.items()},
        'paired_against_lddm': paired,
    }
    (RUN / 'comparison.json').write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    with (RUN / 'comparison.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=['method', 'case', *KEYS, 'pb_pass'])
        writer.writeheader()
        for name, rows in groups.items():
            for row in rows:
                writer.writerow({'method': name, **{k: row.get(k) for k in ['case', *KEYS, 'pb_pass']}})
    print(json.dumps(output['summaries'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
