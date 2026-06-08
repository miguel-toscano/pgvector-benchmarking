#!/usr/bin/env python3
# High-Speed Asynchronous GPU Vector Ingestion Pipeline for pgvector
# Streams local CSV, generates embeddings via local Ollama L4 GPU service, and COPYs to Postgres

import asyncio
import aiohttp
import argparse
import psycopg
import sys
import time
import csv

# Scenario configuration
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

CSV_PATH = "/home/admin_mtoscano_altostrat_com/products.csv"
OLLAMA_URL = "http://localhost:11434/api/embed"
MODEL_NAME = "nomic-embed-text"  # Outputs 768 dimensions

async def fetch_embedding(session, name, category, description, sem):
    async with sem:
        try:
            async with session.post(OLLAMA_URL, json={"model": MODEL_NAME, "input": description}) as resp:
                if resp.status != 200:
                    err_text = await resp.text()
                    raise ValueError(f"Ollama API error (status {resp.status}): {err_text}")
                result = await resp.json()
                embedding = result["embeddings"][0]
                return name, category, description, embedding
        except Exception as e:
            print(f"\n[-] Error fetching embedding from Ollama: {e}")
            raise e

async def main():
    parser = argparse.ArgumentParser(
        description="Asynchronous GPU Embedding Loader for pgvector Benchmarking",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument(
        'scenario',
        choices=list(SCENARIOS.keys()),
        help="Benchmark scenario to load: 'prototype' (1K), 'growth' (1M), 'production' (10M)"
    )
    parser.add_argument(
        '--db-uri',
        default="dbname=admin_mtoscano_altostrat_com user=admin_mtoscano_altostrat_com",
        help="PostgreSQL connection DSN or URI string"
    )
    parser.add_argument(
        '--concurrency',
        type=int,
        default=64,
        help="Max concurrent embedding calls to Ollama (saturates L4 GPU)"
    )
    parser.add_argument(
        '--batch-size',
        type=int,
        default=2000,
        help="Bulk load transaction chunk size"
    )
    
    args = parser.parse_args()
    scenario_info = SCENARIOS[args.scenario]
    target_table = scenario_info['table']
    target_rows = scenario_info['rows']
    
    print("=" * 80)
    print(f"STARTING GPU VECTOR INGESTION: {scenario_info['description']}")
    print(f"Target Table: {target_table}")
    print(f"Target Rows:  {target_rows:,}")
    print(f"Model:        {MODEL_NAME} (Ollama GPU)")
    print(f"Database:     {args.db_uri}")
    print("=" * 80)
    
    # 1. Open Connection
    try:
        conn = psycopg.connect(args.db_uri)
        cur = conn.cursor()
    except Exception as e:
        print(f"[FATAL] Database connection failed: {e}")
        sys.exit(1)
        
    # 2. Clear Table
    try:
        cur.execute(f"SELECT EXISTS (SELECT FROM pg_tables WHERE tablename = '{target_table}');")
        if not cur.fetchone()[0]:
            print(f"[-] Error: Table '{target_table}' does not exist. Please run setup/schema first.")
            sys.exit(1)
        print(f"[*] Truncating table '{target_table}' for clean benchmark load...")
        cur.execute(f"TRUNCATE TABLE {target_table} RESTART IDENTITY;")
        conn.commit()
    except Exception as e:
        print(f"[FATAL] Table initialization failed: {e}")
        sys.exit(1)

    # 3. Parallel Execution Pipeline
    sem = asyncio.Semaphore(args.concurrency)
    start_time = time.time()
    rows_written = 0
    
    print(f"[*] Pipelining CSV reading, GPU embedding, and SQL COPY...")
    
    async with aiohttp.ClientSession() as session:
        chunk = []
        try:
            with open(CSV_PATH, 'r') as f:
                reader = csv.reader(f)
                next(reader)  # Skip header row
                
                for row in reader:
                    # CSV row format: [id, name, category, description]
                    if len(row) < 4:
                        continue
                    chunk.append((row[1], row[2], row[3]))
                    
                    if len(chunk) >= args.batch_size or (rows_written + len(chunk)) == target_rows:
                        # Generate embeddings concurrently on local GPU using sub-batches
                        sub_batch_size = 128
                        sub_batches = [chunk[i:i + sub_batch_size] for i in range(0, len(chunk), sub_batch_size)]
                        
                        async def process_sub_batch(sub_batch):
                            descriptions = [item[2] for item in sub_batch]
                            async with sem:
                                async with session.post(OLLAMA_URL, json={"model": MODEL_NAME, "input": descriptions}) as resp:
                                    if resp.status != 200:
                                        err_text = await resp.text()
                                        raise ValueError(f"Ollama API error: {err_text}")
                                    result = await resp.json()
                                    embeddings = result["embeddings"]
                                    return [
                                        (sub_batch[j][0], sub_batch[j][1], sub_batch[j][2], embeddings[j])
                                        for j in range(len(sub_batch))
                                    ]
                        
                        tasks = [process_sub_batch(sb) for sb in sub_batches]
                        sub_records = await asyncio.gather(*tasks)
                        records = [r for sublist in sub_records for r in sublist]
                        
                        # Fast bulk copy to PostgreSQL database
                        with cur.copy(f"COPY {target_table} (name, category, description, embedding) FROM STDIN") as copy:
                            for name, cat, desc, vec in records:
                                vec_str = f"[{','.join(map(str, vec))}]"
                                copy.write_row((name, cat, desc, vec_str))
                                
                        rows_written += len(chunk)
                        
                        # Print metrics
                        elapsed = time.time() - start_time
                        rate = rows_written / elapsed
                        progress = (rows_written / target_rows) * 100
                        eta = (target_rows - rows_written) / rate if rate > 0 else 0
                        
                        sys.stdout.write(
                            f"\r[Progress] {progress:6.2f}% | Loaded: {rows_written:,}/{target_rows:,} | "
                            f"Rate: {rate:8.1f} rows/sec | ETA: {eta:.1f}s"
                        )
                        sys.stdout.flush()
                        
                        chunk = []
                        
                        if rows_written >= target_rows:
                            break
                            
            # Commit active transaction
            conn.commit()
            
        except FileNotFoundError:
            print(f"\n[FATAL] CSV file not found at: {CSV_PATH}")
            print("Please execute: python3 scripts/generate_products.py first.")
            sys.exit(1)
        except Exception as e:
            print(f"\n[FATAL ERROR] Ingestion failed: {e}")
            try:
                conn.rollback()
            except Exception:
                pass
            sys.exit(1)
        finally:
            conn.close()
            
    total_time = time.time() - start_time
    final_rate = rows_written / total_time if total_time > 0 else 0
    print("\n" + "=" * 80)
    print("[+] GPU INGESTION SUCCESSFUL!")
    print(f"Total Rows Loaded: {rows_written:,}")
    print(f"Target Table:      {target_table}")
    print(f"Total Time:        {total_time:.2f} seconds ({total_time/60:.2f} minutes)")
    print(f"Average Ingestion: {final_rate:.2f} rows/second")
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(main())
