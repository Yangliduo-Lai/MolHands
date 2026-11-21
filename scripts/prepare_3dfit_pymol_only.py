#!/usr/bin/env python3
"""Prepare the pinned 3D-Fit tasks for a PyMOL-only Astra baseline.

This is an input-preparation program, not a generator or evaluator. Reference
ligands are read ONLY to execute the official pocket-selection/prompt code.
Only prompt.txt and pocket.pdb are exported into each model-visible directory.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import types
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
COMMIT = "7df1d57d75586519a5c219395b38c716d85f2c3e"
PACKAGE_VERSION = "0.2.0"
SOURCES = {
    "crossdocked": {
        "rows": 204,
        "sha256": "f5effc2b9e7bc8695c644c55ac0818710c779a89a59ba5f3fff465a5f1ef900b",
    },
    "plinder": {
        "rows": 280,
        "sha256": "e673fef02d68ec8f1c170a514fd3046c9a022000c9e52ed1a2ef323c19d572ed",
    },
}
TASKS = {
    "pocket": ["pocket"],
    "pocket_fragment": ["pocket", "anchor_points"],
    "pocket_pharmacophore": ["pocket", "pharmacophore"],
    "pocket_interaction": ["pocket", "pocket_ligand_interaction"],
    "all_conditions": [
        "pocket", "anchor_points", "pharmacophore", "pocket_ligand_interaction"
    ],
}
ROW_FIELDS = ("sdf", "pdb", "anchor_points", "pharmacophore_points", "pli_points")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_official_conditions(repo: Path):
    """Load unchanged prompt modules without the package's GPU evaluator imports."""
    package_name = "bench_3d_fit"
    if package_name in sys.modules:
        raise RuntimeError("Run this preparation script in a fresh Python process.")
    package = types.ModuleType(package_name)
    package.__path__ = [str(repo / package_name)]
    package.__package__ = package_name
    package.__file__ = str(repo / package_name / "__init__.py")
    sys.modules[package_name] = package
    module = importlib.import_module("bench_3d_fit.generation_conditions")
    return module.GenerationConditions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT / "external/research-bench-3d-fit")
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "runs/astra-medium-pymol-3dfit-20261117",
    )
    parser.add_argument(
        "--pyarrow-site", type=Path,
        default=Path("/private/tmp/molhands-bench-inspect-env/lib/python3.12/site-packages"),
        help="Optional existing PyArrow site-packages; used only if PyArrow is absent.",
    )
    args = parser.parse_args()
    repo, output = args.repo.resolve(), args.output.resolve()
    if (output / "manifest.json").exists():
        raise RuntimeError("manifest.json already exists; use a fresh output directory.")
    actual_commit = subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual_commit != COMMIT:
        raise RuntimeError(f"Expected repository commit {COMMIT}; found {actual_commit}.")
    for relative in (
        "bench_3d_fit/prompt.py", "bench_3d_fit/mol_io.py",
        "bench_3d_fit/generation_conditions.py", "pyproject.toml",
    ):
        committed = subprocess.check_output(["git", "-C", str(repo), "show", f"{COMMIT}:{relative}"])
        if (repo / relative).read_bytes() != committed:
            raise RuntimeError(f"Official source has local changes: {relative}")

    import pandas as pd
    if importlib.util.find_spec("pyarrow") is None:
        if not (args.pyarrow_site / "pyarrow").is_dir():
            raise RuntimeError("PyArrow is unavailable; install it or set --pyarrow-site.")
        sys.path.append(str(args.pyarrow_site))
    import pyarrow
    GenerationConditions = load_official_conditions(repo)

    frames = {}
    source_records = {}
    for dataset, expected in SOURCES.items():
        source_path = repo / "data/test_sets" / f"{dataset}.parquet"
        data_hash = sha256(source_path.read_bytes())
        if data_hash != expected["sha256"]:
            raise RuntimeError(f"Unexpected source hash for {dataset}.")
        frame = pd.read_parquet(source_path)
        if len(frame) != expected["rows"] or tuple(frame.columns) != ROW_FIELDS:
            raise RuntimeError(f"Unexpected data shape for {dataset}.")
        frames[dataset] = frame
        source_records[dataset] = {
            "path": str(source_path), "sha256": data_hash,
            "rows": len(frame), "model_may_read_source": False,
        }

    output.mkdir(parents=True, exist_ok=True)
    entries = []
    for dataset, frame in frames.items():
        for row_index in range(len(frame)):
            row = frame.iloc[row_index]
            # This hash is an identity, not model-visible molecular information.
            row_hash = sha256(json.dumps(
                {field: row[field] for field in ROW_FIELDS},
                sort_keys=True, ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8"))
            try:
                conditions = GenerationConditions.from_test_row(row)
                pocket = conditions.reduce_protein_pocket_atoms(n_atoms=100)
                if not isinstance(pocket, str) or not pocket.strip():
                    raise ValueError("Official pocket selection returned empty data.")
                prepare_error = None
            except Exception as exc:
                conditions, pocket = None, None
                prepare_error = {"type": type(exc).__name__, "message": str(exc)}

            for task, allowed_keys in TASKS.items():
                task_id = f"{dataset}_{task}_{row_index:04d}"
                input_dir = output / "inputs" / dataset / task / f"{row_index:04d}"
                entry = {
                    "task_id": task_id, "dataset": dataset, "condition": task,
                    "row_index": row_index, "repetition": 0,
                    "allowed_condition_keys": allowed_keys,
                    "source_parquet_sha256": source_records[dataset]["sha256"],
                    "source_row_sha256": row_hash,
                    "expected_output_slots": 1,
                    "input_dir": str(input_dir.relative_to(output)),
                }
                try:
                    if prepare_error is not None:
                        entry.update(status="input_preparation_failed", preparation_error=prepare_error)
                    else:
                        prompt = conditions.to_prompt(
                            conditions_to_include=allowed_keys,
                            format_instructions="sdf_enum",
                            format_tag="mol",
                            mol_conditions_version="druglike_ro5",
                            pocket_n_atoms=100,
                        )
                        input_dir.mkdir(parents=True, exist_ok=True)
                        allowed_files = {"prompt.txt": prompt, "pocket.pdb": pocket}
                        exported = {}
                        for filename, text in allowed_files.items():
                            path = input_dir / filename
                            raw = text.encode("utf-8")
                            path.write_bytes(raw)
                            exported[filename] = {
                                "path": str(path.relative_to(output)),
                                "sha256": sha256(raw), "bytes": len(raw),
                            }
                        if {p.name for p in input_dir.iterdir()} != set(allowed_files):
                            raise RuntimeError("Unexpected file in model-visible input directory.")
                        entry.update(status="prepared", files=exported)
                except Exception as exc:
                    entry.update(status="input_preparation_failed", preparation_error={
                        "type": type(exc).__name__, "message": str(exc),
                    })
                entries.append(entry)

    failures = [e["task_id"] for e in entries if e["status"] != "prepared"]
    expected_slots = sum(s["rows"] for s in SOURCES.values()) * len(TASKS)
    if len(entries) != expected_slots:
        raise RuntimeError("Task manifest unexpectedly lost benchmark rows.")
    manifest = {
        "schema_version": 1,
        "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "run_id": output.name,
        "benchmark": {
            "name": "3D-Fit", "repository": "https://github.com/insilicomedicine/bench-3d-fit",
            "local_repository": str(repo), "commit": COMMIT,
            "package_version": PACKAGE_VERSION, "sources": source_records,
            "condition_sets": TASKS, "unique_complexes": sum(s["rows"] for s in SOURCES.values()),
            "expected_task_count": expected_slots, "expected_output_slots": expected_slots,
            "repetitions_per_task": 1,
            "source_code_sha256": {
                name: sha256((repo / "bench_3d_fit" / name).read_bytes())
                for name in ("generation_conditions.py", "prompt.py", "mol_io.py")
            },
        },
        "generation": {
            "model": "gpt-6-astra", "reasoning_effort": "medium",
            "setting": "general_llm_with_pymol_only",
            "tools": ["PyMOL"], "additional_design_algorithm": None,
            "specialized_molecular_generator": False, "automatic_repair": False,
            "external_score_feedback": False,
            "time_limit_seconds_per_task": None, "tool_call_limit_per_task": None,
            "budget_status": "pending_runner_configuration",
            "model_execution_status": "not_started_by_preparation_script",
        },
        "input_protocol": {
            "official_prompt_unmodified": True,
            "prompt_function": "GenerationConditions.to_prompt",
            "prompt_options": {"format_instructions": "sdf_enum", "format_tag": "mol",
                "mol_conditions_version": "druglike_ro5", "pocket_n_atoms": 100},
            "pymol_pocket_function": "GenerationConditions.reduce_protein_pocket_atoms(n_atoms=100)",
            "pymol_pocket_same_as_official_prompt_selection": True,
            "model_visible_files_only": ["prompt.txt", "pocket.pdb"],
            "reference_ligand_exported": False,
            "raw_condition_objects_exported": False,
            "hidden_pli_subtypes_exported": False,
            "reference_usage": "Preparation only: official nearest-pocket-atom selection; evaluation may use reference separately.",
            "import_strategy": "Register package shell and load unchanged generation_conditions, prompt and mol_io source; omit evaluator __init__ side effects.",
            "pyarrow_version": pyarrow.__version__,
            "preparation_python": sys.executable,
            "generator_access_boundary": "Run each generator with access only to its input directory and output directory; do not expose repository or manifest source paths.",
        },
        "preparation": {"prepared": len(entries) - len(failures),
            "failed": len(failures), "failed_task_ids": failures,
            "failed_inputs_remain_in_denominator": True},
        "tasks": entries,
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"manifest": str(output / "manifest.json"),
        "expected_output_slots": expected_slots, "prepared": len(entries) - len(failures),
        "failed": len(failures)}, ensure_ascii=False))
    return 2 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
