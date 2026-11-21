#!/usr/bin/env python3
"""Resume an official LDDM checkpoint run on the five frozen pilot pockets.

Only the existing pocket PDB is read. No reference ligand or historical
generated molecule enters the generation process. --preflight does not load
weights, run a forward pass, or claim molecular-generation results.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys
import time
import traceback
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'runs/sota-fresh-20261113'
INPUT = ROOT / 'runs/astra-pymol-pilot-20261112/inputs'
sys.path.insert(0, str(ROOT / 'external/lddm'))

def now():
    return datetime.now(timezone.utc).isoformat()

def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')
    temporary.replace(path)

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def prepare(case, config, device):
    import torch
    from Bio.PDB import PDBParser
    from lddm.data.data_utils import Ligand, TensorDict, prepare_pocket
    from lddm.data.dataset import ProcessedDataset
    from lddm.data.misc import is_aa
    structure = PDBParser(QUIET=True).get_structure(case, INPUT / case / 'protein.pdb')[0]
    all_res = list(structure.get_residues())
    residues = [r for r in all_res if is_aa(r.get_resname(), standard=True) and 'CA' in r]
    if len(residues) != len(all_res):
        raise ValueError('Pocket contains unsupported residues; no silent removal is allowed.')
    pocket, ordered = prepare_pocket(residues, config=config)
    pocket['name'] = case
    ligand = Ligand.empty(config)
    ligand['known_x'] = torch.zeros_like(ligand['mask']).bool()
    ligand['known_h'] = torch.zeros_like(ligand['mask']).bool()
    ligand['known_e'] = torch.zeros_like(ligand['bond_mask']).bool()
    ligand['name'] = case + '_fresh_001'
    data = ProcessedDataset.collate_fn([{'ligand': ligand, 'pocket': pocket}], ligand_transform=None)
    data = {k: TensorDict(**v).to(device) for k, v in data.items()}
    meta = {'case': case, 'protein_sha256': sha(INPUT / case / 'protein.pdb'),
            'pocket_residues': len(ordered), 'ligand_input_atoms': 0,
            'pocket_CA_shape': list(data['pocket']['x'].shape)}
    return data, meta

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--checkpoint', type=Path, default=OUT / 'checkpoints/lddm.ckpt')
    ap.add_argument('--device', default='cpu')
    ap.add_argument('--case-limit', type=int, choices=range(1, 6), default=5)
    ap.add_argument('--threads', type=int, default=4)
    ap.add_argument('--preflight', action='store_true')
    ap.add_argument('--resume', action='store_true', help='Keep existing case attempts, including failures; run only unattempted cases.')
    args = ap.parse_args()
    import torch
    from rdkit import Chem
    from lddm.config.data import FeaturizationConfig
    from lddm.inference.utils import load_model
    from lddm import utils
    torch.set_num_threads(args.threads)
    cases = [f'case_{i:03}' for i in range(1, args.case_limit + 1)]
    if args.preflight:
        records = [prepare(c, FeaturizationConfig(), args.device)[1] for c in cases]
        write(OUT / 'input_preflight.json', {'status': 'input_featurization_passed',
              'model_loaded': False, 'forward_passes': 0, 'records': records,
              'torch': torch.__version__, 'platform': platform.platform(), 'time': now()})
        print(json.dumps(records, indent=2), flush=True)
        return
    if not args.checkpoint.is_file():
        raise FileNotFoundError(f'Official checkpoint not present: {args.checkpoint}; no forward executed.')
    result = {'method': 'LDDM (2026 preprint; official checkpoint)',
              'status': 'loading_checkpoint', 'checkpoint': str(args.checkpoint),
              'checkpoint_sha256': sha(args.checkpoint), 'device': args.device,
              'records': [], 'notes': ['Five-pocket diagnostic pilot, not a full benchmark.',
              'Input is the frozen cropped pocket, using all its residues; no reference ligand is loaded.',
              'Official ForwardEuler sampler and loading helper, requested n_steps=100, noise scale 5, default pocket-conditioned size prior. Effective sampling steps are recorded from the loaded checkpoint.',
              'No chemical filtering, retry-until-valid, force-field repair, or score-based sample selection.'],
              'started_at': now(), 'official_commit': '8fac7133c29ccdce576eb38bf7d43c09df9cb498',
              'download_issue': 'resolved_proxy_configuration', 'sample_attempts': 0}
    if args.resume and (OUT / 'actual_fresh_results.json').exists():
        previous_result = json.loads((OUT / 'actual_fresh_results.json').read_text())
        if previous_result.get('records'):
            assert previous_result['checkpoint_sha256'] == result['checkpoint_sha256']
            result = previous_result
            result['status'] = 'loading_checkpoint_for_remaining_cases'
            result.pop('completed_at', None)
    write(OUT / 'actual_fresh_results.json', result)
    model_args = SimpleNamespace(checkpoint=str(args.checkpoint), device=args.device,
                                 batch_size=1, n_steps=100, sampler='ForwardEuler', sampling_noise=5.0)
    started = time.monotonic()
    model = load_model(model_args)
    assert int(model.T_sampling) == 500, 'Verified checkpoint is expected to retain 500 evaluation steps.'
    result.update(status='sampling', checkpoint_loaded=True,
                  loading_seconds=time.monotonic() - started,
                  requested_n_steps=100, effective_sampling_steps=int(model.T_sampling))
    if model.T_sampling != model_args.n_steps:
        note = ('Official load_model overrides simulation_params.n_steps but not eval_params.n_sampling_steps; '
                f'the checkpoint retains {model.T_sampling} actual integration steps. All cases use this same behavior.')
        if note not in result['notes']:
            result['notes'].append(note)
        result['notes'] = [x for x in result['notes'] if not x.startswith('Official 100-step')]
    previous_forwards = sum(r.get('forward_passes', 0) for r in result['records'])
    counter = {'n': 0}
    def count_forward(*_):
        counter['n'] += 1
        if counter['n'] % 10 == 0:
            print(f'{now()} completed neural forward calls in this process: {counter["n"]}', flush=True)
    hook = model.dynamics.register_forward_hook(count_forward)
    for i, case in enumerate(cases):
        if any(r['case'] == case for r in result['records']):
            print(f'{now()} {case}: retaining prior attempt without resampling', flush=True)
            continue
        record = {'case': case, 'status': 'sampling', 'seed': 20261113 + i,
                  'score': None, 'min': None, 'dock': None, 'heavy_atoms': None,
                  'chemical_pass': None, 'pb_pass': None, 'sampling_seconds': None,
                  'effective_sampling_steps': int(model.T_sampling)}
        result['records'].append(record)
        result['sample_attempts'] = len(result['records'])
        write(OUT / 'actual_fresh_results.json', result)
        t0 = time.monotonic()
        previous = counter['n']
        try:
            utils.set_deterministic(record['seed'])
            data, meta = prepare(case, model.featurization_config, args.device)
            record.update(meta)
            print(f'{now()} {case}: starting {model.T_sampling}-step sample', flush=True)
            with torch.no_grad():
                molecules, _, _ = model.sample(data, n_samples=1, num_nodes=None, timesteps=500)
            record['returned_count'] = len(molecules)
            if len(molecules) != 1 or molecules[0] is None:
                record['status'] = 'molecule_construction_failed'
                record['chemical_pass'] = False
            else:
                mol = molecules[0]
                dest = OUT / 'generated' / case / 'candidate.sdf'
                dest.parent.mkdir(parents=True, exist_ok=True)
                record['heavy_atoms'] = mol.GetNumHeavyAtoms()
                # Preserve invalid aromatic graphs exactly as the official CLI
                # does; evaluation, not serialization, determines validity.
                utils.write_sdf_file(dest, [mol], catch_errors=True, connected=False,
                                     add_atomprops_as_molprops=True)
                record.update(status='sampled_pending_common_evaluation', sdf=str(dest.relative_to(ROOT)),
                              sdf_sha256=sha(dest), heavy_atoms=mol.GetNumHeavyAtoms())
        except Exception as exc:
            if isinstance(exc, (Chem.rdchem.KekulizeException, Chem.rdchem.AtomKekulizeException)):
                record.update(status='chemical_serialization_failed', chemical_pass=False)
            else:
                record['status'] = 'sampling_failed'
            record.update(error=str(exc), traceback=traceback.format_exc())
        record['sampling_seconds'] = round(time.monotonic() - t0, 3)
        record['forward_passes'] = counter['n'] - previous
        result['forward_passes'] = previous_forwards + counter['n']
        write(OUT / 'actual_fresh_results.json', result)
        print(f'{now()} {case}: {record["status"]}; {record["sampling_seconds"]} seconds', flush=True)
    hook.remove()
    result.update(status='sampling_complete_pending_common_evaluation', completed_at=now())
    write(OUT / 'actual_fresh_results.json', result)

if __name__ == '__main__':
    main()
