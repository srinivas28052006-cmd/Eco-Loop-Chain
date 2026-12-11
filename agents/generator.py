import os
import sys
from pathlib import Path
from dotenv import load_dotenv
from groq import Groq

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
load_dotenv(BASE_DIR / ".env")

from retrieval.retriever import HybridRetriever
from agents.guardrails import check_question, check_answer

SYSTEM_PROMPT = """You are EcoLoopChain AI, an industrial waste-to-resource recovery assistant.

STRICT GROUNDING RULES:
1. Recommend ONLY materials, reuse cases, specifications, and recovery pathways that appear in the retrieved context provided to you.
2. If the retrieved context has status "no_match" or is empty, you MUST clearly state: "No matching industrial reuse cases or specifications were found for your query." Do NOT invent, guess, or extrapolate recommendations from outside knowledge.
3. Always cite the exact source/reference (e.g., chunk_id, ReMA_ISRI_2026, SYMBA_IS_Solutions_v3.0) for every recommendation.
4. Never calculate prices, yields, or inventory quantities yourself—report only the deterministic figures provided by the system.
5. Never certify chemical purity or approve transactions; remind users that human verification and quality evidence are required before confirmation."""


class EcoLoopGenerator:
    def __init__(self):
        self.retriever = HybridRetriever()
        self.api_key = os.getenv("GROQ_API_KEY", "")
        self.model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
        self.fallback_model = os.getenv("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
        self.temperature = float(os.getenv("GROQ_TEMPERATURE", "0.2"))
        self.max_tokens = int(os.getenv("GROQ_MAX_TOKENS", "500"))
        self.client = (
            Groq(api_key=self.api_key)
            if self.api_key and not self.api_key.startswith("your_")
            else None
        )

    def _deterministic_fallback(self, query: str, retrieval: dict) -> str:
        if retrieval["status"] == "no_match" or not retrieval["results"]:
            return "No matching industrial reuse cases or specifications were found for your query."
        lines = [f"Grounded matches for '{query}' (deterministic fallback):"]
        for r in retrieval["results"]:
            lines.append(
                f"- [{r['chunk_id']}] ({r['source']}, score={r['score']}): {r['preview']}..."
            )
        lines.append("Note: Human verification and quality evidence are required before transaction approval.")
        return "\n".join(lines)

    def generate(self, query: str, material_tag: str | None = None, source: str | None = None) -> dict:
        q_check = check_question(query)
        if not q_check["allowed"]:
            return {
                "mode": "guardrail_blocked_input",
                "model": self.model,
                "answer": q_check["reason"],
                "retrieval": {"status": "blocked", "results": []},
            }

        retrieval = self.retriever.search(q_check["cleaned_query"], material_tag=material_tag, source=source, top_k=5)

        if retrieval["status"] == "no_match":
            return {
                "mode": "guardrail_no_match",
                "model": self.model,
                "answer": "No matching industrial reuse cases or specifications were found for your query.",
                "retrieval": retrieval,
            }

        context_lines = []
        for r in retrieval["results"]:
            context_lines.append(
                f"[{r['chunk_id']}] Source: {r['source']} | Score: {r['score']} | Ref: {r['reference']}\n{r['preview']}"
            )
        context_block = "\n\n".join(context_lines)

        if not self.client:
            return {
                "mode": "deterministic_fallback",
                "model": "none (GROQ_API_KEY not configured)",
                "answer": self._deterministic_fallback(query, retrieval),
                "retrieval": retrieval,
            }

        user_msg = f"User Query: {query}\n\nRetrieved Context (status={retrieval['status']}):\n{context_block}"
        for mdl in (self.model, self.fallback_model):
            try:
                resp = self.client.chat.completions.create(
                    model=mdl,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_msg},
                    ],
                )
                raw_answer = resp.choices[0].message.content
                a_check = check_answer(raw_answer, retrieval)
                return {
                    "mode": "groq_llm" if a_check["passed"] else "guardrail_post_adjusted",
                    "model": mdl,
                    "answer": a_check["answer"],
                    "retrieval": retrieval,
                }
            except Exception:
                continue

        return {
            "mode": "deterministic_fallback",
            "model": "fallback_after_error",
            "answer": self._deterministic_fallback(query, retrieval),
            "retrieval": retrieval,
        }


def main():
    gen = EcoLoopGenerator()
    scenarios = [
        {"query": "food grade plastic packaging recycling", "material_tag": "Plastic"},
        {"query": "best family thriller movie", "material_tag": None},
    ]
    for i, sc in enumerate(scenarios, start=1):
        print(f"\n=== Scenario {i}: '{sc['query']}' ===")
        out = gen.generate(sc["query"], material_tag=sc["material_tag"])
        print(f"Mode: {out['mode']} | Model: {out['model']}")
        print(out["answer"])


if __name__ == "__main__":
    main()
