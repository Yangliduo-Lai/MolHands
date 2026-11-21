#!/usr/bin/env python3
"""PyMOL workbench + deterministic edit adapter; no design, relaxation or scoring."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(Path(path).read_text(), parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f'non-finite JSON constant: {value}')))


def write(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    tmp.replace(path)


def log(run, event):
    with (run / 'actions.jsonl').open('a') as f:
        f.write(json.dumps({'time': now(), **event}, allow_nan=False) + '\n')


def xyz(value):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError('xyz must be a list of three finite numbers')
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in value):
        raise ValueError('xyz must contain finite numbers')
    return [float(x) for x in value]


def molecule(state):
    from rdkit import Chem
    rw = Chem.RWMol()
    indices = {}
    for atom in state['atoms']:
        a = Chem.Atom(atom['element'])
        a.SetFormalCharge(atom.get('formal_charge', 0))
        a.SetIsAromatic(atom.get('aromatic', False))
        a.SetIsotope(atom.get('isotope', 0))
        a.SetNoImplicit(atom.get('no_implicit', False))
        a.SetNumExplicitHs(atom.get('explicit_hs', 0))
        if atom.get('chiral_tag'):
            a.SetChiralTag(Chem.ChiralType.values[atom['chiral_tag']])
        indices[atom['id']] = rw.AddAtom(a)
    orders = {1: Chem.BondType.SINGLE, 2: Chem.BondType.DOUBLE, 3: Chem.BondType.TRIPLE, 1.5: Chem.BondType.AROMATIC}
    for bond in state['bonds']:
        rw.AddBond(indices[bond['a']], indices[bond['b']], orders[bond['order']])
        b = rw.GetBondBetweenAtoms(indices[bond['a']], indices[bond['b']])
        b.SetBondDir(Chem.BondDir.values[bond.get('direction', 0)])
    for bond in state['bonds']:
        b = rw.GetBondBetweenAtoms(indices[bond['a']], indices[bond['b']])
        if bond.get('stereo_atoms'):
            b.SetStereoAtoms(*(indices[i] for i in bond['stereo_atoms']))
        b.SetStereo(Chem.BondStereo.values[bond.get('stereo', 0)])
    mol = rw.GetMol()
    conf = Chem.Conformer(len(state['atoms']))
    conf.Set3D(True)
    for atom in state['atoms']:
        conf.SetAtomPosition(indices[atom['id']], atom['xyz'])
    mol.AddConformer(conf)
    mol.SetProp('_Name', 'raw_candidate')
    mol.SetProp('atom_ids', json.dumps([a['id'] for a in state['atoms']]))
    mol.SetProp('method', 'PyMOL workbench + deterministic edit adapter; unrelaxed, unscored')
    return mol


def export(state, path):
    from rdkit import Chem
    mol = molecule(state)
    # No sanitization, hydrogen addition, embedding, optimization, or repair.
    with Chem.SDWriter(str(path)) as writer:
        writer.SetKekulize(False)
        writer.write(mol)


def save(run, state):
    write(run / 'state.json', state)


def bounded(point, task):
    bounds = task.get('allowed_bounds')
    if bounds:
        low, high = xyz(bounds['min']), xyz(bounds['max'])
        if any(lo > hi for lo, hi in zip(low, high)):
            raise ValueError('invalid allowed_bounds')
        if any(v < lo or v > hi for v, lo, hi in zip(point, low, high)):
            raise ValueError('position outside allowed_bounds')
    sphere = task.get('allowed_sphere')
    if sphere:
        center = xyz(sphere['center'])
        radius = float(sphere['radius'])
        if not math.isfinite(radius) or radius < 0:
            raise ValueError('invalid allowed_sphere radius')
        if sum((v - c) ** 2 for v, c in zip(point, center)) > radius ** 2:
            raise ValueError('position outside allowed_sphere')


def apply_one(state, action):
    from rdkit import Chem
    if not isinstance(action, dict):
        raise ValueError('action must be an object')
    op = action.get('op')
    by_id = {a['id']: a for a in state['atoms']}
    task = state['task']
    if op == 'add_atom':
        element = action['element']
        if not isinstance(element, str) or Chem.GetPeriodicTable().GetAtomicNumber(element) < 1:
            raise ValueError('invalid element')
        if task.get('allowed_elements') and element not in task['allowed_elements']:
            raise ValueError('element is not allowed')
        if len(by_id) >= task.get('max_atoms', 1000):
            raise ValueError('max_atoms reached')
        point = xyz(action['xyz'])
        bounded(point, task)
        charge = action.get('formal_charge', 0)
        if isinstance(charge, bool) or not isinstance(charge, int) or not -8 <= charge <= 8:
            raise ValueError('formal_charge must be an integer between -8 and 8')
        atom_id = f"a{state['next_atom_id']}"
        state['next_atom_id'] += 1
        state['atoms'].append(dict(id=atom_id, element=element, xyz=point, formal_charge=charge, fixed=False))
        return {'atom_id': atom_id}
    if op == 'add_bond':
        a, b = action['a'], action['b']
        if a not in by_id or b not in by_id or a == b:
            raise ValueError('bond requires two distinct existing atom IDs')
        if by_id[a]['fixed'] and by_id[b]['fixed']:
            raise ValueError('anchor graph is fixed')
        if any({bond['a'], bond['b']} == {a, b} for bond in state['bonds']):
            raise ValueError('bond already exists')
        order = action.get('order', 1)
        if isinstance(order, bool) or order not in (1, 2, 3):
            raise ValueError('new bond order must be 1, 2, or 3')
        sites = task.get('attachment_atom_ids')
        if sites is not None:
            for aid in (a, b):
                if by_id[aid]['fixed'] and aid not in sites:
                    raise ValueError('anchor atom is not an allowed attachment site')
        state['bonds'].append(dict(a=a, b=b, order=order))
        return {'bond': [a, b]}
    if op == 'set_atom_position':
        atom = by_id[action['atom_id']]
        if atom['fixed']:
            raise ValueError('anchor coordinates are fixed')
        point = xyz(action['xyz'])
        bounded(point, task)
        atom['xyz'] = point
        return {'atom_id': atom['id']}
    raise ValueError(f'unsupported op: {op!r}')


def init(case, run):
    from rdkit import Chem
    case = case.resolve()
    if run.exists() and any(run.iterdir()):
        raise ValueError('run directory must be empty')
    protein = case / 'protein.pdb'
    if not protein.is_file():
        raise ValueError('case must contain protein.pdb')
    task = read(case / 'task.json') if (case / 'task.json').exists() else {}
    allowed = {'allowed_bounds', 'allowed_sphere', 'allowed_elements', 'max_atoms', 'attachment_atom_ids', 'fixed_anchor_ids', 'name', 'description', 'view_center'}
    unknown = set(task) - allowed
    if unknown:
        raise ValueError(f'unknown task keys (not silently ignored): {sorted(unknown)}')
    state = dict(version=1, method='PyMOL workbench + deterministic edit adapter', task=task, atoms=[], bonds=[], next_atom_id=0, revision=0, finished=False)
    anchor = case / 'anchor.sdf'
    if anchor.is_file() and anchor.stat().st_size:
        supplier = Chem.SDMolSupplier(str(anchor), sanitize=False, removeHs=False)
        mols = list(supplier)
        if len(mols) != 1 or mols[0] is None or (mols[0].GetNumAtoms() and not mols[0].GetNumConformers()):
            raise ValueError('anchor.sdf must contain exactly one readable molecule with coordinates')
        mol = mols[0]
        conf = mol.GetConformer() if mol.GetNumAtoms() else None
        for a in mol.GetAtoms():
            point = conf.GetAtomPosition(a.GetIdx())
            state['atoms'].append(dict(id=f'a{a.GetIdx()}', element=a.GetSymbol(), formal_charge=a.GetFormalCharge(), xyz=xyz([point.x, point.y, point.z]), fixed=True, aromatic=a.GetIsAromatic(), isotope=a.GetIsotope(), no_implicit=a.GetNoImplicit(), explicit_hs=a.GetNumExplicitHs(), chiral_tag=int(a.GetChiralTag())))
        for b in mol.GetBonds():
            order = b.GetBondTypeAsDouble()
            if order not in (1, 2, 3, 1.5):
                raise ValueError('unsupported anchor bond type')
            state['bonds'].append(dict(a=f'a{b.GetBeginAtomIdx()}', b=f'a{b.GetEndAtomIdx()}', order=order, direction=int(b.GetBondDir()), stereo=int(b.GetStereo()), stereo_atoms=[f'a{i}' for i in b.GetStereoAtoms()]))
        state['next_atom_id'] = len(state['atoms'])
    fixed_ids = [a['id'] for a in state['atoms']]
    if 'fixed_anchor_ids' in task and set(task['fixed_anchor_ids']) != set(fixed_ids):
        raise ValueError('all anchor atoms must be fixed; fixed_anchor_ids must list every anchor ID')
    if not set(task.get('attachment_atom_ids', [])) <= set(fixed_ids):
        raise ValueError('unknown attachment atom ID')
    state['anchor_atoms'] = copy.deepcopy(state['atoms'])
    state['anchor_bonds'] = copy.deepcopy(state['bonds'])
    run.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(protein, run / 'protein.pdb')
    if anchor.is_file():
        shutil.copyfile(anchor, run / 'anchor.sdf')
    state['protein_sha256'] = hashlib.sha256(protein.read_bytes()).hexdigest()
    save(run, state)
    log(run, {'command': 'init', 'case': str(case), 'status': 'ok'})
    return state


def validate_anchor(state):
    by_id = {a['id']: a for a in state['atoms']}
    if any(by_id.get(a['id']) != a for a in state['anchor_atoms']):
        raise ValueError('anchor state integrity check failed')
    fixed = {a['id'] for a in state['anchor_atoms']}
    bonds = [b for b in state['bonds'] if b['a'] in fixed and b['b'] in fixed]
    if bonds != state['anchor_bonds']:
        raise ValueError('anchor bond integrity check failed')


def view(run, state, yaw, pitch):
    import pymol2
    if not math.isfinite(yaw) or not math.isfinite(pitch):
        raise ValueError('view angles must be finite')
    suffix = f"r{state['revision']:04d}_yaw{yaw:g}_pitch{pitch:g}"
    sdf = run / f'candidate_{suffix}.sdf'
    png = run / f'view_{suffix}.png'
    export(state, sdf)
    pm = pymol2.PyMOL()
    # Explicit headless/quiet flags, equivalent to pymol -cq.
    pm.invocation.options.no_gui = 1
    pm.invocation.options.quiet = 1
    with pm:
        cmd = pm.cmd
        cmd.reinitialize()
        cmd.load(str(run / 'protein.pdb'), 'receptor')
        cmd.hide('everything', 'all')
        cmd.show('cartoon', 'receptor')
        cmd.color('gray70', 'receptor')
        if state['atoms']:
            cmd.load(str(sdf), 'candidate')
            cmd.show('sticks', 'candidate')
            cmd.color('cyan', 'candidate and elem C')
            cmd.select('pocket', 'byres (receptor within 6 of candidate)')
            cmd.show('lines', 'pocket')
            cmd.zoom('candidate', buffer=7)
            for index, atom in enumerate(state['atoms'], 1):
                cmd.label(f'candidate and index {index}', repr(atom['id']))
        elif state['task'].get('view_center'):
            cmd.pseudoatom('center', pos=xyz(state['task']['view_center']))
            cmd.zoom('center', buffer=12)
            cmd.delete('center')
        else:
            cmd.zoom('receptor', buffer=2)
        cmd.turn('y', yaw)
        cmd.turn('x', pitch)
        cmd.bg_color('white')
        cmd.set('ray_opaque_background', 1)
        cmd.set('label_color', 'black')
        cmd.set('label_size', 16)
        cmd.png(str(png), width=1200, height=900, dpi=150, ray=1, quiet=1)
    if not png.is_file() or not png.stat().st_size:
        raise RuntimeError('PyMOL did not produce a PNG')
    return {'png': str(png.resolve()), 'sdf': str(sdf.resolve()), 'yaw': yaw, 'pitch': pitch}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('init', 'state', 'view', 'apply', 'finish'):
        p = sub.add_parser(name)
        p.add_argument('--run', required=True, type=Path)
        if name == 'init':
            p.add_argument('--case', required=True, type=Path)
        if name == 'view':
            p.add_argument('--yaw', type=float, default=0)
            p.add_argument('--pitch', type=float, default=0)
        if name == 'apply':
            p.add_argument('--actions', required=True, type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    try:
        if args.command == 'init':
            result = init(args.case, run)
        else:
            state = read(run / 'state.json')
            validate_anchor(state)
            if hashlib.sha256((run / 'protein.pdb').read_bytes()).hexdigest() != state['protein_sha256']:
                raise ValueError('protein integrity check failed')
            if args.command == 'state':
                result = state
            elif args.command == 'apply':
                if state['finished']:
                    raise ValueError('run is finished')
                actions = read(args.actions)
                if not isinstance(actions, list):
                    raise ValueError('actions file must contain a JSON array')
                result = []
                for action in actions:
                    trial = copy.deepcopy(state)
                    try:
                        response = apply_one(trial, action)
                        validate_anchor(trial)
                        trial['revision'] += 1
                        save(run, trial)
                        state = trial
                        event = dict(status='ok', result=response, revision=state['revision'])
                    except Exception as e:
                        event = dict(status='error', error=str(e), revision=state['revision'])
                    log(run, {'command': 'apply', 'action': action, **event})
                    result.append(event)
            elif args.command == 'view':
                result = view(run, state, args.yaw, args.pitch)
                log(run, {'command': 'view', 'status': 'ok', **result})
            else:
                export(state, run / 'candidate.sdf')
                # Finish always renders the submitted raw geometry, including after the last edit.
                result = view(run, state, 0, 0)
                shutil.copyfile(result['png'], run / 'candidate.png')
                state['finished'] = True
                save(run, state)
                result = {'sdf': str(run / 'candidate.sdf'), 'png': str(run / 'candidate.png'), 'revision': state['revision'], 'scored': False}
                log(run, {'command': 'finish', 'status': 'ok', **result})
        print(json.dumps(result, indent=2, allow_nan=False))
        if args.command == 'apply' and any(e['status'] == 'error' for e in result):
            return 2
        return 0
    except Exception as e:
        event = {'command': args.command, 'status': 'error', 'error': str(e)}
        if (run / 'state.json').is_file():
            log(run, event)
        print(json.dumps(event), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
