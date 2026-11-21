#!/usr/bin/env python3
"""Evaluate frozen pilot outputs; never edits a submitted molecule.

This is an evaluation harness, not a molecular design framework. Run with the
project's .molhands-env interpreter. Archived samples have upstream selection.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/astra-pymol-pilot-20261112'
EVAL = RUN / 'evaluation'
SEED = 20261112

def now(): return datetime.now(timezone.utc).isoformat()
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p, obj):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    tmp.replace(p)

def job_dir(j): return EVAL / 'samples' / j['method'] / j['case_id'] / j['sample_id']
def input_path(j): return ROOT / j['sdf']
def binary_columns(config):
    return [m.get('rename_outputs', {}).get(n, n + m.get('rename_suffix', '')).lower().replace(' ', '_')
            for m in config['modules'] for n in m.get('chosen_binary_test_output', [])]

def assert_frozen():
    for s in read(RUN/'submissions_frozen.json')['submissions']:
        assert digest(ROOT/s['candidate']) == s['sha256'], 'Submitted SDF changed'

def prepare():
    import numpy as np
    from vina import Vina
    assert_frozen()
    settings = {
        'frozen_utc': now(), 'receptor': 'Meeko 0.8.0 standard residue templates; rigid cropped pocket; no residue deletion permitted; retain every supplied heavy-atom coordinate.',
        'ligand': 'RDKit sanitization and hydrogen addition at fixed heavy-atom coordinates; Meeko default ligand preparation. No heavy-atom embedding, minimization, protonation-state enumeration, or repair.',
        'vina': {'version': '1.2.7', 'forcefield': 'vina', 'box_size_A': [24,24,24], 'cpu_per_job': 1, 'seed_per_job': SEED, 'exhaustiveness': 8, 'n_poses': 5, 'spacing_A': .375},
        'posebusters': '0.6.5 dock configuration, full_report=True, supplied raw protein and raw ligand; default 50 reference conformers, internal random seed 42. Reference-conformer generation is a post-submission check only.',
        'timeout_seconds_per_job': {'chemistry': 180, 'vina': 240},
        'interpretation': 'Conditional quality of archived generated outputs; not exact published-protocol replication, equal generation-budget comparison, or measured affinity. Vina optimize adjusts pose/torsions, not a full bond-length/angle force-field relaxation.',
    }
    if not (EVAL/'settings.json').exists(): write(EVAL/'settings.json', settings)
    for c in read(RUN/'protocol.json')['cases']:
        cid = c['id']; folder = EVAL/'receptors'/cid; folder.mkdir(parents=True,exist_ok=True)
        pdb = RUN/'inputs'/cid/'protein.pdb'; qt = folder/'receptor.pdbqt'
        if not qt.exists():
            cmd = [sys.executable, '-m', 'meeko.cli.mk_prepare_receptor', '--read_pdb', str(pdb), '-o', str(folder/'receptor'), '-p', '--default_altloc', 'A']
            # Input has only backbone/CB of this remote ARG (12.1-14.7 A
            # from the disclosed center). Meeko cannot type the missing sidechain.
            # Explicit exception recorded before any docking scores were obtained.
            if cid == 'case_002': cmd += ['--delete_residues','A:329']
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            (folder/'prep.log').write_text(p.stdout+'\n'+p.stderr)
            if p.returncode: raise RuntimeError(f'{cid} preparation failed; see prep.log')
        def heavy_coordinates(file, exclude_remote_arg=False):
            rows=[]
            for line in file.read_text().splitlines():
                if not line.startswith(('ATOM  ','HETATM')): continue
                if exclude_remote_arg and line[21]=='A' and line[22:26].strip()=='329': continue
                el=line[76:78].strip() if file.suffix=='.pdb' else line.split()[-1]
                if el in ('H','HD','HS'): continue
                rows.append(tuple(round(float(line[a:b]),3) for a,b in [(30,38),(38,46),(46,54)]))
            return Counter(rows)
        original=heavy_coordinates(pdb, exclude_remote_arg=cid=='case_002'); prepared=heavy_coordinates(qt)
        assert original == prepared, f'{cid}: receptor heavy atoms changed or deleted'
        write(folder/'integrity.json', {'input_sha256':digest(pdb),'pdbqt_sha256':digest(qt),'heavy_atoms':sum(original.values()),'retained_heavy_atom_coordinates_preserved':True,'excluded_incomplete_residues':['A:329'] if cid=='case_002' else []})
        maps=folder/'maps'
        if not (folder/'maps.C_H.map').exists():
            v=Vina(sf_name='vina',cpu=1,seed=SEED,verbosity=0)
            v.set_receptor(str(qt));v.compute_vina_maps(center=c['center'],box_size=[24,24,24],spacing=.375,force_even_voxels=True)
            v.write_maps(map_prefix_filename=str(maps),overwrite=True)
        print(cid,'prepared and verified',flush=True)

def chemistry(j):
    import numpy as np
    from rdkit import Chem
    from rdkit.Chem import Descriptors, QED, rdMolDescriptors
    from rdkit import RDConfig
    sys.path.insert(0, str(Path(RDConfig.RDContribDir)/'SA_Score'))
    import sascorer
    from posebusters import PoseBusters
    p=input_path(j);d=job_dir(j);d.mkdir(parents=True,exist_ok=True)
    out={'started_utc':now(),'status':'ok','chemical_valid':False,'connected':False,'raw_pb_pass':False,'input_sha256':digest(p)}
    assert out['input_sha256']==j['sha256']
    supplier=Chem.SDMolSupplier(str(p),sanitize=False,removeHs=False)
    mols=list(supplier);out['sdf_records']=len(mols)
    if len(mols)!=1 or mols[0] is None:
        out['status']='unreadable_or_multiple_records';return out
    mol=Chem.Mol(mols[0]);out['heavy_atoms']=mol.GetNumHeavyAtoms()
    try:
        Chem.SanitizeMol(mol)
        out['chemical_valid']=True
        out['connected']=len(Chem.GetMolFrags(mol))==1
        out['no_radicals']=all(a.GetNumRadicalElectrons()==0 for a in mol.GetAtoms())
        out['smiles']=Chem.MolToSmiles(Chem.RemoveHs(mol))
        out['qed']=QED.qed(mol);out['sa_score_1_easy_10_hard']=sascorer.calculateScore(mol)
        out['molecular_weight']=Descriptors.MolWt(mol);out['logP']=Descriptors.MolLogP(mol)
        out['rotatable_bonds']=rdMolDescriptors.CalcNumRotatableBonds(mol)
        out['formal_charge']=sum(a.GetFormalCharge() for a in mol.GetAtoms())
    except Exception as e:out['chemical_error']=str(e)
    xyz=np.array(mols[0].GetConformer().GetPositions())
    task=read(RUN/'inputs'/j['case_id']/'task.json')
    out['centroid_distance_A']=float(np.linalg.norm(xyz.mean(0)-np.array(task['view_center'])))
    out['within_astra_size_scope']=12<=out['heavy_atoms']<=40
    out['within_astra_coordinate_bounds']=bool(np.all(xyz>=np.array(task['allowed_bounds']['min'])-.0001) and np.all(xyz<=np.array(task['allowed_bounds']['max'])+.0001))
    pb=PoseBusters(config='dock')
    # Preserve cheap chemical checks even if expensive conformer diagnostics time out.
    # Timeouts are evaluator failures, not evidence of invalid chemistry.
    energy_threads=int(os.environ.get('MOLHANDS_PB_THREADS','0'))
    if energy_threads:
        for module in pb.config['modules']:
            if module['function']=='energy_ratio': module['parameters']['num_threads']=energy_threads
    out['energy_check_threads']=energy_threads
    write(d/'chemistry.json',{**out,'status':'posebusters_in_progress'})
    df=pb.bust(mol_pred=str(p),mol_cond=str(RUN/'inputs'/j['case_id']/'protein.pdb'),full_report=True)
    df.to_csv(d/'posebusters_full.csv')
    values=json.loads(df.to_json(orient='records'))[0]
    write(d/'posebusters_full.json',values)
    out['pb_checks']={k:values.get(k) for k in binary_columns(pb.config)}
    out['raw_pb_pass']=all(x is True for x in out['pb_checks'].values())
    out['pb_failures']=[k for k,v in out['pb_checks'].items() if v is not True]
    out['diagnostics']={k:values.get(k) for k in ['energy_ratio','smallest_distance_protein','num_pairwise_clashes_protein','volume_overlap_protein','number_outlier_angles','number_short_outlier_bonds','number_long_outlier_bonds']}
    assert digest(p)==j['sha256']
    return out

def vina_eval(j):
    import numpy as np
    from rdkit import Chem
    from meeko import MoleculePreparation,PDBQTWriterLegacy,PDBQTMolecule,RDKitMolCreate
    from vina import Vina
    d=job_dir(j);d.mkdir(parents=True,exist_ok=True)
    chem=read(d/'chemistry.json')
    out={'started_utc':now(),'status':'ok','score':None,'min':None,'dock':None,'input_sha256':digest(input_path(j))}
    if 'chemical_valid' not in chem:
        out['status']='chemical_evaluation_unavailable';return out
    if not (chem.get('chemical_valid') and chem.get('connected') and chem.get('no_radicals')):
        out['status']='ineligible_chemical_structure';return out
    mol=Chem.SDMolSupplier(str(input_path(j)),sanitize=True,removeHs=False)[0]
    before=np.array(mol.GetConformer().GetPositions());mol_h=Chem.AddHs(mol,addCoords=True)
    assert np.allclose(before,mol_h.GetConformer().GetPositions()[:len(before)],atol=1e-9)
    prep=MoleculePreparation();setups=prep.prepare(mol_h)
    if len(setups)!=1:raise ValueError('Multiple ligand preparations; no implicit selection permitted')
    pdbqt,ok,msg=PDBQTWriterLegacy.write_string(setups[0],add_index_map=True)
    if not ok:raise ValueError(msg)
    (d/'input.pdbqt').write_text(pdbqt)
    receptor=EVAL/'receptors'/j['case_id']
    v=Vina(sf_name='vina',cpu=1,seed=SEED,verbosity=0)
    v.set_receptor(str(receptor/'receptor.pdbqt'))
    v.set_ligand_from_string(pdbqt)
    # Compute in-process: this Vina build aborts in score() when a rigid
    # receptor is combined with load_maps() and default explicit refinement.
    center=read(RUN/'inputs'/j['case_id']/'task.json')['view_center']
    v.compute_vina_maps(center=center,box_size=[24,24,24],spacing=.375,force_even_voxels=True)
    out['score']=float(v.score()[0])
    write(d/'vina.json',{**out,'status':'scoring_in_progress'})
    out['min']=float(v.optimize()[0])
    v.write_pose(str(d/'min.pdbqt'),overwrite=True)
    write(d/'vina.json',{**out,'status':'docking_in_progress'})
    # Restart from the submitted pose; Min is not silently fed into Dock.
    v.set_ligand_from_string(pdbqt)
    v.dock(exhaustiveness=8,n_poses=5)
    out['dock']=float(v.energies(n_poses=1)[0,0])
    dock=v.poses(n_poses=1)
    (d/'dock.pdbqt').write_text(dock)
    # Export evaluator-produced poses separately. They never replace raw submissions.
    for name in ['min','dock']:
        try:
            qs=PDBQTMolecule((d/(name+'.pdbqt')).read_text(),skip_typing=True)
            ms=RDKitMolCreate.from_pdbqt_mol(qs)
            if len(ms)!=1 or ms[0] is None:raise ValueError('Expected one reconstructed ligand')
            with Chem.SDWriter(str(d/(name+'.sdf'))) as w:w.write(ms[0])
        except Exception as e:out[name+'_export_error']=str(e)
    assert digest(input_path(j))==j['sha256']
    return out

def one(index,kind):
    j=read(EVAL/'jobs.json')[index];d=job_dir(j);d.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    try:out=chemistry(j) if kind=='chemistry' else vina_eval(j)
    except Exception as e:
        existing=read(d/(kind+'.json')) if (d/(kind+'.json')).exists() else {}
        out={**existing,'status':'error','error':str(e),'traceback':traceback.format_exc()}
    out['elapsed_seconds']=round(time.monotonic()-start,3);out['completed_utc']=now()
    write(d/(kind+'.json'),out)

def all_jobs(kind,workers):
    assert_frozen();jobs=read(EVAL/'jobs.json');timeout=180 if kind=='chemistry' else 240
    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
    def run(i):
        j=jobs[i];d=job_dir(j);d.mkdir(parents=True,exist_ok=True)
        dest=d/(kind+'.json')
        if dest.exists() and read(dest).get('completed_utc'):return i,'cached'
        command=[sys.executable,str(Path(__file__).resolve()),'--job',str(i),'--kind',kind]
        try:
            with (d/(kind+'.stdout.txt')).open('w') as o,(d/(kind+'.stderr.txt')).open('w') as e:
                p=subprocess.run(command,stdout=o,stderr=e,env=env,timeout=timeout)
            if p.returncode or not dest.exists():
                old=read(dest) if dest.exists() else {}
                write(dest,{**old,'status':'worker_failed','returncode':p.returncode,'completed_utc':now()})
        except subprocess.TimeoutExpired:
            old=read(dest) if dest.exists() else {}
            write(dest,{**old,'status':'timeout','timeout_seconds':timeout,'completed_utc':now()})
        return i,read(dest)['status']
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures=[ex.submit(run,i) for i in range(len(jobs))]
        for count,f in enumerate(as_completed(futures),1):
            i,status=f.result();j=jobs[i]
            print(f'{kind} {count}/{len(jobs)} {j["method"]} {j["case_id"]} {j["sample_id"]}: {status}',flush=True)
    assert_frozen()

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--prepare',action='store_true');ap.add_argument('--all',action='store_true');ap.add_argument('--job',type=int);ap.add_argument('--kind',choices=['chemistry','vina'],default='chemistry');ap.add_argument('--workers',type=int,default=4);a=ap.parse_args()
    if a.prepare:prepare()
    elif a.all:all_jobs(a.kind,a.workers)
    elif a.job is not None:one(a.job,a.kind)
    else:ap.error('Choose --prepare, --all, or --job')

if __name__=='__main__':main()
