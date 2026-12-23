#!/usr/bin/env python3
"""
Stream sharded Parquet files from Hugging Face into PostgreSQL using binary COPY.

Dependencies:
    pip install "psycopg[binary]" pgvector numpy pyarrow huggingface_hub

Examples:
    # Load 1K prototype rows into local Postgres (peer auth)
    python3 scripts/load_from_hf.py prototype

    # Load 1M growth rows into a remote Postgres instance
    python3 scripts/load_from_hf.py growth --db-uri "postgresql://user:pass@host:5432/dbname"

    # Load all 10M production rows and verify shard SHA-256 checksums
    python3 scripts/load_from_hf.py production --verify-checksums
"""

import argparse
import getpass
import hashlib
import os
import sys
import time

import numpy as np
import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download, list_repo_files
from pgvector import Vector
from pgvector.psycopg import register_vector

DEFAULT_REPO_ID = "mtoscano/pgvector-benchmark-products-10m"
DEFAULT_PREFIX = "v1/corpus/"
EMBEDDING_DIM = 768

SCENARIOS = {
    "prototype": ("s1_prototype", 1_000),
    "growth": ("s2_growth", 1_000_000),
    "production": ("s3_production", 10_000_000),
}


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_checksums(repo_id: str, cache_dir: str | None) -> dict[str, str]:
    path = hf_hub_download(
        repo_id=repo_id,
        filename="checksums.sha256",
        repo_type="dataset",
        cache_dir=cache_dir,
    )
    checksums: dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            digest, rel_path = line.split(None, 1)
            checksums[rel_path.lstrip("./")] = digest
    return checksums


def batch_embeddings_to_numpy(emb_col: pa.Array, row_count: int, dim: int) -> np.ndarray:
    if pa.types.is_fixed_size_list(emb_col.type):
        if emb_col.type.list_size != dim:
            raise ValueError(f"Expected embedding dim {dim}, got {emb_col.type.list_size}")
        flat = emb_col.flatten().to_numpy(zero_copy_only=False)
        return np.asarray(flat, dtype=np.float32).reshape(row_count, dim)
    arr = np.asarray(emb_col.to_pylist(), dtype=np.float32)
    if arr.shape != (row_count, dim):
        raise ValueError(f"Expected embedding shape {(row_count, dim)}, got {arr.shape}")
    return arr


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load pgvector-benchmark-products-10m from Hugging Face into PostgreSQL.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "scenario",
        choices=list(SCENARIOS.keys()),
        help="Target scenario: 'prototype' (1K), 'growth' (1M), or 'production' (10M).",
    )
    parser.add_argument(
        "--repo-id",
        default=DEFAULT_REPO_ID,
        help="Hugging Face dataset repository ID.",
    )
    parser.add_argument(
        "--prefix",
        default=DEFAULT_PREFIX,
        help="Path prefix inside the dataset repository containing Parquet shards.",
    )
    parser.add_argument(
        "--table",
        default=None,
        help="Override destination table name (defaults to s1_prototype / s2_growth / s3_production).",
    )
    parser.add_argument(
        "--db-uri",
        default=f"dbname={getpass.getuser()} user={getpass.getuser()}",
        help="PostgreSQL DSN or connection URI.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10_000,
        help="Arrow batch size streamed per iteration.",
    )
    parser.add_argument(
        "--cache-dir",
        default=None,
        help="Optional Hugging Face download cache directory.",
    )
    parser.add_argument(
        "--verify-checksums",
        action="store_true",
        help="Verify SHA-256 digest of each downloaded shard against checksums.sha256.",
    )
    parser.add_argument(
        "--delete-cache",
        action="store_true",
        help="Remove each downloaded shard file after loading (saves local disk space).",
    )
    parser.add_argument(
        "--skip-analyze",
        action="store_true",
        help="Skip running ANALYZE on the target table after loading.",
    )
    args = parser.parse_args()

    default_table, target_rows = SCENARIOS[args.scenario]
    target_table = args.table or default_table
    prefix = args.prefix if args.prefix.endswith("/") else f"{args.prefix}/"

    print("=" * 80)
    print(f"Dataset:      {args.repo_id} ({prefix})")
    print(f"Scenario:     {args.scenario} ({target_rows:,} rows)")
    print(f"Target table: {target_table}")
    if "://" in args.db_uri and "@" in args.db_uri:
        print(f"Database:     {args.db_uri.split('@', 1)[1]}")
    else:
        print(f"Database:     {args.db_uri}")
    print("=" * 80)

    repo_files = list_repo_files(args.repo_id, repo_type="dataset")
    shard_paths = sorted(
        f for f in repo_files if f.startswith(prefix) and f.endswith(".parquet")
    )
    if not shard_paths:
        print(f"[FATAL] No Parquet shards found under '{prefix}' in {args.repo_id}.")
        sys.exit(1)

    checksums: dict[str, str] = {}
    if args.verify_checksums:
        print("[*] Fetching checksums.sha256...")
        checksums = load_checksums(args.repo_id, args.cache_dir)

    conn = psycopg.connect(args.db_uri, autocommit=False)
    try:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.commit()
        register_vector(conn)

        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {target_table} (
                id bigint PRIMARY KEY,
                name text NOT NULL,
                category text NOT NULL,
                description text NOT NULL,
                embedding vector({EMBEDDING_DIM}) NOT NULL
            )
        """)
        print(f"[*] Truncating '{target_table}' for a clean load...")
        conn.execute(f"TRUNCATE TABLE {target_table}")
        conn.commit()

        start = time.time()
        loaded = 0

        with conn.cursor() as cur:
            with cur.copy(
                f"COPY {target_table} (id, name, category, description, embedding) "
                "FROM STDIN WITH (FORMAT BINARY)"
            ) as copy:
                copy.set_types(["bigint", "text", "text", "text", "vector"])

                for rel_path in shard_paths:
                    if loaded >= target_rows:
                        break

                    print(f"\n[*] Downloading {rel_path}...")
                    local_path = hf_hub_download(
                        repo_id=args.repo_id,
                        filename=rel_path,
                        repo_type="dataset",
                        cache_dir=args.cache_dir,
                    )

                    if args.verify_checksums:
                        expected = checksums.get(rel_path)
                        if expected is None:
                            raise ValueError(f"No checksum entry found for {rel_path}")
                        actual = sha256_file(local_path)
                        if actual != expected:
                            raise ValueError(
                                f"Checksum mismatch for {rel_path}: expected {expected}, got {actual}"
                            )
                        print(f"[+] SHA-256 verified: {rel_path}")

                    pf = pq.ParquetFile(local_path)
                    for batch in pf.iter_batches(batch_size=args.batch_size):
                        n = batch.num_rows
                        if n == 0:
                            continue
                        ids = batch.column("id").to_pylist()
                        names = batch.column("name").to_pylist()
                        cats = batch.column("category").to_pylist()
                        descs = batch.column("description").to_pylist()
                        vecs = batch_embeddings_to_numpy(
                            batch.column("embedding"), n, EMBEDDING_DIM
                        )

                        limit = min(n, target_rows - loaded)
                        for i in range(limit):
                            copy.write_row(
                                (ids[i], names[i], cats[i], descs[i], Vector(vecs[i]))
                            )
                        loaded += limit

                        elapsed = max(time.time() - start, 1e-6)
                        rate = loaded / elapsed
                        pct = (loaded / target_rows) * 100.0
                        eta = (target_rows - loaded) / rate if rate > 0 else 0.0
                        sys.stdout.write(
                            f"\r[Progress] {pct:6.2f}% | Loaded: {loaded:,}/{target_rows:,} | "
                            f"Rate: {rate:8.0f} rows/s | ETA: {eta:6.1f}s"
                        )
                        sys.stdout.flush()

                        if loaded >= target_rows:
                            break

                    if args.delete_cache:
                        real_target = os.path.realpath(local_path)
                        try:
                            os.remove(local_path)
                            if real_target != local_path and os.path.exists(real_target):
                                os.remove(real_target)
                        except OSError as exc:
                            print(f"\n[!] Could not remove cached file {local_path}: {exc}")

        if loaded < target_rows:
            raise ValueError(
                f"Dataset ended early: loaded {loaded:,} rows, expected {target_rows:,}."
            )

        print("\n[*] Committing transaction...")
        conn.commit()

        if not args.skip_analyze:
            print(f"[*] Running ANALYZE {target_table}...")
            conn.execute(f"ANALYZE {target_table}")
            conn.commit()

        total_time = time.time() - start
        print("=" * 80)
        print(f"[+] LOAD COMPLETE: {loaded:,} rows -> {target_table}")
        print(f"    Elapsed: {total_time:.1f}s ({total_time / 60:.2f} min)")
        print(f"    Avg rate: {loaded / max(total_time, 1e-6):.0f} rows/s")
        print("=" * 80)
    except Exception as exc:
        print(f"\n[FATAL] Load failed: {exc}")
        try:
            conn.rollback()
        except Exception:
            pass
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
