#!/usr/bin/env python3
# Highly-optimized memory-efficient synthetic product generator
# Generates 10 million rows containing: [id, name, category, description]

import csv
import random
import sys
import time

CATEGORIES = ["electronics", "clothing", "home", "sports", "beauty", "books", "toys", "automotive", "grocery", "garden"]
ADJECTIVES = ["Premium", "Sleek", "Ultra", "Eco-Friendly", "Smart", "Ergonomic", "Compact", "Heavy-Duty", "Wireless", "Pro"]
NOUNS = ["Gadget", "Pack", "Kit", "Device", "Organizer", "System", "Apparel", "Bottle", "Charger", "Station"]

def generate_product_details(prod_id, category):
    adj = random.choice(ADJECTIVES)
    noun = random.choice(NOUNS)
    name = f"{adj} {noun} #{prod_id}"
    desc = f"High-quality {adj.lower()} {noun.lower()} designed for modern {category} needs. Durable, efficient, and rated 5-stars."
    return name, desc

def main():
    total_rows = 10_000_000
    chunk_size = 100_000
    csv_path = "/home/admin_mtoscano_altostrat_com/products.csv"
    
    print("=" * 80)
    print(f"GENERATING SYNTHETIC DATA: {total_rows:,} Products")
    print(f"Output CSV Path: {csv_path}")
    print("=" * 80)
    
    start_time = time.time()
    
    with open(csv_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(["id", "name", "category", "description"])
        
        for chunk in range(total_rows // chunk_size):
            rows = []
            start_id = chunk * chunk_size + 1
            for i in range(chunk_size):
                prod_id = start_id + i
                cat = random.choice(CATEGORIES)
                name, desc = generate_product_details(prod_id, cat)
                rows.append([prod_id, name, cat, desc])
            writer.writerows(rows)
            
            elapsed = time.time() - start_time
            progress = ((chunk + 1) * chunk_size) / total_rows * 100
            rate = ((chunk + 1) * chunk_size) / elapsed
            eta = (total_rows - ((chunk + 1) * chunk_size)) / rate if rate > 0 else 0
            
            sys.stdout.write(
                f"\r[Progress] {progress:6.2f}% | Generated: {((chunk + 1) * chunk_size):,}/{total_rows:,} | "
                f"Rate: {rate:8.1f} rows/sec | ETA: {eta:.1f}s"
            )
            sys.stdout.flush()
            
    total_time = time.time() - start_time
    print("\n" + "=" * 80)
    print("[+] SYNTHETIC DATA GENERATION SUCCESSFUL!")
    print(f"Total Products:      {total_rows:,}")
    print(f"Total Time:          {total_time:.2f} seconds ({total_time/60:.2f} minutes)")
    print(f"Average Generation:  {total_rows/total_time:.2f} rows/second")
    print("=" * 80)

if __name__ == "__main__":
    main()
