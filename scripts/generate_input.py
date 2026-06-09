#!/usr/bin/env python3
# Script to generate embedding vector for a given text using nomic-embed-text via local Ollama.

import json
import sys
import argparse
import urllib.request

OLLAMA_URL = "http://localhost:11434/api/embed"
DEFAULT_INPUT = "I am looking for a sleek and compact wireless device for my modern electronics setup."

def get_embedding(text):
    payload = {
        "model": "nomic-embed-text",
        "input": text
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
        print(f"[-] Error getting embedding from Ollama: {e}", file=sys.stderr)
        sys.exit(1)

def main():
    parser = argparse.ArgumentParser(description="Generate embedding vector from input text.")
    parser.add_argument('text', nargs='?', default=DEFAULT_INPUT, help="The input text to embed.")
    parser.add_argument('--output', '-o', default='input_vector.json', help="File to save the JSON vector to.")
    args = parser.parse_args()

    print(f"[*] Text: '{args.text}'", file=sys.stderr)
    print(f"[*] Model: 'nomic-embed-text'", file=sys.stderr)
    print(f"[*] Requesting embedding from Ollama local service...", file=sys.stderr)
    
    vector = get_embedding(args.text)
    
    print(f"[+] Success! Generated {len(vector)}-dimensional vector.", file=sys.stderr)
    
    # Print the JSON vector array to stdout
    print(json.dumps(vector))
    
    # Save to file
    with open(args.output, 'w') as f:
        json.dump(vector, f)
    print(f"[+] Vector saved to {args.output}", file=sys.stderr)

if __name__ == "__main__":
    main()
