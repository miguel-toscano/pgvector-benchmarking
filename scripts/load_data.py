#!/usr/bin/env python3
import sys
import argparse
import time
import traceback
import os
import psycopg

try:
    from datasets import load_dataset
except ImportError:
    print("[FATAL] HuggingFace 'datasets' library is not installed.")
    print("Please ensure setup.sh has completed, or run: pip3 install datasets")
    sys.exit(1)

# Configuration for the scenarios
SCENARIOS = {
    'prototype': {
        'table': 's1_prototype',
        'rows': 1_000,
        'description': 'Prototype Scenario (1K vectors)'
    },
    'growth': {
        'table': 's2_growth',
        'rows': 1_000_000,
        'description': 'Growth Scenario (1M vectors)'
    },
    'production': {
        'table': 's3_production',
        'rows': 10_000_000,
        'description': 'Production Scenario (10M vectors)'
    }
}

DATASET_NAME = "erikkaum/nomic-unsupervised-embedded-10M"

def extract_vector(row):
    """
    Extracts a 768-dimensional float list from a dataset row.
    Scans the row fields to find a list/array of length 768.
    """
    for key, value in row.items():
        if isinstance(value, list) and len(value) == 768:
            return value
        try:
            if hasattr(value, '__len__') and len(value) == 768:
                return list(value)
        except Exception:
            pass
    return None

def main():
    parser = argparse.ArgumentParser(
        description="High-Performance Vector Loader for pgvector Benchmarking",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument(
        'scenario',
        choices=list(SCENARIOS.keys()),
        help="Benchmark scenario to load: 'prototype' (1K), 'growth' (1M), 'production' (10M)"
    )
    import getpass
    username = getpass.getuser()
    parser.add_argument(
        '--db-uri',
        default=f"dbname={username} user={username}",
        help="PostgreSQL connection string or DSN"
    )
    parser.add_argument(
        '--batch-size',
        type=int,
        default=10000,
        help="Print progress in batches of this size"
    )
    parser.add_argument(
        '--hf-token',
        default=None,
        help="Hugging Face API Token (or set HF_TOKEN environment variable)"
    )
    
    args = parser.parse_args()
    scenario_info = SCENARIOS[args.scenario]
    target_table = scenario_info['table']
    target_rows = scenario_info['rows']
    
    print("=" * 80)
    print(f"STARTING DATA INGESTION: {scenario_info['description']}")
    print(f"Target Table: {target_table}")
    print(f"Target Rows:  {target_rows:,}")
    print(f"Database:     {args.db_uri}")
    print("=" * 80)
    
    # 1. Resolve HF Token
    token = args.hf_token or os.getenv("HF_TOKEN")
    
    # 2. Attempt to load the dataset
    try:
        print(f"[*] Connecting to Hugging Face and streaming dataset: {DATASET_NAME}...")
        dataset = load_dataset(DATASET_NAME, split="train", streaming=True, token=token)
        ds_iter = iter(dataset)
        
        # Peek first element to verify access and check vector column
        print("[*] Peeking first element to verify schema...")
        first_row = next(ds_iter)
        vec = extract_vector(first_row)
        if vec is None:
            print("[FATAL] Could not identify a 768-dimensional vector column in the dataset.")
            sys.exit(1)
        print("[+] Successfully authenticated and verified dataset schema!")
        
        # Re-initialize the iterator to ensure first row is not skipped
        dataset = load_dataset(DATASET_NAME, split="train", streaming=True, token=token)
        ds_iter = iter(dataset)
    except Exception as e:
        print("\n" + "="*80)
        print(f"[FATAL ERROR] Could not load Hugging Face dataset '{DATASET_NAME}':")
        print(f"Details: {e}")
        print("="*80)
        print("[*] Action Required:")
        print("  1. Verify that the dataset name is correct.")
        print("  2. If the dataset is private or gated, you must provide a valid Hugging Face API token.")
        print("     Use --hf-token <YOUR_TOKEN> or set the HF_TOKEN environment variable.")
        print("     Generate a token at: https://huggingface.co/settings/tokens")
        print("="*80 + "\n")
        sys.exit(1)

    # 3. Connect to PostgreSQL
    print("[*] Connecting to PostgreSQL...")
    try:
        conn = psycopg.connect(args.db_uri)
        conn.autocommit = False  # Manage transactions manually
    except Exception as e:
        print(f"[FATAL] Database connection failed: {e}")
        sys.exit(1)
        
    start_time = time.time()
    rows_written = 0
    
    try:
        with conn.cursor() as cur:
            # Verify pgvector extension is enabled
            cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector';")
            if not cur.fetchone():
                print("[*] Enabling pgvector extension...")
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                conn.commit()
                
            # Verify table exists
            cur.execute(f"SELECT EXISTS (SELECT FROM pg_tables WHERE tablename = '{target_table}');")
            if not cur.fetchone()[0]:
                print(f"[*] Creating table '{target_table}'...")
                cur.execute(f"CREATE TABLE {target_table} (id bigserial PRIMARY KEY, embedding vector(768));")
                conn.commit()

            # Truncate table for a clean benchmark state
            print(f"[*] Truncating table '{target_table}' for clean ingestion...")
            cur.execute(f"TRUNCATE TABLE {target_table} RESTART IDENTITY;")
            conn.commit()
            
            print(f"[+] Ingestion started. Loading using PostgreSQL COPY stream...")
            
            # Start COPY protocol ingestion
            with cur.copy(f"COPY {target_table} (embedding) FROM STDIN") as copy:
                for i in range(target_rows):
                    try:
                        row = next(ds_iter)
                    except StopIteration:
                        raise ValueError(
                            f"Hugging Face dataset ran out of rows at {i:,} before reaching target of {target_rows:,}."
                        )
                        
                    vector = extract_vector(row)
                    if vector is None:
                        raise ValueError(f"Row {i:,} does not contain a valid 768-dimensional vector.")
                        
                    # Convert vector list to PostgreSQL vector string representation '[val1, val2, ...]'
                    vector_str = f"[{','.join(map(str, vector))}]"
                    
                    copy.write_row((vector_str,))
                    rows_written += 1
                    
                    # Periodically print progress
                    if rows_written % args.batch_size == 0 or rows_written == target_rows:
                        elapsed = time.time() - start_time
                        rate = rows_written / elapsed
                        progress = (rows_written / target_rows) * 100
                        eta = (target_rows - rows_written) / rate if rate > 0 else 0
                        
                        sys.stdout.write(
                            f"\r[Progress] {progress:6.2f}% | Loaded: {rows_written:,}/{target_rows:,} | "
                            f"Rate: {rate:8.1f} rows/sec | ETA: {eta:.1f}s"
                        )
                        sys.stdout.flush()
                        
            print("\n[*] Finalizing transaction and committing...")
            conn.commit()
            
    except Exception as e:
        print(f"\n[FATAL ERROR] Ingestion failed: {e}")
        traceback.print_exc()
        print("[*] Rolling back changes...")
        try:
            conn.rollback()
        except Exception:
            pass
        sys.exit(1)
    finally:
        if conn:
            conn.close()
            
    total_time = time.time() - start_time
    final_rate = rows_written / total_time if total_time > 0 else 0
    print("=" * 80)
    print("[+] INGESTION SUCCESSFUL!")
    print(f"Total Rows Loaded: {rows_written:,}")
    print(f"Target Table:      {target_table}")
    print(f"Total Time:        {total_time:.2f} seconds ({total_time/60:.2f} minutes)")
    print(f"Average Ingestion: {final_rate:.2f} rows/second")
    print("=" * 80)

if __name__ == "__main__":
    main()
