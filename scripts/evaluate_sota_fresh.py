#!/usr/bin/env python3
"""Common post-submission evaluator for fresh checkpoint samples.

Run with .molhands-env/bin/python. Uses existing frozen pilot receptors and
exact Vina settings. Never edits a submitted SDF or modifies old reports.
"""
import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'runs/sota-fresh-20261113'
SPEC = importlib.util.spec_from_file_location('pilot_eval', ROOT / 'scripts/evaluate_astra_pilot.py')
pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pilot)
pilot.job_dir = lambda j: OUT / 'evaluation' / j['case_id']

def setup():
    # Configure thread count BEFORE PoseBusters binds module partials.
    import posebusters
    original = posebusters.PoseBusters
    def bounded_posebusters(config='dock', **kwargs):
        cfg = copy.deepcopy(original(config=config).config)
        for module in cfg['modules']:
            if module['function'] == 'energy_ratio':
                module['parameters']['num_threads'] = 1
        return original(config=cfg, **kwargs)
    posebusters.PoseBusters = bounded_posebusters

def job(record):
    return {'case_id': record['case'], 'method': 'specialist_fresh', 'sample_id': '001',
            'sdf': record['sdf'], 'sha256': record['sdf_sha256']}

def matching_result(path, expected_hash):
    """Never reuse scores from a different submitted molecule."""
    value = pilot.read(path)
    if value.get('input_sha256') != expected_hash:
        return {'status': 'missing_or_mismatched_input', 'input_sha256': expected_hash}
    return value

def worker(record, kind):
    j = job(record)
    directory = pilot.job_dir(j)
    directory.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    try:
        setup()
        if kind == 'vina':
            chemistry = pilot.read(directory / 'chemistry.json')
            assert chemistry.get('input_sha256') == j['sha256'], 'Chemistry file belongs to a different input.'
        data = pilot.chemistry(j) if kind == 'chemistry' else pilot.vina_eval(j)
    except Exception as exc:
        path = directory / (kind + '.json')
        data = pilot.read(path) if path.exists() else {}
        if data.get('input_sha256') != j['sha256']:
            data = {}
        data.update(status='error', error=str(exc), traceback=traceback.format_exc())
    data.update(elapsed_seconds=time.monotonic() - start, completed_at=pilot.now())
    pilot.write(directory / (kind + '.json'), data)

def main():
    global OUT
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', type=Path, default=OUT,
                        help='Fresh run directory using the same five frozen pilot pockets.')
    parser.add_argument('--verify-setup', action='store_true')
    parser.add_argument('--case')
    parser.add_argument('--kind', choices=['chemistry', 'vina'])
    args = parser.parse_args()
    OUT = args.run.resolve()
    if not OUT.is_relative_to(ROOT):
        parser.error('--run must be inside the MolHands workspace')
    OUT.mkdir(parents=True, exist_ok=True)
    if bool(args.case) != bool(args.kind):
        parser.error('--case and --kind must be provided together')
    if args.verify_setup:
        import vina, posebusters, rdkit, meeko
        receptors = []
        for i in range(1, 6):
            c = f'case_{i:03}'
            p = pilot.EVAL / 'receptors' / c / 'receptor.pdbqt'
            receptors.append({'case': c, 'path': str(p.relative_to(ROOT)), 'sha256': pilot.digest(p)})
        pilot.write(OUT / 'evaluation_preflight.json', {'status': 'imports_and_receptors_verified',
            'generated_samples_evaluated': 0, 'receptors': receptors, 'time': pilot.now(),
            'vina': vina.__version__, 'rdkit': rdkit.__version__})
        print('Evaluator dependencies and all five shared receptors verified; no generated sample evaluated.')
        return
    result = pilot.read(OUT / 'actual_fresh_results.json')
    if args.case:
        record = next(r for r in result['records'] if r['case'] == args.case)
        worker(record, args.kind)
        return
    if any(r.get('status') == 'sampling' for r in result['records']):
        raise SystemExit('Sampling is in progress; use individual workers and aggregate only after sampling ends.')
    if not result.get('records'):
        raise SystemExit('No recorded fresh sampling attempts; no evaluation performed.')
    for record in result['records']:
        if not record.get('sdf'):
            continue
        directory = pilot.job_dir(job(record))
        directory.mkdir(parents=True, exist_ok=True)
        for kind, timeout in [('chemistry', 180), ('vina', 240)]:
            dest = directory / (kind + '.json')
            if dest.exists():
                cached = pilot.read(dest)
                if cached.get('completed_at') and cached.get('input_sha256') == record['sdf_sha256']:
                    print(record['case'], kind, 'reusing completed frozen-input evaluation', flush=True)
                    continue
            command = [sys.executable, str(Path(__file__).resolve()), '--run', str(OUT),
                       '--case', record['case'], '--kind', kind]
            env = {**os.environ, 'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1',
                   'MKL_NUM_THREADS': '1', 'MOLHANDS_PB_THREADS': '1'}
            with (directory / (kind + '.log')).open('w') as log:
                try:
                    proc = subprocess.run(command, stdout=log, stderr=log, env=env, timeout=timeout)
                    if proc.returncode or not dest.exists():
                        prior = matching_result(dest, record['sdf_sha256'])
                        pilot.write(dest, {**prior, 'status': 'worker_failed', 'returncode': proc.returncode})
                except subprocess.TimeoutExpired:
                    prior = matching_result(dest, record['sdf_sha256'])
                    pilot.write(dest, {**prior, 'status': 'timeout', 'timeout_seconds': timeout})
        chemistry = matching_result(directory / 'chemistry.json', record['sdf_sha256'])
        scores = matching_result(directory / 'vina.json', record['sdf_sha256'])
        chemical_checks = [chemistry.get(k) for k in ['chemical_valid', 'connected', 'no_radicals']]
        chemical_pass = (False if any(v is False for v in chemical_checks) else
                         True if all(v is True for v in chemical_checks) else None)
        record.update(heavy_atoms=chemistry.get('heavy_atoms'),
            chemical_pass=chemical_pass,
            pb_pass=chemistry.get('raw_pb_pass') if chemistry.get('status') == 'ok' else None,
            score=scores.get('score'), min=scores.get('min'), dock=scores.get('dock'),
            chemistry_status=chemistry.get('status'), vina_status=scores.get('status'),
            pb_failures=chemistry.get('pb_failures'), status='evaluated')
        pilot.write(OUT / 'actual_fresh_results.json', result)
    result.update(status='completed_fresh_pilot', completed_at=pilot.now())
    pilot.write(OUT / 'actual_fresh_results.json', result)

if __name__ == '__main__':
    main()
