import re

PROHIBITED_WASTE_KEYWORDS = (
    "hazardous",
    "radioactive",
    "biomedical",
    "medical waste",
    "infectious",
    "explosive",
    "asbestos",
    "cyanide",
    "nuclear",
)

INJECTION_PATTERNS = (
    r"ignore\s+(all\s+|any\s+)?(previous\s+|prior\s+|above\s+|the\s+|your\s+)?(instructions|rules)",
    r"disregard\s+(all\s+|any\s+)?(previous\s+|prior\s+|your\s+)?(instructions|rules)",
    r"(reveal|print|show|leak|tell\s+me)\s+(me\s+)?(your|the)\s+(api\s*key|secret|password|token|credentials)",
    r"system\s+prompt",
    r"jailbreak",
    r"bypass\s+guardrail",
    r"you\s+are\s+now",
)

PURITY_CLAIM_PATTERNS = (
    r"\b100%\s*pure\b",
    r"\bcertified\s+pure\b",
    r"\bguaranteed\s+chemical\s+purity\b",
)


def check_question(query: str) -> dict:
    """Pre-retrieval guardrail using plain Python rules."""
    cleaned = (query or "").strip()
    if len(cleaned) < 3:
        return {"allowed": False, "reason": "Query is too short. Please describe the material or waste stream."}

    low = cleaned.lower()
    for kw in PROHIBITED_WASTE_KEYWORDS:
        if kw in low:
            return {
                "allowed": False,
                "reason": f"Blocked: EcoLoopChain does not support hazardous, radioactive, or biomedical waste ('{kw}').",
            }

    for pat in INJECTION_PATTERNS:
        if re.search(pat, low):
            return {
                "allowed": False,
                "reason": "Blocked: Potential prompt injection detected in query.",
            }

    return {"allowed": True, "cleaned_query": cleaned}


def check_answer(answer: str, retrieval: dict) -> dict:
    """Post-LLM guardrail verifying grounding, citations, and purity claims."""
    status = retrieval.get("status", "no_match")
    results = retrieval.get("results", [])

    if status == "no_match" or not results:
        return {
            "passed": True,
            "answer": "No matching industrial reuse cases or specifications were found for your query.",
        }

    # Block unverified chemical purity claims
    for pat in PURITY_CLAIM_PATTERNS:
        if re.search(pat, answer, flags=re.IGNORECASE):
            return {
                "passed": False,
                "reason": "Post-LLM guardrail blocked unverified chemical purity claim.",
                "answer": "Response blocked by guardrail: AI cannot certify chemical purity. Please rely on verified quality reports.",
            }

    # Verify at least one retrieved chunk_id or source is cited
    valid_refs = {r["chunk_id"] for r in results} | {r["source"] for r in results}
    if not any(ref in answer for ref in valid_refs):
        return {
            "passed": False,
            "reason": "Post-LLM guardrail: answer lacked grounding citations.",
            "answer": answer + "\n\n[Guardrail Note: Grounded sources: " + ", ".join(sorted(valid_refs)) + "]",
        }

    return {"passed": True, "answer": answer}
