#!/usr/bin/env python3
"""Post-submission, raw-coordinate evaluation. Never returns scores to design agents."""
import argparse, hashlib, importlib.metadata, json
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
from rdkit import Chem
from rdkit.Chem import Descriptors, QED
from posebusters import PoseBusters

ROOT=Path(__file__).resolve().parents[1]
RUNS=ROOT/'runs/astra-smoke-20261111'
PAIRS={'fragment_001':'case_001','fragment_002':'case_002','denovo_001':'case_003'}

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
def binary_columns(config):
 out=[]
 for module in config['modules']:
  for name in module.get('chosen_binary_test_output',[]):
   out.append(module.get('rename_outputs',{}).get(name,name+module.get('rename_suffix','')).lower().replace(' ','_'))
 return out

def evaluate(run_id, refresh=False):
 p=RUNS/run_id; case=ROOT/'data/smoke/cases'/PAIRS[run_id]
 report={'run_id':run_id,'case_id':PAIRS[run_id],'task':'de_novo' if run_id.startswith('denovo') else 'derived_fragment_growing','submitted':False,'qualifying_raw_output':False}
 logs=[json.loads(l) for l in (p/'actions.jsonl').read_text().splitlines()] if (p/'actions.jsonl').exists() else []
 actions=[x for x in logs if x.get('command')=='apply' and 'action' in x]
 report['counts']={'edit_actions':len(actions),'failed_edit_actions':sum(x.get('status')!='ok' for x in actions),'view_commands':sum(x.get('command')=='view' for x in logs),'finish_commands':sum(x.get('command')=='finish' for x in logs)}
 state=json.loads((p/'state.json').read_text()) if (p/'state.json').exists() else {}
 sdf=p/'candidate.sdf'
 if not state.get('finished') or not sdf.exists():
  report['status']='interrupted_or_pending_without_submission'
  return report
 report['submitted']=True
 before=digest(sdf)
 report['candidate_sha256']=before
 raw=Chem.SDMolSupplier(str(sdf),sanitize=False,removeHs=False)[0]
 if raw is None:
  report['status']='unreadable_submission';return report
 mol=Chem.Mol(raw)
 try:Chem.SanitizeMol(mol);report['chemical_validity']=True
 except Exception as e:report['chemical_validity']=False;report['chemical_error']=str(e)
 positions=np.array(raw.GetConformer().GetPositions())
 task=json.loads((case/'task.json').read_text());center=np.array(task['view_center'])
 report['heavy_atoms']=raw.GetNumHeavyAtoms()
 anchor=Chem.SDMolSupplier(str(case/'anchor.sdf'),removeHs=False)[0] if (case/'anchor.sdf').exists() else None
 n_anchor=anchor.GetNumAtoms() if anchor is not None else 0
 report['added_heavy_atoms']=report['heavy_atoms']-(anchor.GetNumHeavyAtoms() if anchor else 0)
 checks={'single_connected_component':len(Chem.GetMolFrags(raw))==1,'size':12<=report['heavy_atoms']<=24 if anchor is None else report['heavy_atoms']<=24 and report['added_heavy_atoms']>=3,'centroid_in_pocket':float(np.linalg.norm(positions.mean(0)-center))<=6.0,'allowed_elements':all(a.GetSymbol() in task['allowed_elements'] for a in raw.GetAtoms()),'protein_unchanged':digest(p/'protein.pdb')==digest(case/'protein.pdb')}
 report['centroid_distance_angstrom']=float(np.linalg.norm(positions.mean(0)-center))
 if anchor is not None:
  delta=float(np.max(np.linalg.norm(positions[:n_anchor]-anchor.GetConformer().GetPositions(),axis=1))) if raw.GetNumAtoms()>=n_anchor else None
  report['anchor_max_displacement_angstrom']=delta
  checks['anchor_coordinates']=delta is not None and delta<=0.001
  # Stable workbench IDs preserve anchor prefix; normalized aromatic representation.
  anchor_atoms_ok=mol.GetNumAtoms()>=n_anchor and all((a.GetAtomicNum(),a.GetFormalCharge(),int(a.GetChiralTag()))==(mol.GetAtomWithIdx(a.GetIdx()).GetAtomicNum(),mol.GetAtomWithIdx(a.GetIdx()).GetFormalCharge(),int(mol.GetAtomWithIdx(a.GetIdx()).GetChiralTag())) for a in anchor.GetAtoms())
  def bonds(m,n):return {(min(b.GetBeginAtomIdx(),b.GetEndAtomIdx()),max(b.GetBeginAtomIdx(),b.GetEndAtomIdx())):b.GetBondTypeAsDouble() for b in m.GetBonds() if b.GetBeginAtomIdx()<n and b.GetEndAtomIdx()<n}
  checks['anchor_graph']=anchor_atoms_ok and bonds(anchor,n_anchor)==bonds(mol,n_anchor)
  permitted=set(task.get('attachment_atom_ids',[]))
  checks['attachment_sites']=all(f'a{min(b.GetBeginAtomIdx(),b.GetEndAtomIdx())}' in permitted for b in raw.GetBonds() if (b.GetBeginAtomIdx()<n_anchor)!=(b.GetEndAtomIdx()<n_anchor))
 bounds=task['allowed_bounds']
 checks['coordinate_bounds']=bool(np.all(positions[n_anchor:]>=np.array(bounds['min'])-0.0001) and np.all(positions[n_anchor:]<=np.array(bounds['max'])+0.0001))
 report['task_checks']=checks
 report['task_constraints_pass']=all(checks.values())
 if report['chemical_validity']:
  report['smiles']=Chem.MolToSmiles(mol)
  report['properties']={'molecular_weight':Descriptors.MolWt(mol),'logP':Descriptors.MolLogP(mol),'QED':QED.qed(mol)}
 pb=PoseBusters(config='dock')
 cache=p/'posebusters.json'
 if refresh or not cache.exists():
  df=pb.bust(mol_pred=str(sdf),mol_cond=str(p/'protein.pdb'),full_report=True)
  df.to_csv(p/'posebusters_full.csv')
  values=json.loads(df.to_json(orient='records'))[0]
  write(cache,{'version':importlib.metadata.version('posebusters'),'candidate_sha256':before,'checks':values})
  write(p/'posebusters_config.json',pb.config)
 else:
  cached=json.loads(cache.read_text())
  if cached.get('candidate_sha256',before)!=before:raise ValueError('cached candidate hash mismatch')
  values=cached['checks']
 report['posebusters_checks']={name:values.get(name) for name in binary_columns(pb.config)}
 report['posebusters_all_configured_checks_pass']=all(v is True for v in report['posebusters_checks'].values())
 report['posebusters_failed_or_missing']=[k for k,v in report['posebusters_checks'].items() if v is not True]
 report['diagnostics']={name:values.get(name) for name in ['energy_ratio','smallest_distance_protein','num_pairwise_clashes_protein','volume_overlap_protein','number_outlier_angles','number_short_outlier_bonds','number_long_outlier_bonds']}
 report['status']='evaluated'
 report['qualifying_raw_output']=report['chemical_validity'] and report['task_constraints_pass'] and report['posebusters_all_configured_checks_pass']
 if digest(sdf)!=before:raise RuntimeError('evaluator altered raw candidate')
 write(p/'evaluation.json',report)
 return report

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--refresh',action='store_true');args=parser.parse_args()
 results=[evaluate(run_id,args.refresh) for run_id in PAIRS]
 out={'evaluated_utc':datetime.now(timezone.utc).isoformat(),'model_requested':'gpt-6-astra','model_evidence':'explicit collaboration model configuration; backend snapshot, tokens and monetary cost unavailable','versions':{x:importlib.metadata.version(x) for x in ['rdkit','posebusters','numpy']},'denominator_started_attempts':3,'independent_pockets':2,'submitted':sum(x['submitted'] for x in results),'qualifying_raw_outputs':sum(x['qualifying_raw_output'] for x in results),'results':results,'boundaries':['Small smoke test, not an estimate of benchmark performance.','The two fragment masks are derived, not the official CBGBench fragment benchmark.','Fixed anchors retain reference geometry; only 3 new atoms were required in fragment tasks.','PyMOL renders; RDKit adapter executes graph and coordinate commands deterministically.','PoseBusters uses internal reference conformers for post-submission energy checks; submitted SDF coordinates are not changed.','No Vina Score/Min/Dock, target-dependence controls, dedicated-model baseline or measured binding affinity in this report.','De novo trajectory was resumed by a fresh explicitly configured Astra agent after external interruption; not an uninterrupted trajectory.','No-reference checks: mol_true_loaded=false in full diagnostics is expected; it is not a selected dock-configuration pass/fail check.','Absent water/cofactor checks and absent ring motifs do not provide positive evidence for those interactions.']}
 write(RUNS/'evaluation_summary.json',out)
 print(json.dumps({'attempts':3,'submitted':out['submitted'],'qualifying':out['qualifying_raw_outputs'],'results':[{k:r.get(k) for k in ['run_id','status','heavy_atoms','chemical_validity','task_constraints_pass','posebusters_all_configured_checks_pass','posebusters_failed_or_missing','anchor_max_displacement_angstrom']} for r in results]},indent=2))
if __name__=='__main__':main()
