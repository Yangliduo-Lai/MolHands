# Deterministic PyMOL workbench

Method: **PyMOL workbench + deterministic edit adapter**. RDKit only reads/writes the chemical graph and supplied coordinates. There is no embedding, relaxation, docking, scoring, candidate selection, or chemical repair. PyMOL renders real ray-traced PNGs headlessly. Invalid chemistry can be exported intentionally; later evaluation is separate.

Use the environment containing `rdkit` and `pymol-open-source`:

```sh
.molhands-env/bin/python scripts/pymol_workbench.py init --case /path/to/case --run /path/to/new-run
.molhands-env/bin/python scripts/pymol_workbench.py state --run /path/to/new-run
.molhands-env/bin/python scripts/pymol_workbench.py apply --run /path/to/new-run --actions /path/to/actions.json
.molhands-env/bin/python scripts/pymol_workbench.py view --run /path/to/new-run --yaw 30 --pitch 15
.molhands-env/bin/python scripts/pymol_workbench.py finish --run /path/to/new-run
```

A case contains `protein.pdb`, optional `anchor.sdf` (missing, empty, or zero atoms for de novo), and optional `task.json`. Anchor IDs follow SDF atom order, starting at `a0`; all anchor atoms, charges, bonds, and coordinates are fixed. New atoms receive monotonically increasing IDs. New bonds may connect anchor atoms to new atoms; bonds between two anchor atoms are prohibited. Hydrogens are not automatically added.

Supported task fields (unknown fields are rejected):

```json
{
  "name": "example",
  "description": "task description",
  "allowed_bounds": {"min": [-10, -10, -10], "max": [10, 10, 10]},
  "allowed_sphere": {"center": [0, 0, 0], "radius": 10},
  "allowed_elements": ["C", "N", "O", "S", "F", "Cl"],
  "max_atoms": 40,
  "view_center": [0, 0, 0]
}
```

Bounds constrain new/moved atoms, in the protein coordinate frame (Å); existing anchor coordinates remain unchanged. Both bounds apply when both are supplied. Optional `attachment_atom_ids` limits which anchor IDs accept new bonds; an empty list prohibits attachment. Optional `fixed_anchor_ids` must list all anchor IDs. Without these fields every anchor atom can accept attachment, and all are fixed. `max_atoms` includes anchor atoms; default 1000. No task constraint checks valence, clashes, or scores.

An actions file is an ordered JSON array:

```json
[
  {"op": "add_atom", "element": "C", "xyz": [0, 0, 0], "formal_charge": 0},
  {"op": "add_atom", "element": "O", "xyz": [1.43, 0, 0]},
  {"op": "add_bond", "a": "a0", "b": "a1", "order": 1},
  {"op": "set_atom_position", "atom_id": "a1", "xyz": [1.42, 0.1, 0]}
]
```

Actions commit individually. Failed actions leave the graph and next atom ID unchanged, are recorded, and processing continues; any action failure returns exit status 2. Command errors return 1. Thus later actions in a batch can depend on earlier successful IDs; inspect results after failure. Atom deletion, bond deletion, torsion, and fragment operations are deliberately absent; arbitrary placement corrections use `set_atom_position`.

`state.json` stores the current graph, coordinates, frozen anchor snapshot and task; `actions.jsonl` records commands/actions including failures. Views save revision- and angle-labelled raw SDF and PNG files. `finish` exports `candidate.sdf`, renders `candidate.png` from the final coordinates, and seals further edits. It reports no assessment. Read PNGs with the agent's image viewing tool. Input/candidate molecules are never retrieved from external services. Do not hand-edit run state; the anchor and protein integrity checks protect against accidental changes, not malicious filesystem edits. Use one writer per run.
