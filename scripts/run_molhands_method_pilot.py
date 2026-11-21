#!/usr/bin/env python3
"""Small-budget MolHands executor. Chemical/spatial proposals come from the LLM.

No learned molecular generator, ligand retrieval, or global docking is used.
Input coordinates, tool-adjusted coordinates, feedback and rollback states are
kept separately. This pilot refines five existing molecules, not de novo tasks.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
OLD=ROOT/'runs/astra-pymol-pilot-20261112'
RUN=ROOT/'runs/molhands-method-pilot-20261112'
CASES=[f'case_{i:03d}' for i in range(1,6)]

def now():return datetime.now(timezone.utc).isoformat()
def read(p):return json.loads(Path(p).read_text())
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp')
    tmp.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+'\n');tmp.replace(p)
def progress(message):
    n=len(list((RUN/'candidates').glob('*/*/result.json')))+len(list((RUN/'final').glob('*/evaluation.json')))
    write(RUN/'progress.json',{'time_utc':now(),'completed':n,'total':25,'message':message})
def science():
    global np,Chem,AllChem,QED,PoseBusters,minimize,Vina,MoleculePreparation,PDBQTWriterLegacy
    import numpy as np
    from rdkit import Chem
    from rdkit.Chem import AllChem,QED
    from posebusters import PoseBusters
    from scipy.optimize import minimize
    from vina import Vina
    from meeko import MoleculePreparation,PDBQTWriterLegacy

def load_mol(p):
    m=Chem.SDMolSupplier(str(p),removeHs=True)[0]
    if m is None:raise ValueError('Cannot read molecule')
    for i,a in enumerate(m.GetAtoms()):a.SetAtomMapNum(i+1)
    return m
def save_mol(p,m):
    with Chem.SDWriter(str(p)) as w:w.write(m)
def graph(m):
    x=Chem.Mol(m)
    for a in x.GetAtoms():a.SetAtomMapNum(0)
    return Chem.MolToSmiles(x)
def coordinates(m):return np.array(m.GetConformer().GetPositions(),dtype=float)
def place(m,xyz):
    out=Chem.Mol(m)
    for i,p in enumerate(xyz):out.GetConformer().SetAtomPosition(i,p.tolist())
    return out
def protein(cid):
    out={};pt=Chem.GetPeriodicTable()
    for line in (OLD/'inputs'/cid/'protein.pdb').read_text().splitlines():
        if not line.startswith(('ATOM  ','HETATM')):continue
        element=line[76:78].strip()
        if element in ('','H'):continue
        key=line[21]+':'+line[22:26].strip()+':'+line[12:16].strip()
        out[key]={'xyz':np.array([float(line[a:b]) for a,b in [(30,38),(38,46),(46,54)]]),'element':element,'radius':pt.GetRvdw(element),'residue':line[17:20]}
    return out

def prepare_qt(m):
    mh=Chem.AddHs(m,addCoords=True);setups=MoleculePreparation().prepare(mh)
    if len(setups)!=1:raise ValueError('Expected one ligand preparation')
    qt,ok,msg=PDBQTWriterLegacy.write_string(setups[0],add_index_map=True)
    if not ok:raise ValueError(msg)
    return qt

class Scorer:
    def __init__(self,cid):
        self.v=Vina(sf_name='vina',cpu=1,seed=20261112,verbosity=0)
        self.v.set_receptor(str(OLD/'evaluation/receptors'/cid/'receptor.pdbqt'))
        center=read(OLD/'inputs'/cid/'task.json')['view_center']
        # Initialize all maps in-process; load_maps()+refinement aborts in this build.
        self.v.compute_vina_maps(center=center,box_size=[24,24,24],spacing=.375,force_even_voxels=True)
    def score(self,m):
        self.v.set_ligand_from_string(prepare_qt(m));return float(self.v.score()[0])

def pb_check(m,cid,full=False):
    config=copy.deepcopy(PoseBusters(config='dock').config)
    if not full:config['modules']=[x for x in config['modules'] if x['function']!='energy_ratio']
    else:
        for x in config['modules']:
            if x['function']=='energy_ratio':x['parameters']['num_threads']=1
    pb=PoseBusters(config=config)
    df=pb.bust(mol_pred=m,mol_cond=str(OLD/'inputs'/cid/'protein.pdb'),full_report=True)
    vals=json.loads(df.to_json(orient='records'))[0]
    names=[x.get('rename_outputs',{}).get(k,k+x.get('rename_suffix','')).lower().replace(' ','_') for x in config['modules'] for k in x.get('chosen_binary_test_output',[])]
    checks={k:vals.get(k) for k in names}
    return {'pass':all(v is True for v in checks.values()),'checks':checks,'failed':[k for k,v in checks.items() if v is not True],'full_values':vals,'includes_energy_check':full}

def execute(parent,seed,action,prot):
    m=Chem.Mol(parent)
    for edit in action.get('mutations',[]):
        atom=m.GetAtomWithIdx(edit['atom']);atom.SetAtomicNum(Chem.GetPeriodicTable().GetAtomicNumber(edit['element']))
        atom.SetFormalCharge(edit.get('formal_charge',0));atom.SetNumRadicalElectrons(0);atom.SetNumExplicitHs(0);atom.SetNoImplicit(False)
    Chem.SanitizeMol(m)
    if len(Chem.GetMolFrags(m))!=1 or any(a.GetNumRadicalElectrons() for a in m.GetAtoms()):raise ValueError('Rejected chemical proposal')
    assert m.GetNumHeavyAtoms()==seed.GetNumHeavyAtoms()
    start=coordinates(m)+np.array(action.get('translation',[0,0,0]));m=place(m,start)
    mh=Chem.AddHs(m,addCoords=True);x0=coordinates(mh);n=m.GetNumAtoms();seed_xyz=coordinates(seed)
    if np.any(np.abs(start-seed_xyz)>3.0001):raise ValueError('Proposal outside global coordinate bounds')
    props=AllChem.MMFFGetMoleculeProperties(mh)
    if props is None:raise ValueError('MMFF parameters unavailable')
    ff=AllChem.MMFFGetMoleculeForceField(mh,props);ff.Initialize()
    pxyz=np.array([v['xyz'] for v in prot.values()]);pr=np.array([v['radius'] for v in prot.values()])
    lr=np.array([Chem.GetPeriodicTable().GetRvdw(a.GetAtomicNum()) for a in m.GetAtoms()]);cutoff=.9*(lr[:,None]+pr[None,:])
    goals=action['goals'];targets=[prot[g['protein_atom']]['xyz'] for g in goals]
    def external(x):
        diff=x[:n,None,:]-pxyz[None,:,:];dist=np.sqrt(np.sum(diff*diff,axis=-1)+1e-12)
        overlap=np.maximum(cutoff-dist,0);e=50*float(np.sum(overlap**2));g=np.zeros_like(x)
        g[:n]+=np.sum((-100*overlap/dist)[:,:,None]*diff,axis=1)
        for goal,target in zip(goals,targets):
            i=goal['atom'];v=x[i]-target;d=float(np.linalg.norm(v))+1e-12;err=d-goal['distance']
            e+=8*err*err;g[i]+=16*err*v/d
        delta=x[:n]-start;e+=.05*float(np.sum(delta*delta));g[:n]+=.1*delta
        return e,g
    lo=np.maximum(start-1.5,seed_xyz-3);hi=np.minimum(start+1.5,seed_xyz+3)
    fixed=action.get('fixed_atoms',[])
    for i in fixed:lo[i]=hi[i]=coordinates(parent)[i]
    # A rigid translation first handles a soft collective motion without stretching bonds.
    def rigid(t):
        x=x0+t;e,g=external(x);return e,g.sum(0)
    rbounds=[(float(np.max(lo[:,i]-x0[:n,i])),float(np.min(hi[:,i]-x0[:n,i]))) for i in range(3)]
    if fixed:rigid_result=None;xr=x0.copy()
    else:
        rigid_result=minimize(rigid,np.zeros(3),jac=True,method='L-BFGS-B',bounds=rbounds,options={'maxiter':40,'maxfun':80,'ftol':1e-8})
        xr=x0+rigid_result.x
    def objective(flat):
        x=flat.reshape((-1,3));e,g=external(x);v=flat.tolist()
        return e+ff.CalcEnergy(v),g.ravel()+np.array(ff.CalcGrad(v))
    # Check the custom analytic gradient before trusting any optimization result.
    probe=xr.ravel().copy();_,analytic=objective(probe);gradient_errors=[]
    for idx in [0,n*3//2,len(probe)-1]:
        xp=probe.copy();xm=probe.copy();xp[idx]+=1e-5;xm[idx]-=1e-5
        numeric=(objective(xp)[0]-objective(xm)[0])/2e-5
        gradient_errors.append(abs(numeric-analytic[idx]))
        if not np.isclose(numeric,analytic[idx],atol=1e-3,rtol=1e-4):raise ValueError('Executor gradient check failed')
    lower=np.vstack([lo,xr[n:]-2.5]);upper=np.vstack([hi,xr[n:]+2.5])
    result=minimize(objective,xr.ravel(),jac=True,method='L-BFGS-B',bounds=list(zip(lower.ravel(),upper.ravel())),options={'maxiter':100,'maxfun':160,'ftol':1e-8,'gtol':1e-4})
    xyz=result.x.reshape((-1,3));out=place(m,xyz[:n])
    assert graph(out)==graph(m)
    assert np.all(xyz[:n]>=lo-1e-6) and np.all(xyz[:n]<=hi+1e-6)
    for i in fixed:assert np.max(np.abs(xyz[i]-coordinates(parent)[i]))<1e-8
    goal_results=[{**g,'actual_distance':float(np.linalg.norm(xyz[g['atom']]-target))} for g,target in zip(goals,targets)]
    for g in goal_results:g['within_0_35_A']=abs(g['actual_distance']-g['distance'])<=.35
    energy=float(ff.CalcEnergy(result.x.tolist()))
    vacuum=place(mh,xyz);vprops=AllChem.MMFFGetMoleculeProperties(vacuum);vff=AllChem.MMFFGetMoleculeForceField(vacuum,vprops)
    relax_status=vff.Minimize(maxIts=200);reference=float(vff.CalcEnergy())
    return out,{'graph_before':graph(parent),'graph_after':graph(out),'goals':goal_results,'mean_goal_error':float(np.mean([abs(g['actual_distance']-g['distance']) for g in goal_results])),
                'mmff_energy':energy,'same_graph_local_relaxation_energy':reference,'relaxation_penalty':max(0,energy-reference),'vacuum_relax_converged':relax_status==0,
                'optimizer_converged':bool(result.success),'optimizer_message':str(result.message),'iterations':int(result.nit),'function_evaluations':int(result.nfev),
                'gradient_check_max_error':float(max(gradient_errors)),
                'rigid_iterations':int(rigid_result.nit) if rigid_result is not None else 0,'max_axis_move_from_seed':float(np.max(np.abs(xyz[:n]-seed_xyz))),
                'graph_preserved_by_optimizer':True,'bounds_pass':True,'fixed_atoms':fixed,'raw_action_coordinates':start.tolist(),'optimized_coordinates':xyz[:n].tolist()}

def render(cid,m,path):
    import pymol2
    pm=pymol2.PyMOL();pm.invocation.options.no_gui=1;pm.invocation.options.quiet=1
    with pm:
        c=pm.cmd;c.load(str(OLD/'inputs'/cid/'protein.pdb'),'protein');c.load(str(path.with_suffix('.sdf')),'candidate');c.hide('everything')
        c.show('cartoon','protein');c.color('gray75','protein');c.show('lines','byres (protein within 5 of candidate)');c.show('sticks','candidate');c.color('cyan','candidate and elem C')
        c.zoom('candidate',buffer=6);c.turn('y',30);c.turn('x',20);c.bg_color('white');c.png(str(path),width=1000,height=750,ray=1,quiet=1)

def round_run(number):
    proposals=read(RUN/f'round{number}_actions.json');outputs=[]
    for cid in CASES:
        seed=load_mol(OLD/'astra'/cid/'candidate.sdf');prot=protein(cid);scorer=Scorer(cid)
        for branch in ['a','b']:
            ident=f'r{number}_{branch}';d=RUN/'candidates'/cid/ident;d.mkdir(parents=True,exist_ok=True)
            action=proposals[cid][branch];parent_path=OLD/'astra'/cid/'candidate.sdf' if number==1 else RUN/'candidates'/cid/f'r{number-1}_{branch}'/'candidate.sdf'
            if not parent_path.exists():parent_path=OLD/'astra'/cid/'candidate.sdf'
            parent=load_mol(parent_path);started=time.monotonic()
            result={'case':cid,'candidate':ident,'started_utc':now(),'action':action,'parent':str(parent_path),'status':'ok'}
            try:
                m,info=execute(parent,seed,action,prot);save_mol(d/'candidate.sdf',m);save_mol(d/'action_before_geometry.sdf',place(m,np.array(info.pop('raw_action_coordinates'))))
                result.update(info);result['score']=scorer.score(m);result['qed']=QED.qed(m);result['fast_geometry']=pb_check(m,cid,False)
                result['feasible']=result['fast_geometry']['pass'] and result['bounds_pass'];result['heavy_atoms']=m.GetNumHeavyAtoms()
                render(cid,m,d/'candidate.png')
            except Exception as e:result.update(status='error',error=str(e),feasible=False)
            result['elapsed_seconds']=time.monotonic()-started;result['completed_utc']=now();write(d/'result.json',result);outputs.append(result)
            progress(f'第 {number} 轮：{cid}/{branch} 已完成')
            print(json.dumps({k:result.get(k) for k in ['case','candidate','status','score','feasible','mean_goal_error','relaxation_penalty','error']},ensure_ascii=False),flush=True)
    write(RUN/f'round{number}_feedback.json',outputs)

def finalize():
    all_results=[]
    for cid in CASES:
        candidates=[]
        for d in sorted((RUN/'candidates'/cid).glob('r*')):
            x=read(d/'result.json')
            if x.get('feasible'):
                x['path']=str(d/'candidate.sdf');candidates.append(x)
        # Retain a valid input as an explicit rollback option; no fresh attempt is hidden.
        old=read(OLD/'evaluation/samples/astra'/cid/'candidate/vina.json')
        candidates.append({'candidate':'rollback_seed','score':old['score'],'relaxation_penalty':0,'mean_goal_error':999,'path':str(OLD/'astra'/cid/'candidate.sdf'),'feasible':True})
        metrics=['score','relaxation_penalty','mean_goal_error']
        front=[a for a in candidates if not any(all(b[k]<=a[k] for k in metrics) and any(b[k]<a[k] for k in metrics) for b in candidates if b is not a)]
        front.sort(key=lambda a:(a['score'],a['relaxation_penalty'],a['candidate']))
        d=RUN/'final'/cid;d.mkdir(parents=True,exist_ok=True);scorer=Scorer(cid);attempts=[];selected=None
        for x in front:
            m=load_mol(Path(x['path']));full=pb_check(m,cid,True);attempts.append({'candidate':x['candidate'],'full_geometry_pass':full['pass'],'failed':full['failed']})
            if full['pass']:selected=x;break
        if selected is None:
            write(d/'evaluation.json',{'case':cid,'status':'no_qualified_candidate','attempts':attempts});progress(f'{cid} 无合格候选');continue
        save_mol(d/'candidate.sdf',m);render(cid,m,d/'candidate.png')
        score=scorer.score(m);scorer.v.set_ligand_from_string(prepare_qt(m));minimum=float(scorer.v.optimize()[0]);scorer.v.write_pose(str(d/'evaluation_min.pdbqt'),overwrite=True)
        result={'case':cid,'status':'ok','selected':selected['candidate'],'score':score,'min':minimum,'heavy_atoms':m.GetNumHeavyAtoms(),'smiles':graph(m),
                'qed':QED.qed(m),'posebusters':full,'selection_candidates':[x['candidate'] for x in front],'final_checks':attempts,
                'goals':selected.get('goals',[]),'prior_score':old['score'],'prior_min':old['min'],'score_change':score-old['score'],'min_change':minimum-old['min'],
                'submission_sha256':hashlib.sha256((d/'candidate.sdf').read_bytes()).hexdigest(),'completed_utc':now()}
        write(d/'evaluation.json',result);all_results.append(result);progress(f'{cid} 最终评价完成')
        print(json.dumps({k:result[k] for k in ['case','selected','score','min','prior_score','score_change']},ensure_ascii=False),flush=True)
    write(RUN/'evaluation_summary.json',{'created_utc':now(),'results':all_results,'protocol':read(RUN/'protocol.json')})

def watch():
    try:
        while True:
            x=read(RUN/'progress.json');n=x['completed'];total=x['total'];bar='█'*int(24*n/total)+'░'*(24-int(24*n/total))
            print(f'\r\033[K{datetime.now():%H:%M:%S} [{bar}] {n}/{total}  {x["message"]}',end='',flush=True)
            if n>=total:print();break
            time.sleep(3)
    except KeyboardInterrupt:print('\n仅停止查看进度。')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',choices=['round1','round2','finalize','watch']);a=p.parse_args()
    if a.command=='watch':watch()
    else:
        science()
        if a.command=='finalize':finalize()
        else:round_run(int(a.command[-1]))
