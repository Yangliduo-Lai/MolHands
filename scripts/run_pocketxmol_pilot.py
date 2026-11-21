#!/usr/bin/env python3
"""Official PocketXMol provided-data SBDD configuration on frozen pilot pockets.

This is an adapted pilot, not an exact reproduction of the 3D-Fit paper table.
All model sampling and reconstruction algorithms are the official functions.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT / 'external/PocketXMol'
OUT = ROOT / 'runs/pocketxmol-pilot-20261113'
INPUTS = ROOT / 'runs/astra-pymol-pilot-20261112/inputs'
CHECKPOINT = REPO / 'data/trained_models/pxm/checkpoints/pocketxmol.ckpt'
TRAIN_CONFIG = REPO / 'data/trained_models/pxm/train_config/train.yml'
COMMIT = '65488cf635c856101dbe703ac97e2f10f58e005c'
sys.path.insert(0, str(REPO))
os.environ.setdefault('MPLCONFIGDIR', str(OUT / 'mplconfig'))

def now():
    return datetime.now(timezone.utc).isoformat()

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--case-limit', type=int, choices=range(1, 6), default=5)
    ap.add_argument('--threads', type=int, default=4)
    ap.add_argument('--device', default='cpu')
    ap.add_argument('--resume', action='store_true')
    args = ap.parse_args()
    import numpy as np
    import torch
    from rdkit import Chem
    from torch_geometric.loader import DataLoader
    from torch_geometric.transforms import Compose
    from models.maskfill import PMAsymDenoiser
    from models.sample import sample_loop3, seperate_outputs2
    from process.utils_process import get_input_from_file
    from scripts.train_pl import DataModule
    from utils.dataset import UseDataset
    from utils.misc import load_config, save_config, seed_all
    from utils.reconstruct import reconstruct_from_generated_with_edges, create_sdf_string, MolReconsError
    from utils.sample_noise import get_sample_noiser
    from utils.transforms import get_transforms
    torch.set_num_threads(args.threads)
    OUT.mkdir(parents=True, exist_ok=True)
    os.chdir(REPO)
    original_config = load_config(REPO / 'configs/sample/examples/sbdd.yml')
    original_train = load_config(TRAIN_CONFIG)
    configs = OUT / 'configs'
    configs.mkdir(exist_ok=True)
    shutil.copy2(TRAIN_CONFIG, configs / 'official_train.yml')
    shutil.copy2(REPO / 'configs/sample/examples/sbdd.yml', configs / 'official_sbdd.yml')
    ckpt_hash = digest(CHECKPOINT)
    result = {'method': 'PocketXMol (Cell 2026), official provided-data SBDD configuration',
        'status': 'loading_checkpoint', 'official_commit': COMMIT,
        'checkpoint': str(CHECKPOINT), 'checkpoint_sha256': ckpt_hash,
        'device': args.device, 'torch_threads': args.threads, 'checkpoint_loaded': False,
        'sample_attempts': 0, 'planned_sample_slots': 5, 'forward_passes': 0, 'records': [], 'started_at': now(),
        'notes': [
            'Adapted five-pocket pilot, not a reproduction of the 3D-Fit result table.',
            'Official examples/sbdd.yml refinement sampler: 100 steps per round, at most 10 additional refinement rounds; actual forward calls are counted.',
            'Official provided-data molecule-size prior: rounded Normal(28, 2), minimum 5; this differs from the official CSD benchmark pocket-atom prior.',
            'All atoms of each frozen pocket are passed to get_input_from_file(None, pocket_text); no second pocket crop, reference ligand graph, or reference atom count.',
            'The official pipeline creates a generic one-carbon placeholder; all ligand atoms, positions and bonds are unknown at sampling start.',
            'One attempt per pocket; retain failed and disconnected outputs; no retry-until-valid or score-based selection.',
            'Submissions include the official reconstruct_from_generated_with_edges chemistry reconstruction; pre-reconstruction graph/SDF are saved separately.',
            'Explicit per-case seeds replace the CLI path-dependent seed offset; no learned-model or sampling-algorithm changes.'
        ]}
    if args.resume and (OUT / 'actual_fresh_results.json').exists():
        existing = json.loads((OUT / 'actual_fresh_results.json').read_text())
        assert existing['checkpoint_sha256'] == ckpt_hash
        attempted = {r['case'] for r in existing.get('records', [])}
        if all(f'case_{i+1:03}' in attempted for i in range(args.case_limit)):
            print('All requested case attempts are already recorded; retaining outputs and evaluation unchanged.', flush=True)
            return
        result = existing
        result['status'] = 'loading_checkpoint_for_remaining_cases'
        result.pop('completed_at', None)
    write(OUT / 'actual_fresh_results.json', result)
    checkpoint = torch.load(CHECKPOINT, map_location=args.device, weights_only=False)
    dm = DataModule(original_train)
    in_dims = dm.get_in_dims()
    t0 = time.monotonic()
    model = PMAsymDenoiser(config=original_train.model, **in_dims).to(args.device)
    model.load_state_dict({k[6:]: v for k, v in checkpoint['state_dict'].items() if k.startswith('model.')}, strict=True)
    model.eval()
    result.update(checkpoint_loaded=True, loading_seconds=time.monotonic() - t0,
                  parameter_count=sum(p.numel() for p in model.parameters()), status='sampling')
    write(OUT / 'actual_fresh_results.json', result)
    write(OUT / 'environment.json', {'python': sys.version, 'device': args.device,
        'packages': {p: importlib.metadata.version(p) for p in ['torch', 'torch-geometric', 'torch-scatter',
          'torch-cluster', 'rdkit', 'biopython', 'numpy', 'pandas', 'scipy', 'pytorch-lightning', 'openbabel-wheel']},
        'notes': ['Isolated .pocketxmol-env, macOS arm64 CPU; official torch 2.6-compatible dependency route with newer patch versions. No official source changes.']})
    for i in range(args.case_limit):
        case = f'case_{i+1:03}'
        if any(r['case'] == case for r in result['records']):
            print(f'{now()} {case}: prior attempt retained', flush=True)
            continue
        directory = OUT / 'generated' / case
        directory.mkdir(parents=True, exist_ok=True)
        record = {'case': case, 'status': 'preparing', 'seed': 20261113 + i,
            'score': None, 'min': None, 'dock': None, 'chemical_pass': None, 'pb_pass': None,
            'heavy_atoms': None, 'sampling_seconds': None, 'forward_passes': 0}
        result['records'].append(record)
        result['sample_attempts'] = len(result['records'])
        write(OUT / 'actual_fresh_results.json', result)
        hook = None
        started = time.monotonic()
        try:
            seed_all(record['seed'])
            task = json.loads((INPUTS / case / 'task.json').read_text())
            cfg = copy.deepcopy(original_config)
            cfg.sample.update(seed=record['seed'], num_mols=1, batch_size=1, save_traj_prob=0)
            cfg.data.protein_path = str(INPUTS / case / 'protein.pdb')
            cfg.data.pocket_args.pocket_coord = task['view_center']
            cfg.transforms.featurizer_pocket.center = task['view_center']
            cfg.data.pocmol_args.update(data_id=case, pdbid=case)
            save_config(cfg, configs / (case + '.yml'))
            train = copy.deepcopy(original_train)
            for key in cfg.transforms:
                if key in train.transforms:
                    train.transforms[key].update(cfg.transforms[key])
            dm = DataModule(train)
            features = dm.get_featurizers()
            featurizer = features[-1]
            transform = Compose(features + [get_transforms(cfg.transforms.variable_mol_size),
                                            get_transforms(cfg.task.transform, mode='use')])
            follows = sum([getattr(t, 'follow_batch', []) for t in transform.transforms], [])
            excludes = sum([getattr(t, 'exclude_keys', []) for t in transform.transforms], [])
            pdb = (INPUTS / case / 'protein.pdb').read_text()
            data, dummy_mol = get_input_from_file(None, pdb, data_id=case, pdbid=case, return_mol=True)
            record.update(protein_sha256=digest(INPUTS / case / 'protein.pdb'),
                          reference_ligand_read=False, placeholder_atoms=dummy_mol.GetNumAtoms())
            assert dummy_mol.GetNumAtoms() == 1
            dataset = UseDataset(data, n=1, task=cfg.task.name, transforms=transform)
            loader = DataLoader(dataset, batch_size=1, shuffle=False, num_workers=0,
                                follow_batch=follows, exclude_keys=excludes)
            batch = next(iter(loader)).to(args.device)
            record.update(input_pocket_atoms=len(batch.pocket_pos), sampled_size=len(batch.node_type),
                          fixed_nodes=int(batch.fixed_node.sum()), fixed_positions=int(batch.fixed_pos.sum()),
                          fixed_halfedges=int(batch.fixed_halfedge.sum()), initial_part1_nodes=len(batch.node_p1))
            assert all(record[k] == 0 for k in ['fixed_nodes', 'fixed_positions', 'fixed_halfedges', 'initial_part1_nodes'])
            noiser = get_sample_noiser(cfg.noise, in_dims['num_node_types'], in_dims['num_edge_types'],
                mode='sample', device=args.device, ref_config=train.noise)
            def forward_hook(*_):
                record['forward_passes'] += 1
                if record['forward_passes'] % 25 == 0:
                    record['running_seconds'] = round(time.monotonic() - sample_start, 3)
                    result['forward_passes'] = sum(r['forward_passes'] for r in result['records'])
                    write(OUT / 'actual_fresh_results.json', result)
                    print(f'{now()} {case}: {record["forward_passes"]} neural forwards; {record["running_seconds"]} seconds', flush=True)
            hook = model.register_forward_hook(forward_hook)
            record['status'] = 'sampling'
            write(OUT / 'actual_fresh_results.json', result)
            sample_start = time.monotonic()
            print(f'{now()} {case}: sampling {len(batch.node_type)} atoms with full official refinement', flush=True)
            batch, outputs, trajs = sample_loop3(batch, model, noiser, args.device, is_ar=cfg.task.transform.name, off_tqdm=True)
            record['sampling_seconds'] = round(time.monotonic() - sample_start, 3)
            generated, outputs_list, _ = seperate_outputs2(batch, outputs, trajs, off_tqdm=True)
            assert len(generated) == 1
            mol_info = featurizer.decode_output(**generated[0])
            mol_info.update(task='sbdd', data_id=case, db='use', key='')
            decoded = {k: v.tolist() if hasattr(v, 'tolist') else v for k, v in mol_info.items()}
            write(directory / 'model_graph_before_reconstruction.json', decoded)
            (directory / 'before_reconstruction.sdf').write_text(create_sdf_string(mol_info) + '$$$$\n')
            torch.save(outputs_list[0], directory / 'raw_model_output.pt')
            record['heavy_atoms'] = len(mol_info['element'])
            try:
                mol = reconstruct_from_generated_with_edges(mol_info, in_mol=dummy_mol)
                Chem.MolToMolFile(mol, str(directory / 'candidate.sdf'))
                record.update(status='sampled_pending_common_evaluation', smiles=Chem.MolToSmiles(mol),
                              official_reconstruction='success')
            except MolReconsError as exc:
                (directory / 'candidate.sdf').write_text(create_sdf_string(mol_info) + '$$$$\n')
                record.update(status='reconstruction_failed_pending_common_evaluation',
                              official_reconstruction='failed', reconstruction_error=str(exc))
            record.update(sdf=str((directory / 'candidate.sdf').relative_to(ROOT)),
                          sdf_sha256=digest(directory / 'candidate.sdf'),
                          rounds=record['forward_passes'] // int(cfg.noise.num_steps))
        except Exception as exc:
            record.update(status='sampling_failed', error=str(exc), traceback=traceback.format_exc())
            print(record['traceback'], flush=True)
        finally:
            if hook is not None:
                hook.remove()
        record['total_case_seconds'] = round(time.monotonic() - started, 3)
        record['completed_at'] = now()
        result['forward_passes'] = sum(r['forward_passes'] for r in result['records'])
        write(OUT / 'actual_fresh_results.json', result)
        print(f'{now()} {case}: {record["status"]}, {record["forward_passes"]} forwards, {record["total_case_seconds"]} seconds', flush=True)
    result.update(status='sampling_complete_pending_common_evaluation', completed_at=now())
    write(OUT / 'actual_fresh_results.json', result)

if __name__ == '__main__':
    main()
