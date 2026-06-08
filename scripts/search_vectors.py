#!/usr/bin/env python3
# Simple local vector search query client for pgvector Benchmarking Lab
# Generates embedding for a query string and fetches top-K nearest items from PostgreSQL

import json
import sys
import urllib.request
import psycopg

OLLAMA_URL = "http://localhost:11434/api/embed"
DB_DSN = "dbname=admin_mtoscano_altostrat_com user=admin_mtoscano_altostrat_com"

def get_query_embedding(query_text):
    payload = {
        "model": "nomic-embed-text",
        "input": query_text
    }
    req = urllib.request.Request(
        OLLAMA_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req) as response:
            result = json.loads(response.read().decode('utf-8'))
            return result["embeddings"][0]
    except Exception as e:
        print(f"[-] Error getting query embedding from Ollama: {e}")
        sys.exit(1)

def run_search(query_text, limit=5):
    print(f"[*] Generating embedding for query: '{query_text}'...")
    query_vector = get_query_embedding(query_text)
    
    # Format vector as a string list: [val1, val2, ...]
    vector_str = "[" + ",".join(map(str, query_vector)) + "]"
    
    print(f"[*] Executing vector search in PostgreSQL...")
    try:
        conn = psycopg.connect(DB_DSN)
        cur = conn.cursor()
        
        # Use L2 distance (<->) or Cosine distance (<=>)
        # Let's query s1_prototype (1K) and s2_growth (1M)
        query = """
            SELECT id, name, category, description, embedding <=> %s::vector AS distance
            FROM s1_prototype
            ORDER BY distance ASC
            LIMIT %s;
        """
        cur.execute(query, (vector_str, limit))
        rows = cur.fetchall()
        
        print("=" * 80)
        print(f"TOP {limit} VECTOR SEARCH RESULTS (Cosine Distance on s1_prototype)")
        print("=" * 80)
        for row in rows:
            prod_id, name, cat, desc, dist = row
            print(f"ID:       {prod_id}")
            print(f"Name:     {name}")
            print(f"Category: {cat}")
            print(f"Distance: {dist:.4f} (lower = more similar)")
            print(f"Desc:     {desc}")
            print("-" * 80)
            
    except Exception as e:
        print(f"[-] Database query failed: {e}")
    finally:
        if 'conn' in locals() and conn:
            conn.close()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 search_vectors.py \"your search phrase here\"")
        sys.exit(1)
    query_phrase = " ".join(sys.argv[1:])
    run_search(query_phrase)
