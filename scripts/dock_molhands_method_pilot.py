#!/usr/bin/env python3
"""Dock only the five frozen final MolHands submissions with prior pilot settings."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / 'runs/astra-pymol-pilot-20261112'
RUN = ROOT / 'runs/molhands-method-pilot-20261112'
CASES = [f'case_{i:03d}' for i in range(1, 6)]


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)


def dock_one(cid):
    from rdkit import Chem
    from meeko import MoleculePreparation, PDBQTWriterLegacy, PDBQTMolecule, RDKitMolCreate
    from vina import Vina

    folder = RUN / 'final' / cid
    final = read(folder / 'evaluation.json')
    sdf = folder / 'candidate.sdf'
    receptor = OLD / 'evaluation/receptors' / cid / 'receptor.pdbqt'
    settings = read(RUN / 'dock_settings.json')
    frozen = next(x for x in settings['inputs'] if x['case'] == cid)
    assert digest(sdf) == final['submission_sha256'] == frozen['sha256']
    assert digest(receptor) == frozen['receptor_sha256']
    start = time.monotonic()
    result = {
        'case': cid, 'status': 'running', 'started_utc': now(),
        'input_sha256': digest(sdf), 'receptor_sha256': digest(receptor),
        'dock': None, 'settings': settings['vina'],
    }
    write(folder / 'dock.json', result)
    try:
        mol = Chem.SDMolSupplier(str(sdf), removeHs=False)[0]
        if mol is None:
            raise ValueError('Unreadable frozen submission')
        mol_h = Chem.AddHs(mol, addCoords=True)
        setups = MoleculePreparation().prepare(mol_h)
        if len(setups) != 1:
            raise ValueError('Expected one ligand preparation')
        pdbqt, ok, message = PDBQTWriterLegacy.write_string(setups[0], add_index_map=True)
        if not ok:
            raise ValueError(message)
        (folder / 'dock_input.pdbqt').write_text(pdbqt)
        cfg = settings['vina']
        v = Vina(sf_name=cfg['forcefield'], cpu=cfg['cpu_per_job'], seed=cfg['seed_per_job'], verbosity=0)
        v.set_receptor(str(receptor))
        v.set_ligand_from_string(pdbqt)
        center = read(OLD / 'inputs' / cid / 'task.json')['view_center']
        v.compute_vina_maps(center=center, box_size=cfg['box_size_A'], spacing=cfg['spacing_A'], force_even_voxels=True)
        # Match the original evaluation call order, retaining the existing Score/Min.
        result['score_recheck'] = float(v.score()[0])
        result['min_recheck'] = float(v.optimize()[0])
        result['prior_score'] = final['score']
        result['prior_min'] = final['min']
        write(folder / 'dock.json', result)
        # Restart from the submitted pose, as in the original Astra evaluator.
        v.set_ligand_from_string(pdbqt)
        v.dock(exhaustiveness=cfg['exhaustiveness'], n_poses=cfg['n_poses'])
        result['dock'] = float(v.energies(n_poses=1)[0, 0])
        pose = v.poses(n_poses=1)
        (folder / 'dock.pdbqt').write_text(pose)
        try:
            outputs = RDKitMolCreate.from_pdbqt_mol(PDBQTMolecule(pose, skip_typing=True))
            if len(outputs) != 1 or outputs[0] is None:
                raise ValueError('Expected one reconstructed docking pose')
            with Chem.SDWriter(str(folder / 'dock.sdf')) as writer:
                writer.write(outputs[0])
        except Exception as exc:
            result['sdf_export_error'] = str(exc)
        assert digest(sdf) == frozen['sha256']
        assert digest(receptor) == frozen['receptor_sha256']
        result['status'] = 'ok'
    except Exception as exc:
        result.update(status='error', error=str(exc), traceback=traceback.format_exc())
    result.update(completed_utc=now(), elapsed_seconds=round(time.monotonic() - start, 3))
    write(folder / 'dock.json', result)


def run_all(workers):
    prior_settings = read(OLD / 'evaluation/settings.json')
    settings_file = RUN / 'dock_settings.json'
    if not settings_file.exists():
        settings = {
            'created_utc': now(),
            'reason': 'User requested Dock for the five already selected final MolHands molecules.',
            'scope': 'Evaluator-only pose search; do not select new molecules, alter submissions, or feed Dock back to the design process.',
            'vina': prior_settings['vina'],
            'timeout_seconds': prior_settings['timeout_seconds_per_job']['vina'],
            'comparison_settings_sha256': digest(OLD / 'evaluation/settings.json'),
            'inputs': [],
        }
        for cid in CASES:
            final = read(RUN / 'final' / cid / 'evaluation.json')
            sdf = RUN / 'final' / cid / 'candidate.sdf'
            assert digest(sdf) == final['submission_sha256']
            settings['inputs'].append({
                'case': cid, 'sha256': digest(sdf),
                'receptor_sha256': digest(OLD / 'evaluation/receptors' / cid / 'receptor.pdbqt'),
            })
        write(settings_file, settings)
    settings = read(settings_file)
    assert settings['vina'] == prior_settings['vina']
    env = {**os.environ, 'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1'}
    def run_case(cid):
        dest = RUN / 'final' / cid / 'dock.json'
        frozen = next(x for x in settings['inputs'] if x['case'] == cid)
        assert digest(RUN / 'final' / cid / 'candidate.sdf') == frozen['sha256']
        if dest.exists() and read(dest).get('completed_utc'):
            assert read(dest)['input_sha256'] == frozen['sha256']
            return read(dest)
        command = [sys.executable, str(Path(__file__).resolve()), '--run', str(RUN), '--case', cid]
        try:
            with dest.with_suffix('.stdout.txt').open('w') as out, dest.with_suffix('.stderr.txt').open('w') as err:
                process = subprocess.run(command, stdout=out, stderr=err, env=env, timeout=settings['timeout_seconds'])
            if process.returncode or not dest.exists():
                value = read(dest) if dest.exists() else {'case': cid, 'input_sha256': frozen['sha256'], 'dock': None}
                write(dest, {**value, 'status': 'worker_failed', 'returncode': process.returncode, 'completed_utc': now()})
        except subprocess.TimeoutExpired:
            value = read(dest) if dest.exists() else {'case': cid, 'input_sha256': frozen['sha256'], 'dock': None}
            write(dest, {**value, 'status': 'timeout', 'timeout_seconds': settings['timeout_seconds'], 'completed_utc': now()})
        return read(dest)
    completed = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_case, cid) for cid in CASES]
        for future in as_completed(futures):
            result = future.result()
            completed.append(result)
            write(RUN / 'dock_progress.json', {'completed': len(completed), 'total': 5, 'updated_utc': now(), 'results': completed})
            print(f'Dock {len(completed)}/5 {result["case"]}: {result["status"]}, {result.get("dock")}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', choices=CASES)
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--run', type=Path, default=RUN)
    args = parser.parse_args()
    RUN = args.run.resolve()
    if args.case:
        dock_one(args.case)
    else:
        run_all(args.workers)
