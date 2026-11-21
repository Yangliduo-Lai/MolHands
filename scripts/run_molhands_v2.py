#!/usr/bin/env python3
"""Frozen, same-size chemical-edit pilot; select by Min before final Dock."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time

import run_molhands_method_pilot as v1

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/molhands-method-v2-20261112'
PREVIOUS = v1.RUN


def read(p):
    return json.loads(p.read_text())


def write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def protocol():
    path = RUN / 'protocol.json'
    if path.exists():
        saved = read(path)
        assert saved['actions_sha256'] == sha(RUN / 'actions.json')
        return saved
    saved = {
        'created_utc': now(), 'task': 'Development iteration on the same five pockets: same-heavy-atom-count chemical graph editing from V1 final structures.',
        'actions_sha256': sha(RUN / 'actions.json'),
        'executor_sha256': sha(ROOT / 'scripts/run_molhands_method_pilot.py'),
        'budgets': {'pockets': 5, 'proposals_per_pocket': 3, 'total_proposals': 15, 'rounds': 1, 'geometry_iterations_per_candidate': 100, 'extra_control_arms': 0},
        'changes': ['Explicitly relocate intact substituents to model-specified attachment sites or change atom identities.', 'Apply chemistry, fast geometry, QED, SA and local-relaxation gates, then select by common Vina Min rather than submitted Score.'],
        'geometry': 'Use unchanged V1 executor and weights. Retained core keeps the original Astra +/-3 A per-axis global bound. Only explicitly relocated fragment atoms receive new proposal centers; every atom has +/-1.5 A per-axis local repair bounds. Record the affected atoms and before/after coordinates.',
        'selection': {'min_improvement_required': 0.2, 'qed_floor': 'max(0.4, V1_QED - 0.1)', 'sa_max': 4.0, 'local_relaxation_penalty_max': 10.0, 'heavy_atom_count': 'exactly V1 count', 'formal_charge': 0, 'final_full_posebusters_required': True, 'fallback': 'unchanged V1 final submission'},
        'evaluation': 'Dock only the preselected final molecule, after selection is frozen. Vina settings match the existing pilot. Dock is not used to revise proposals or choose another candidate.',
        'boundaries': ['Min is a search objective; Dock shares the same Vina scoring function and is not an independent affinity validation.', 'Same pockets and observed previous outcomes: development results, not held-out generalization.', 'No new ablations; effects cannot be assigned to individual changed components.', 'General-purpose model selected all 15 actions in this conversation, not isolated API runs.', 'No atom-count growth or trained molecule generator. Fixed-graph geometry is executed by tools.', '100-step geometry outputs may remain unconverged; all failures stay in the denominator.'],
        'sources': ['https://www.rdkit.org/docs/source/rdkit.ForceField.rdForceField.html', 'https://autodock-vina.readthedocs.io/en/latest/docking_python.html'],
        'inputs': [{'case': cid, 'sha256': sha(PREVIOUS/'final'/cid/'candidate.sdf')} for cid in v1.CASES],
    }
    write(path, saved)
    return saved


def propose(parent, action):
    """Apply only LLM-specified graph edits, using local bond geometry for placement."""
    np, Chem = v1.np, v1.Chem
    m = Chem.Mol(parent)
    for edit in action['mutations']:
        atom = m.GetAtomWithIdx(edit['atom'])
        atom.SetAtomicNum(Chem.GetPeriodicTable().GetAtomicNumber(edit['element']))
        atom.SetFormalCharge(0); atom.SetNumRadicalElectrons(0)
        atom.SetNumExplicitHs(0); atom.SetNoImplicit(False)
    Chem.SanitizeMol(m)
    moved = set()
    relocation_records = []
    for move in action['relocations']:
        old, new, root = (move[k] for k in ['old_anchor', 'new_anchor', 'fragment_root'])
        bond = m.GetBondBetweenAtoms(old, root)
        if bond is None or bond.GetBondType() != Chem.BondType.SINGLE:
            raise ValueError('Relocation must explicitly cut an existing single bond')
        if m.GetAtomWithIdx(new).GetTotalNumHs() < 1:
            raise ValueError('New attachment atom has no replaceable hydrogen')
        fragment, queue = set(), [root]
        while queue:
            i = queue.pop()
            if i in fragment:
                continue
            fragment.add(i)
            for neighbor in m.GetAtomWithIdx(i).GetNeighbors():
                j = neighbor.GetIdx()
                if {i, j} != {old, root}:
                    queue.append(j)
        if old in fragment or new in fragment:
            raise ValueError('Only intact pendant groups may relocate')
        xyz = v1.coordinates(m)
        mh = Chem.AddHs(m, addCoords=True)
        hydrogen = next(a.GetIdx() for a in mh.GetAtomWithIdx(new).GetNeighbors() if a.GetAtomicNum() == 1)
        direction = v1.coordinates(mh)[hydrogen] - xyz[new]
        direction /= np.linalg.norm(direction)
        old_direction = xyz[root] - xyz[old]
        old_direction /= np.linalg.norm(old_direction)
        from scipy.spatial.transform import Rotation
        rotation, _ = Rotation.align_vectors([direction], [old_direction])
        pt = Chem.GetPeriodicTable()
        length = pt.GetRcovalent(m.GetAtomWithIdx(root).GetAtomicNum()) + pt.GetRcovalent(m.GetAtomWithIdx(new).GetAtomicNum())
        indices = sorted(fragment)
        xyz[indices] = rotation.apply(xyz[indices] - xyz[root]) + xyz[new] + direction * length
        rw = Chem.RWMol(m)
        rw.RemoveBond(old, root); rw.AddBond(new, root, Chem.BondType.SINGLE)
        m = rw.GetMol(); Chem.SanitizeMol(m); m = v1.place(m, xyz)
        moved.update(fragment)
        relocation_records.append({**move, 'moved_atoms': indices, 'new_bond_length_A': length})
    if len(Chem.GetMolFrags(m)) != 1 or any(a.GetNumRadicalElectrons() for a in m.GetAtoms()):
        raise ValueError('Invalid graph proposal')
    assert m.GetNumHeavyAtoms() == parent.GetNumHeavyAtoms()
    return m, sorted(moved), relocation_records


def run():
    cfg = protocol()
    v1.science()
    from rdkit import RDConfig
    sys.path.insert(0, str(Path(RDConfig.RDContribDir) / 'SA_Score'))
    import sascorer
    proposals = read(RUN / 'actions.json')
    results, candidates = [], []
    for cid in v1.CASES:
        previous = read(PREVIOUS / 'final' / cid / 'evaluation.json')
        previous_dock = read(PREVIOUS / 'final' / cid / 'dock.json')['dock']
        parent = v1.load_mol(PREVIOUS / 'final' / cid / 'candidate.sdf')
        original = v1.load_mol(v1.OLD / 'astra' / cid / 'candidate.sdf')
        assert sha(PREVIOUS/'final'/cid/'candidate.sdf') == next(x['sha256'] for x in cfg['inputs'] if x['case'] == cid)
        prot, scorer = v1.protein(cid), v1.Scorer(cid)
        graph_seen, case_candidates = set(), []
        for ident, action in proposals[cid].items():
            folder = RUN / 'candidates' / cid / ident
            folder.mkdir(parents=True, exist_ok=True)
            start = time.monotonic()
            result = {'case': cid, 'candidate': ident, 'action': action, 'status': 'ok', 'started_utc': now(), 'feasible': False}
            try:
                proposed, moved, relocations = propose(parent, action)
                smiles = v1.graph(proposed)
                if smiles == v1.graph(parent) or smiles in graph_seen:
                    raise ValueError('Proposal must have a new, distinct chemical graph')
                graph_seen.add(smiles)
                v1.save_mol(folder / 'proposal.sdf', proposed)
                anchor_xyz = v1.coordinates(original)
                if moved:
                    anchor_xyz[moved] = v1.coordinates(proposed)[moved]
                bound_reference = v1.place(proposed, anchor_xyz)
                v1.save_mol(folder / 'bound_reference.sdf', bound_reference)
                molecule, info = v1.execute(proposed, bound_reference, {'mutations': [], 'goals': action['goals']}, prot)
                v1.save_mol(folder / 'candidate.sdf', molecule)
                # Score the serialized submission, consistent with final evaluation.
                molecule = v1.load_mol(folder / 'candidate.sdf')
                info.pop('raw_action_coordinates', None)
                result.update(info)
                result.update(smiles=v1.graph(molecule), graph_before=v1.graph(parent), relocated_atoms=moved, relocations=relocations,
                              heavy_atoms=molecule.GetNumHeavyAtoms(), qed=v1.QED.qed(molecule), sa=float(sascorer.calculateScore(molecule)),
                              score=scorer.score(molecule), formal_charge=sum(a.GetFormalCharge() for a in molecule.GetAtoms()))
                scorer.v.set_ligand_from_string(v1.prepare_qt(molecule))
                result['min'] = float(scorer.v.optimize()[0])
                scorer.v.write_pose(str(folder / 'min.pdbqt'), overwrite=True)
                result['fast_geometry'] = v1.pb_check(molecule, cid, False)
                gates = {'geometry': result['fast_geometry']['pass'], 'bounds': result['bounds_pass'],
                         'same_heavy_atom_count': result['heavy_atoms'] == previous['heavy_atoms'],
                         'neutral': result['formal_charge'] == 0,
                         'qed': result['qed'] >= max(.4, previous['qed'] - .1),
                         'sa': result['sa'] <= 4, 'local_relaxation': result['relaxation_penalty'] <= 10}
                result['quality_gates'] = gates
                result['feasible'] = all(gates.values())
                result['min_change_vs_v1'] = result['min'] - previous['min']
                v1.render(cid, molecule, folder / 'candidate.png')
            except Exception as exc:
                import traceback
                result.update(status='error', error=str(exc), traceback=traceback.format_exc(), feasible=False)
            result['elapsed_seconds'] = time.monotonic() - start
            write(folder / 'result.json', result)
            candidates.append(result); case_candidates.append(result)
            write(RUN / 'progress.json', {'completed': len(candidates), 'total': 15, 'message': f'{cid}/{ident}'})
            print(json.dumps({k: result.get(k) for k in ['case','candidate','status','score','min','feasible','relaxation_penalty','error']}, ensure_ascii=False), flush=True)
        shortlisted = sorted([x for x in case_candidates if x['feasible'] and x['min'] <= previous['min'] - .2], key=lambda x: (x['min'], x['candidate']))
        selected, full, checked = None, previous['posebusters'], []
        for candidate in shortlisted:
            m = v1.load_mol(RUN/'candidates'/cid/candidate['candidate']/'candidate.sdf')
            check = v1.pb_check(m, cid, True)
            checked.append({'candidate': candidate['candidate'], 'full_geometry_pass': check['pass'], 'failed': check['failed']})
            if check['pass']:
                selected, full = candidate, check
                break
        final_dir = RUN / 'final' / cid
        final_dir.mkdir(parents=True, exist_ok=True)
        source = RUN/'candidates'/cid/selected['candidate'] if selected else PREVIOUS/'final'/cid
        for name in ['candidate.sdf', 'candidate.png']:
            shutil.copy2(source/name, final_dir/name)
        m = v1.load_mol(final_dir / 'candidate.sdf')
        chosen = selected if selected else previous
        final = {'case': cid, 'status': 'ok', 'selected': selected['candidate'] if selected else 'rollback_v1',
                 'score': chosen['score'], 'min': chosen['min'], 'heavy_atoms': m.GetNumHeavyAtoms(), 'qed': v1.QED.qed(m),
                 'sa': float(sascorer.calculateScore(m)), 'smiles': v1.graph(m), 'graph_changed': v1.graph(m) != previous['smiles'],
                 'posebusters': full, 'prior_score': previous['score'], 'prior_min': previous['min'], 'prior_dock': previous_dock,
                 'prior_smiles': previous['smiles'], 'submission_sha256': sha(final_dir/'candidate.sdf'),
                 'final_checks': checked, 'selection_completed_utc': now()}
        write(final_dir / 'evaluation.json', final); results.append(final)
    write(RUN / 'summary.json', {'protocol': cfg, 'results': results, 'candidates': candidates, 'completed_utc': now()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.parse_args()
    run()
