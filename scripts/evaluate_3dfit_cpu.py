#!/usr/bin/env python3
"""Evaluate raw PyMOL output with unchanged pinned 3D-Fit CPU reward code.
AST extraction avoids eager GPU-only imports; selected function bodies are unchanged.
No generated molecule repair, minimization, alignment, or docking is performed.
"""
from __future__ import annotations
import argparse, ast, collections, csv, hashlib, json, pathlib, sys, types, typing
import numpy as np
import pandas as pd
from rdkit import Chem
from rdkit.Chem import QED
from rdkit.Chem.rdMolDescriptors import CalcExactMolWt, CalcNumLipinskiHBD, CalcNumLipinskiHBA, CalcCrippenDescriptors, CalcTPSA, DoubleCubicLatticeVolume
from scipy.optimize import linear_sum_assignment
from pmapper.pharmacophore import Pharmacophore as PH4
from posebusters import PoseBusters
from yaml import safe_load
from prepare_3dfit_pymol_only import load_official_conditions
ROOT=pathlib.Path(__file__).resolve().parents[1]
REPO=ROOT/'external/research-bench-3d-fit';PKG=REPO/'bench_3d_fit'
sys.path.append('/private/tmp/molhands-bench-inspect-env/lib/python3.12/site-packages')
def extract(path,names,ns):
 tree=ast.parse(path.read_text());chosen=[]
 for node in tree.body:
  name=getattr(node,'name',None)
  if isinstance(node,ast.Assign):name=getattr(node.targets[0],'id',None)
  if name in names:chosen.append(node)
 if len(chosen)!=len(names):raise ValueError(f'Missing definitions in {path}')
 exec(compile(ast.Module(body=chosen,type_ignores=[]),str(path),'exec'),ns)
def official_rewards():
 cond=load_official_conditions(REPO)
 ns=dict(globals());ns.update(vars(typing));ns.update(defaultdict=collections.defaultdict,Path=pathlib.Path,GenerationConditions=cond,__file__=str(PKG/'reward/rewards.py'))
 extract(PKG/'reward/base.py',{'RewardFunction'},ns)
 extract(PKG/'reward/utils.py',{'_PH4_CODE_TO_NAME','_PH4_INFEASIBLE_COST','_pharmacophore_features_by_name','score_pharmacophore_points'},ns)
 extract(PKG/'reward/rewards.py',{'DescriptorsReward','PoseBustersReward','PharmacophoreReward'},ns)
 return cond, {k:ns[v]() for k,v in [('descriptors','DescriptorsReward'),('posebusters','PoseBustersReward'),('pharmacophore','PharmacophoreReward')]}
def clean(x):
 if isinstance(x,dict):return {k:clean(v) for k,v in x.items()}
 if isinstance(x,list):return [clean(v) for v in x]
 if isinstance(x,np.generic):return x.item()
 return x

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',type=pathlib.Path,required=True);p.add_argument('--reference-control',action='store_true');a=p.parse_args();run=a.run.resolve()
 manifest=json.loads((run/'manifest.json').read_text());cond,rewards=official_rewards()
 frames={ds:pd.read_parquet(REPO/f'data/test_sets/{ds}.parquet') for ds in ['crossdocked','plinder']}
 results=[]
 for task in manifest['tasks']:
  directory=run/'outputs'/task['task_id'];status=directory/'run_status.json'
  if not a.reference_control and not status.exists():continue
  row=frames[task['dataset']].iloc[task['row_index']];c=cond.from_test_row(row)
  r={k:task[k] for k in ['task_id','dataset','row_index']};r['evaluation_errors']={}
  if a.reference_control:
   mol=c.seed_molecule;r['generation_status']='reference_control'
  else:
   r['generation_status']=json.loads(status.read_text())['status'];path=directory/'candidate.sdf'
   mol=Chem.MolFromMolBlock(path.read_text(),sanitize=True,removeHs=False) if path.exists() else None
  r['parsed']=mol is not None and mol.GetNumConformers()==1 and mol.GetNumAtoms()>0
  if r['parsed']:
   for name,reward in rewards.items():
    try:r[name]=clean({k:v[0] for k,v in reward.compute([mol],c).items()})
    except Exception as exc:r['evaluation_errors'][name]=str(exc)
  results.append(r)
  if a.reference_control:break
 summary={'scope':'Raw structures only; no UniDock or optimized results. Sampled subset, not full Table 3 reproduction.','planned_tasks':len(manifest['tasks']),'completed_tasks':len(results),'model':'gpt-6-astra','reasoning_effort':'medium','groups':{}}
 metrics={'parsed':('parsed',),'ro5':('descriptors','ro5_passed'),'pb_intra':('posebusters','intramolecular_passed'),'pb_inter':('posebusters','intermolecular_passed'),'pharmacophore_sr':('pharmacophore','passed')}
 for group in ['all','crossdocked','plinder']:
  rows=[r for r in results if group=='all' or r['dataset']==group];g={'n_completed':len(rows),'generation_statuses':dict(collections.Counter(r['generation_status'] for r in rows))}
  for label,keys in metrics.items():
   passed=unknown=0
   for r in rows:
    if r['generation_status']=='infrastructure_error':unknown+=1;continue
    if not r['parsed']:continue
    val=r
    for key in keys:val=val.get(key) if isinstance(val,dict) else None
    if val is None:unknown+=1
    else:passed+=bool(val)
   g[label]={'passed':passed,'denominator_completed':len(rows),'unknown':unknown,'pass_fraction':passed/len(rows) if rows and not unknown else None}
  nh=[r['descriptors']['nheavy'] for r in rows if 'descriptors' in r];g['nheavy']={'n':len(nh),'mean':float(np.mean(nh)) if nh else None,'median':float(np.median(nh)) if nh else None}
  summary['groups'][group]=g
 provenance={'source_commit':manifest['benchmark']['commit'],'unchanged_ast_definitions':True,'sources_sha256':{f:hashlib.sha256((PKG/f).read_bytes()).hexdigest() for f in ['reward/base.py','reward/rewards.py','reward/utils.py','configs/posebusters.yml']},'rdkit':Chem.rdBase.rdkitVersion,'no_coordinate_postprocessing':True}
 suffix='reference_control' if a.reference_control else 'cpu_evaluation'
 (run/f'{suffix}.json').write_text(json.dumps({'summary':summary,'provenance':provenance,'results':results},ensure_ascii=False,indent=2)+'\n')
 if not a.reference_control:
  flat=[]
  for r in results:
   v={k:r[k] for k in ['task_id','dataset','row_index','generation_status','parsed']}
   for label,keys in metrics.items():
    val=r
    for key in keys:val=val.get(key) if isinstance(val,dict) else None
    v[label]=None if r['generation_status']=='infrastructure_error' else (val if r['parsed'] else False)
   v['nheavy']=r.get('descriptors',{}).get('nheavy');v['evaluation_errors']=json.dumps(r['evaluation_errors'])
   flat.append(v)
  if flat:
   with (run/'cpu_results.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(flat[0]));w.writeheader();w.writerows(flat)
 print(json.dumps(summary,ensure_ascii=False))
 if any(r['evaluation_errors'] for r in results):print('Evaluation errors:',[(r['task_id'],r['evaluation_errors']) for r in results if r['evaluation_errors']])
if __name__=='__main__':main()
