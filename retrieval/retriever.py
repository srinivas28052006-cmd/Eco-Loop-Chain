import json
from pathlib import Path
import numpy as np
from fastembed import TextEmbedding

BASE_DIR = Path(__file__).resolve().parent.parent
SUPA_DIR = BASE_DIR / "Data" / "supabase"
MODEL_NAME = "BAAI/bge-small-en-v1.5"
SIMILARITY_THRESHOLD = 0.58


class HybridRetriever:
    def __init__(self, supa_dir: Path = SUPA_DIR):
        self.embeddings = np.load(supa_dir / "embeddings.npy")
        self.chunks = []
        with open(supa_dir / "chunks_metadata.jsonl", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    self.chunks.append(json.loads(line))
        self.model = TextEmbedding(model_name=MODEL_NAME)

    def search(
        self,
        query: str,
        material_tag: str | None = None,
        source: str | None = None,
        top_k: int = 5,
        threshold: float = SIMILARITY_THRESHOLD,
    ) -> dict:
        # Stage 1: Hard Metadata Pre-Filtering
        candidate_indices = []
        for idx, ch in enumerate(self.chunks):
            if material_tag and material_tag not in ch.get("material_tags", []):
                continue
            if source and ch.get("source") != source:
                continue
            candidate_indices.append(idx)

        if not candidate_indices:
            return {
                "status": "no_match",
                "reason": "No records matched the specified metadata filters.",
                "results": [],
            }

        # Stage 2: Semantic Cosine Similarity
        q_vec = list(self.model.embed([query]))[0]
        q_norm = q_vec / (np.linalg.norm(q_vec) + 1e-12)

        sub_emb = self.embeddings[candidate_indices]
        norms = np.linalg.norm(sub_emb, axis=1, keepdims=True) + 1e-12
        sims = (sub_emb / norms) @ q_norm

        ranked_local = np.argsort(sims)[::-1][:top_k]
        results = []
        for loc_idx in ranked_local:
            score = float(sims[loc_idx])
            ch = self.chunks[candidate_indices[int(loc_idx)]]
            results.append({
                "score": round(score, 4),
                "chunk_id": ch["chunk_id"],
                "source": ch["source"],
                "material_tags": ch["material_tags"],
                "reference": ch.get("reference", ""),
                "preview": ch["text"][:130].replace("\n", " "),
            })

        # Stage 3: No-Match Guardrail
        if not results or results[0]["score"] < threshold:
            return {
                "status": "no_match",
                "reason": f"Top similarity ({results[0]['score'] if results else 0.0}) is below threshold ({threshold}).",
                "results": results,
            }

        return {"status": "match", "results": results}


def main():
    retriever = HybridRetriever()
    tests = [
        {"query": "food grade plastic packaging recycling", "material_tag": "Plastic", "source": None},
        {"query": "nonferrous aluminum scrap specification", "material_tag": "Metal", "source": "ReMA_ISRI_2026"},
        {"query": "best family thriller movie", "material_tag": None, "source": None},
    ]

    for i, t in enumerate(tests, start=1):
        print(f"\n=== Test {i}: '{t['query']}' (material_tag={t['material_tag']}, source={t['source']}) ===")
        out = retriever.search(t["query"], material_tag=t["material_tag"], source=t["source"], top_k=5)
        print(f"Status: {out['status']}" + (f" | Reason: {out['reason']}" if "reason" in out else ""))
        for rank, r in enumerate(out["results"], start=1):
            print(f"  {rank}. [{r['score']}] {r['chunk_id']} ({r['source']}) -> {r['preview']}...")


if __name__ == "__main__":
    main()
