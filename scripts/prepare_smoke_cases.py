#!/usr/bin/env python3
"""Freeze small, deliberately scoped cases from the official test archive.
This creates derived fragment masks, not the official CBGBench fragment task.
"""
from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, zipfile
from rdkit import Chem
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
ARCHIVE=ROOT/'data/benchmarks/cbgbench/crossdocked_test.zip'
OUT=ROOT/'data/smoke/cases'
PRIVATE=ROOT/'data/smoke/evaluator_only'
OUT.mkdir(parents=True,exist_ok=True)
PRIVATE.mkdir(parents=True,exist_ok=True)
manifest={'created_utc':datetime.now(timezone.utc).isoformat(),'archive_sha256':hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),'status':'frozen before any model design attempt','model_requested':'gpt-6-astra','model_access':'explicit model override in Codex collaboration tool; not an independently instrumented API run','selection':'Two preselected human protein entries, each with a 6-membered ring; not random or representative. No selection based on model outputs.','task_scope':'2 derived fragment-growing attempts + 1 de novo attempt on public CrossDocked test structures. Not a formal CBGBench fragment score.','model_budget':{'max_views_per_attempt':6,'max_edit_actions_per_attempt':80,'max_apply_batches_per_attempt':6,'attempts_per_condition':1},'evaluation_rules':{'min_added_heavy_atoms_fragment':3,'min_heavy_atoms_denovo':12,'max_heavy_atoms':24,'single_connected_component':True,'anchor_tolerance_angstrom':0.001,'max_centroid_distance_to_task_center_angstrom':6.0,'geometry':'PoseBusters generated ligand plus protein mode; version and all returned checks saved; no reference-identity/RMSD requirement','docking':'not part of initial smoke pass; only added as post-submission evaluation if environment supports it'},'cases':[]}
with zipfile.ZipFile(ARCHIVE) as z:
 for num,prefix in enumerate(['PAK4_HUMAN','BAZ2A_HUMAN'],1):
  ligand_name=next(n for n in z.namelist() if prefix in n and n.endswith('.sdf'))
  protein_name=ligand_name[:-4]+'_pocket10.pdb'
  assert protein_name in z.namelist()
  ligand_bytes=z.read(ligand_name);protein_bytes=z.read(protein_name)
  mol=Chem.MolFromMolBlock(ligand_bytes.decode().split('$$$$')[0],removeHs=True)
  assert mol is not None
  rings=sorted(tuple(sorted(r)) for r in mol.GetRingInfo().AtomRings() if len(r)==6)
  assert rings
  keep=rings[0]
  rw=Chem.RWMol(mol)
  for i in reversed(range(mol.GetNumAtoms())):
   if i not in keep:rw.RemoveAtom(i)
  anchor=rw.GetMol();Chem.SanitizeMol(anchor)
  center=np.mean(mol.GetConformer().GetPositions(),axis=0).tolist()
  case=OUT/f'case_{num:03d}';case.mkdir(exist_ok=True)
  # Only atom records are exposed, stripping filenames, headers and target names.
  protein_clean='\n'.join(line for line in protein_bytes.decode().splitlines() if line.startswith(('ATOM  ','HETATM','TER   ')))+'\nEND\n'
  (case/'protein.pdb').write_text(protein_clean)
  anchor.SetProp('_Name','fixed_anchor')
  for prop in list(anchor.GetPropNames()):anchor.ClearProp(prop)
  with Chem.SDWriter(str(case/'anchor.sdf')) as writer:writer.write(anchor)
  attachment=[f'a{a.GetIdx()}' for a in anchor.GetAtoms() if a.GetSymbol()=='C' and a.GetTotalNumHs()>0]
  task={'name':f'case_{num:03d}_fragment','description':'Grow at least 3 new heavy atoms from this fixed anchor; final molecule <=24 heavy atoms, connected, chemically plausible and situated in the provided pocket. Preserve every anchor atom, bond, and coordinate. Choose the chemistry and all new coordinates yourself. No docking, scoring, optimization, embedding, hidden ligand access or web search. This is one unscored submission.','allowed_elements':['C','N','O','S','F','Cl'],'max_atoms':24,'allowed_bounds':{'min':[v-8 for v in center],'max':[v+8 for v in center]},'view_center':center,'attachment_atom_ids':attachment}
  (case/'task.json').write_text(json.dumps(task,indent=2))
  (PRIVATE/f'case_{num:03d}_reference.sdf').write_bytes(ligand_bytes)
  manifest['cases'].append({'case_id':case.name,'task':'derived_fragment_growing','source_ligand':ligand_name,'source_protein':protein_name,'anchor_original_atom_indices':list(keep),'anchor_heavy_atoms':anchor.GetNumHeavyAtoms(),'condition_directory':str(case.relative_to(ROOT)),'sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in case.iterdir()}})
  if num==1:
   dn=OUT/'case_003';dn.mkdir(exist_ok=True)
   (dn/'protein.pdb').write_text(protein_clean)
   dt=dict(task);dt.pop('attachment_atom_ids');dt['name']='case_003_denovo'
   dt['description']='Design one new connected molecule with 12 to 24 heavy atoms inside this protein pocket. Only the pocket and center are given. Choose the chemistry and all atom coordinates yourself. No reference ligand, molecular generator, embedding, optimization, docking, web search or score feedback. Return a final raw SDF through the workbench.'
   (dn/'task.json').write_text(json.dumps(dt,indent=2))
   manifest['cases'].append({'case_id':dn.name,'task':'de_novo','same_pocket_as':'case_001','condition_directory':str(dn.relative_to(ROOT)),'sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in dn.iterdir()}})
(ROOT/'data/smoke/manifest.json').write_text(json.dumps(manifest,indent=2))
print(json.dumps({'cases':[{k:c[k] for k in ['case_id','task','condition_directory']} for c in manifest['cases']],'manifest':'data/smoke/manifest.json'},indent=2))
