#!/usr/bin/env python3
import os
import random
import csv
import time

output_file = os.path.expanduser("~/vectors_10m.csv")
total_rows = 10_000_000
chunk_size = 50_000
dims = 768


print("=" * 60)
print(f"GENERATING 10M UNIQUE VECTORS FOR RECALL BENCHMARK")
print("=" * 60)

start_time = time.time()

with open(output_file, 'w', newline='') as f:
    writer = csv.writer(f)
    for chunk in range(total_rows // chunk_size):
        rows = []
        for _ in range(chunk_size):
            # Generate 768 unique random floats per row
            vec_str = "[" + ",".join(f"{random.random():.6f}" for _ in range(dims)) + "]"
            rows.append([vec_str])
        writer.writerows(rows)
        
        progress = ((chunk + 1) * chunk_size)
        print(f"Progress: {progress:,} / {total_rows:,} rows")

print(f"\nDone! CSV created in {time.time() - start_time:.2f} seconds.")