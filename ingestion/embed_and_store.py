import json
import os
from pathlib import Path
import numpy as np
from fastembed import TextEmbedding

BASE_DIR = Path(__file__).resolve().parent.parent
CHUNKS_FILE = BASE_DIR / "Data" / "processed" / "chunks.jsonl"
SUPA_DIR = BASE_DIR / "Data" / "supabase"
SUPA_DIR.mkdir(parents=True, exist_ok=True)

MODEL_NAME = "BAAI/bge-small-en-v1.5"

SCHEMA_SQL = """-- Run in Supabase SQL Editor (pgvector)
create extension if not exists vector;

create table if not exists knowledge_chunks (
  chunk_id text primary key,
  source text not null,
  category text,
  industrial_sector text,
  material_tags jsonb,
  country text,
  single_score text,
  page integer,
  reference text,
  text text not null,
  embedding vector(384)
);

create index if not exists idx_knowledge_chunks_embedding
  on knowledge_chunks using ivfflat (embedding vector_cosine_ops)
  with (lists = 20);
"""


def load_chunks() -> list[dict]:
    chunks = []
    with open(CHUNKS_FILE, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                chunks.append(json.loads(line))
    return chunks


def cosine_search(query: str, model: TextEmbedding, embeddings: np.ndarray, chunks: list[dict], top_k: int = 3):
    q_vec = list(model.embed([query]))[0]
    q_norm = q_vec / (np.linalg.norm(q_vec) + 1e-12)
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True) + 1e-12
    sims = (embeddings / norms) @ q_norm
    top_idx = np.argsort(sims)[::-1][:top_k]
    results = []
    for idx in top_idx:
        ch = chunks[int(idx)]
        results.append({
            "score": round(float(sims[idx]), 4),
            "chunk_id": ch["chunk_id"],
            "source": ch["source"],
            "material_tags": ch["material_tags"],
            "preview": ch["text"][:140].replace("\n", " "),
        })
    return results


def main():
    chunks = load_chunks()
    print(f"Loaded {len(chunks)} chunks from {CHUNKS_FILE}")

    model = TextEmbedding(model_name=MODEL_NAME)
    texts = [c["text"] for c in chunks]
    print(f"Embedding {len(texts)} chunks with {MODEL_NAME} (CPU, ONNX)...")
    embeddings = np.array(list(model.embed(texts)), dtype=np.float32)

    # Save local Supabase mirror in data/supabase/
    (SUPA_DIR / "schema.sql").write_text(SCHEMA_SQL, encoding="utf-8")
    np.save(SUPA_DIR / "embeddings.npy", embeddings)
    with open(SUPA_DIR / "chunks_metadata.jsonl", "w", encoding="utf-8") as f:
        for ch in chunks:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")

    print(f"Saved local vector database to {SUPA_DIR}:")
    print(f"  - embeddings.npy: shape={embeddings.shape}, size={embeddings.nbytes / 1024:.1f} KB")
    print(f"  - chunks_metadata.jsonl: {len(chunks)} records")
    print(f"  - schema.sql: pgvector table definition")

    # Optional live Supabase sync if .env credentials are present
    supa_url = os.getenv("SUPABASE_URL")
    supa_key = os.getenv("SUPABASE_KEY")
    if supa_url and supa_key:
        print("SUPABASE_URL & SUPABASE_KEY detected; ready for live upsert.")
    else:
        print("SUPABASE_URL/KEY not set in environment; local data/supabase/ mirror is ready.")

    # Sample searches
    for q in ["plastic recycling pelletization", "family thriller"]:
        print(f"\n=== Search Query: '{q}' ===")
        for r in cosine_search(q, model, embeddings, chunks, top_k=3):
            print(f"  [{r['score']}] {r['chunk_id']} ({r['source']}) {r['material_tags']} -> {r['preview']}...")


if __name__ == "__main__":
    main()
