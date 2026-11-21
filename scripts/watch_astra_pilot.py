#!/usr/bin/env python3
"""Read-only terminal progress for the Astra/PyMOL pilot. Ctrl+C stops watching."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys
import time

DEFAULT = Path(__file__).resolve().parents[1] / 'runs/astra-pymol-pilot-20261112'

def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}

def render(run):
    jobs = load(run / 'evaluation/jobs.json')
    if not isinstance(jobs, list) or not jobs:
        return '等待测试清单…'
    done = scores = chemistry = retry = 0
    statuses = Counter()
    for job in jobs:
        folder = run / 'evaluation/samples' / job['method'] / job['case_id'] / job['sample_id']
        chem = load(folder / 'chemistry.json')
        v = load(folder / 'vina.json')
        chemistry += bool(chem.get('pb_checks'))
        # A chemistry timeout must not remain mislabeled as a rejected molecule.
        stale_skip = (v.get('status') == 'ineligible_chemical_structure'
                      and all(chem.get(k) for k in ('chemical_valid', 'connected', 'no_radicals')))
        retry += stale_skip
        if v.get('completed_utc') and not stale_skip:
            done += 1
            statuses[v.get('status', 'unknown')] += 1
            scores += v.get('dock') is not None
    total = len(jobs)
    filled = int(24 * done / total)
    bar = '█' * filled + '░' * (24 - filled)
    other = done - scores
    report = '已生成' if (run / 'report.html').exists() else '待汇总'
    return (f'{datetime.now():%H:%M:%S}  Vina [{bar}] {done}/{total} ({100*done/total:.0f}%)'
            f'  已得分:{scores}  跳过/异常:{other}  待重评:{retry}'
            f'  几何检查:{chemistry}/{total}  报告:{report}')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, default=DEFAULT)
    parser.add_argument('--interval', type=float, default=3)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    try:
        while True:
            line = render(args.run)
            if sys.stdout.isatty() and not args.once:
                sys.stdout.write('\r\033[K' + line)
                sys.stdout.flush()
            else:
                print(line, flush=True)
            if args.once:
                break
            time.sleep(max(.5, args.interval))
    except KeyboardInterrupt:
        print('\n已停止查看；测试仍继续运行。')

if __name__ == '__main__':
    main()
