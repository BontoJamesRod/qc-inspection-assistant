"""Quick health check: run this any time to confirm the setup still works.

    python src/check_setup.py
"""
import time

import ollama
from sentence_transformers import SentenceTransformer, util

# 1. Embedding model (piece 3) - downloads ~90 MB the first time
print("Loading embedding model...")
embedder = SentenceTransformer("all-MiniLM-L6-v2")
a, b, c = embedder.encode(["broken seam", "open stitching", "shipping delay"])
print(f"  vector length: {len(a)}")
print(f"  'broken seam' vs 'open stitching': {util.cos_sim(a, b).item():.2f}  (similar meaning)")
print(f"  'broken seam' vs 'shipping delay': {util.cos_sim(a, c).item():.2f}  (different meaning)")

# 2. Local LLM through Ollama (piece 6)
print("\nAsking llama3.2:3b a test question...")
start = time.time()
reply = ollama.chat(
    model="llama3.2:3b",
    messages=[{"role": "user", "content": "In one sentence: what is a pre-shipment inspection?"}],
    options={"temperature": 0.1},
)
print(f"  answer: {reply['message']['content'].strip()}")
print(f"  took {time.time() - start:.1f} seconds")

print("\nSetup OK")
