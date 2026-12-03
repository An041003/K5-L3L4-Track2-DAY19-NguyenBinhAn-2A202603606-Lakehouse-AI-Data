"""LAB 19 — Lakehouse & AI Data Management (LogiX-VN Zero-Key Edition).

Implementation of M1–M5 and optional S1, using the supplied local engine.
Run from the repository root: python lab/src/template.py
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from lakehouse_engine import (
    DeterministicMrlEmbedder,
    DirectPathTableReader,
    LocalIcebergCatalog,
    compute_chunk_hash,
)

RAW_DATA_DIR = Path(__file__).resolve().parent.parent / "raw-data"


def _warehouse(warehouse_dir: Optional[Path]) -> Path:
    """Use the caller's warehouse, or a fresh temporary location."""
    if warehouse_dir is None:
        return Path(tempfile.mkdtemp(prefix="lab19_"))
    return Path(warehouse_dir)


def _load_chunks(filename: str) -> List[Dict[str, Any]]:
    """Load the supplied corpus and attach its canonical content hashes."""
    rows = json.loads((RAW_DATA_DIR / filename).read_text(encoding="utf-8"))
    for row in rows:
        row["chunk_hash"] = compute_chunk_hash(row["text"])
    return rows


# M1 — Time Travel and Run Manifest

def build_run_manifest(
    run_id: str,
    table_name: str,
    snapshot_id: int,
    model_id: str = "Qwen3-Embedding-0.6B-LocalZeroKey",
    dimension: int = 64,
    prompt_version: str = "ops-assistant-v2.3",
    index_version: str = "cosine-mrl64-v1",
) -> Dict[str, Any]:
    """TODO 1: Pin the dataset and model/index configuration for a run."""
    return {
        "run_id": run_id,
        "table": table_name,
        "snapshot_id": int(snapshot_id),
        "model_id": model_id,
        "dimension": int(dimension),
        "prompt_version": prompt_version,
        "index_version": index_version,
    }


def run_time_travel_proof(warehouse_dir: Optional[Path] = None) -> Dict[str, Any]:
    """TODO 2: Read the historical snapshot pinned by a persisted manifest."""
    base_dir = _warehouse(warehouse_dir)
    catalog = LocalIcebergCatalog(base_dir)
    table_name = "logix.policy_chunks"
    table = catalog.create_table(table_name, format_version=2)

    v1_rows = _load_chunks("logix_corpus_v1.json")
    snap_v1, _ = table.append_rows(v1_rows)
    manifest_path = base_dir / "run_manifest.json"
    manifest = build_run_manifest("run-20261202-1610-001", table_name, snap_v1)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    v2_rows = _load_chunks("logix_corpus_v2_update.json")
    snap_v2 = table.replace_rows_by_key(v2_rows, key_field="chunk_id")

    # Reload the contract from disk, not from the original Python variable.
    loaded_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    reader = catalog.load_table(loaded_manifest["table"])
    historical_rows = reader.read_rows(snapshot_id=loaded_manifest["snapshot_id"])
    latest_rows = reader.read_rows()
    current_snapshot = reader.current_snapshot_id
    target_id = "CHUNK-COD-01A"

    return {
        "manifest_path": str(manifest_path),
        "snap_v1": snap_v1,
        "snap_v2": snap_v2,
        "current_snapshot_after_time_travel": current_snapshot,
        "historical_cod_text": next(r["text"] for r in historical_rows if r["chunk_id"] == target_id),
        "latest_cod_text": next(r["text"] for r in latest_rows if r["chunk_id"] == target_id),
        "historical_chunk_hashes": [r["chunk_hash"] for r in historical_rows],
        "read_did_not_rollback": current_snapshot == snap_v2,
    }


# M2 — Direct Path vs. Catalog

def run_direct_vs_catalog_drill(warehouse_dir: Optional[Path] = None) -> Dict[str, Any]:
    """TODO 3: Observe read-only direct access and catalog-controlled writes."""
    catalog = LocalIcebergCatalog(_warehouse(warehouse_dir))
    table_name = "logix.policy_chunks"
    table = catalog.create_table(table_name, format_version=2)
    snap_before, _ = table.append_rows(_load_chunks("logix_corpus_v1.json"))

    reader = DirectPathTableReader(table.metadata_path)
    direct_rows = reader.read_rows()
    extra_chunk = {
        "doc_id": "POL-DEMO-05",
        "doc_version": 1,
        "team": "support",
        "depot_id": "HN-CG",
        "region": "HN-NORTH",
        "parser_version": "md-parser-1.0",
        "chunker_version": "fixed-512-v1",
        "chunk_id": "CHUNK-DEMO-05A",
        "text": "Synthetic catalog append demonstration.",
    }
    extra_chunk["chunk_hash"] = compute_chunk_hash(extra_chunk["text"])
    direct_write_blocked = False
    try:
        reader.write_rows([extra_chunk])
    except PermissionError:
        direct_write_blocked = True

    catalog_table = catalog.load_table(table_name)
    snap_after, _ = catalog_table.append_rows([extra_chunk])
    after_rows = catalog_table.read_rows()
    return {
        "direct_read_count": len(direct_rows),
        "direct_write_blocked": direct_write_blocked,
        "catalog_count_after_write": len(after_rows),
        "catalog_snapshot_advanced": (
            snap_after > snap_before and catalog_table.current_snapshot_id == snap_after
        ),
    }


# M3 — Delete-But-Still-There

def run_delete_but_still_there_drill(warehouse_dir: Optional[Path] = None) -> Dict[str, Any]:
    """TODO 4: Distinguish logical deletion, snapshot expiry and physical cleanup."""
    catalog = LocalIcebergCatalog(_warehouse(warehouse_dir))
    table = catalog.create_table("logix.policy_chunks", format_version=2)
    table.append_rows(_load_chunks("logix_corpus_v1.json"))

    # A separate data file lets us inspect its exact physical lifecycle.
    recalled_rows = _load_chunks("logix_recalled_chunk.json")
    snap_before_delete, recall_file = table.append_rows(recalled_rows)
    recall_id = "CHUNK-RECALL-01"

    table.logical_delete([recall_id])
    present_in_latest = any(r["chunk_id"] == recall_id for r in table.read_rows())
    present_in_prior_snapshot = any(
        r["chunk_id"] == recall_id
        for r in table.read_rows(snapshot_id=snap_before_delete)
    )
    physical_file_exists_after_delete = recall_file.exists()

    table.expire_snapshots(keep_last=1)
    prior_snapshot_readable_after_expire = True
    try:
        table.read_rows(snapshot_id=snap_before_delete)
    except KeyError:
        prior_snapshot_readable_after_expire = False
    physical_file_exists_after_expire_before_orphan = recall_file.exists()

    removed_orphans = table.remove_orphan_files()
    return {
        "present_in_latest": present_in_latest,
        "present_in_prior_snapshot": present_in_prior_snapshot,
        "physical_file_exists_after_delete": physical_file_exists_after_delete,
        "prior_snapshot_readable_after_expire": prior_snapshot_readable_after_expire,
        "physical_file_exists_after_expire_before_orphan": physical_file_exists_after_expire_before_orphan,
        "physical_file_exists_after_orphan_cleanup": recall_file.exists(),
        "removed_orphan_files": removed_orphans,
    }


# M4 — Hash-Keyed Incremental Re-Embed

def reembed_incremental(
    chunks: List[Dict[str, Any]],
    existing_embeddings: List[Dict[str, Any]],
    embedder: DeterministicMrlEmbedder,
    model_id: str,
    dimension: int,
) -> List[Dict[str, Any]]:
    """TODO 5: Embed missing composite keys, preserving all previous rows."""
    dim = int(dimension)
    model = str(model_id)
    output = list(existing_embeddings)
    seen_keys = {
        (str(row["chunk_hash"]), str(row["model_id"]), int(row["dimension"]))
        for row in existing_embeddings
    }
    for chunk in chunks:
        chunk_hash = str(chunk.get("chunk_hash") or compute_chunk_hash(chunk["text"]))
        key = (chunk_hash, model, dim)
        if key in seen_keys:
            continue
        vector = embedder.embed(chunk["text"], dimension=dim)
        output.append({
            "chunk_hash": chunk_hash,
            "model_id": model,
            "dimension": dim,
            "vector": vector,
        })
        seen_keys.add(key)
    return output


def run_hash_keyed_reembed_drill() -> Dict[str, Any]:
    """Run the supplied three-stage incremental embedding demonstration."""
    embedder = DeterministicMrlEmbedder()
    v1_chunks = _load_chunks("logix_corpus_v1.json")
    v2_chunks = _load_chunks("logix_corpus_v2_update.json")

    embedder.reset_counter()
    embs_v1 = reembed_incremental(v1_chunks, [], embedder, embedder.model_id, dimension=64)
    initial_calls = embedder.call_count

    embedder.reset_counter()
    embs_v2 = reembed_incremental(v2_chunks, embs_v1, embedder, embedder.model_id, dimension=64)
    incremental_calls = embedder.call_count

    embedder.reset_counter()
    embs_cutover = reembed_incremental(v2_chunks, embs_v2, embedder, embedder.model_id, dimension=128)
    cutover_calls = embedder.call_count

    dims_present = {int(r["dimension"]) for r in embs_cutover}
    return {
        "initial_embed_calls": initial_calls,
        "incremental_embed_calls": incremental_calls,
        "cutover_dim128_calls": cutover_calls,
        "total_embedding_rows": len(embs_cutover),
        "has_both_dim64_and_dim128": (64 in dims_present and 128 in dims_present),
    }


# M5 — Partition Pruning

def run_partition_pruning_drill(warehouse_dir: Optional[Path] = None) -> Dict[str, Any]:
    """TODO 6: Write per-depot files, then inspect manifest-level pruning."""
    catalog = LocalIcebergCatalog(_warehouse(warehouse_dir))
    table = catalog.create_table(
        "logix.policy_chunks_partitioned",
        format_version=2,
        partition_spec={"depot_buckets": 4, "region_truncate": 2},
    )
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in _load_chunks("logix_corpus_v1.json"):
        groups.setdefault(row["depot_id"], []).append(row)
    for depot_rows in groups.values():
        table.append_rows(depot_rows)

    plan = table.explain_pruning(region_prefix="HN", depot_id="HN-CG")
    return {
        "total_files": plan["total_files"],
        "files_scanned": plan["files_scanned"],
        "files_pruned": plan["files_pruned"],
        "matched_chunk_ids": sorted(r["chunk_id"] for r in plan["matched_rows"]),
    }


# S1 — Iceberg v2 to v3 Upgrade

def run_v2_to_v3_upgrade_drill(warehouse_dir: Optional[Path] = None) -> Dict[str, Any]:
    """TODO 7: Upgrade and observe a simulated v3 deletion-vector sidecar."""
    catalog = LocalIcebergCatalog(_warehouse(warehouse_dir))
    table = catalog.create_table("logix.policy_v2_to_v3", format_version=2)
    snap_v2, _ = table.append_rows(_load_chunks("logix_corpus_v1.json"))
    table.upgrade_to_v3()
    snap_v3 = table.logical_delete(["CHUNK-SLA-04B"])

    old_rows = table.read_rows(snapshot_id=snap_v2)
    new_rows = table.read_rows(snapshot_id=snap_v3)
    sidecars = list((table.table_dir / "puffin").glob("dv-*.json"))
    return {
        "format_version_after_upgrade": table.format_version,
        "v2_snapshot_count": len(old_rows),
        "v3_snapshot_count": len(new_rows),
        "puffin_dv_created": any(p.is_file() for p in sidecars),
        "row_ids_present": bool(new_rows) and all("_row_id" in r for r in new_rows),
    }


def main() -> None:
    """Smoke runner: display results computed by the actual engine."""
    print("=== LAB 19 Smoke Run ===")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        m1 = run_time_travel_proof(base / "m1")
        print(f"[M1 Time Travel]        read_did_not_rollback={m1['read_did_not_rollback']}")
        m2 = run_direct_vs_catalog_drill(base / "m2")
        print(f"[M2 Direct vs Catalog]  direct_write_blocked={m2['direct_write_blocked']}")
        m3 = run_delete_but_still_there_drill(base / "m3")
        print(
            f"[M3 Delete-Still-There] exists_after_delete={m3['physical_file_exists_after_delete']} "
            f"| exists_after_purge={m3['physical_file_exists_after_orphan_cleanup']}"
        )
        m4 = run_hash_keyed_reembed_drill()
        print(
            f"[M4 Hash Re-Embed]      initial={m4['initial_embed_calls']} "
            f"| incremental={m4['incremental_embed_calls']} "
            f"| cutover={m4['cutover_dim128_calls']}"
        )
        m5 = run_partition_pruning_drill(base / "m5")
        print(f"[M5 Partition Pruning]  files_pruned={m5['files_pruned']}")
        s1 = run_v2_to_v3_upgrade_drill(base / "s1")
        print(f"[S1 Iceberg v2 -> v3]   format_version={s1['format_version_after_upgrade']}")
    print("Smoke run finished. Run the official autograder to verify all milestones.")


if __name__ == "__main__":
    main()
