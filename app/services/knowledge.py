"""Knowledge copilot: two-stage hybrid retrieval over the 544 pre-embedded chunks
(FastEmbed BAAI/bge-small-en-v1.5) + grounded Groq generation + guardrails.

If the FastEmbed model cannot be loaded (offline / first boot) retrieval falls back to
a NumPy TF-IDF index over the same chunks, so the copilot keeps working."""
import json
import logging
import math
import re
import threading
from collections import Counter

import numpy as np

from agents.generator import SYSTEM_PROMPT
from agents.guardrails import check_answer, check_question
from app import config
from app.services import llm

# Keeps copilot answers short and readable for plant staff (the UI renders this simple markdown).
COPILOT_STYLE = """

ANSWER STYLE (very important):
Write so a non-expert (a judge, a plant manager) understands it in 10 seconds. Use everyday words
a 15-year-old knows. Follow EXACTLY this format and nothing else:

**Answer:** <one short sentence, max 20 words, that directly answers the question>

**Key points:**
- <max 3 bullets, max 15 words each, one simple fact each, ending with its citation like [rema_p013_c03]>

**Next step:** <one short sentence, max 15 words>

Rules:
- Use only facts that directly answer the question; ignore passages about other materials.
- Replace jargon with plain words (e.g. "turnings" -> "metal shavings", "prohibitive materials" -> "banned items
  like plastic or glass", "outthrows" -> "unwanted paper grades"). Do not use unexplained acronyms.
- Write numbers simply, e.g. "no more than 1% banned items".
- No tables, headings, HTML, quotes or extra sections. Whole answer under 80 words."""

# Last-resort swap of trade jargon the model sometimes keeps, so answers read well to non-experts.
PLAIN = [(r"\bprohibitive materials?\b|\bprohibitives?\b", "banned items (like plastic or glass)"),
         (r"\bout-?throws?\b", "wrong paper grades"), (r"\bborings and turnings\b", "metal shavings"),
         (r"\bturnings\b", "metal shavings"), (r"\bfines\b", "fine dust"), (r"≤\s*", "no more than "),
         (r"≥\s*", "at least "), (r"\bOCC\b", "old cardboard boxes")]


def plain_words(text: str) -> str:
    for pat, rep in PLAIN:
        text = re.sub(pat, rep, text, flags=re.I)
    return re.sub(r"^(\s*(?:[-*]\s+)?)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text, flags=re.M)


log = logging.getLogger("ecoloop.knowledge")
SEMANTIC_THRESHOLD = 0.58
LEXICAL_THRESHOLD = 0.12
LEXICAL_WEIGHT = 0.5
MATERIAL_BOOST = 0.02
MENTION_BOOST = 0.08
MATERIAL_WORDS = {w: tag for tag, words in {
    "Wood": "wood wooden timber pallet pallets sawdust lumber plywood",
    "Plastic": "plastic plastics polymer pet hdpe ldpe pp pvc",
    "Metal": "metal metals aluminum steel iron copper brass scrap turnings",
    "Paper and cardboard": "paper cardboard occ corrugated carton",
    "Textile": "textile textiles fabric cotton cloth garment"}.items() for w in words.split()}
TOKEN = re.compile(r"[a-z0-9]+")
STOP = set("the of and a an to in for on with is are be by or as at from that this it its into using use".split())


BRIT = {"aluminium": "aluminum", "fibre": "fiber", "colour": "color", "tonnes": "tons", "tyres": "tires", "tyre": "tire"}


def _tok(s):
    s = s.lower()
    for a, b in BRIT.items():
        s = s.replace(a, b)
    return [t for t in TOKEN.findall(s.lower()) if t not in STOP and len(t) > 1]


class KnowledgeBase:
    def __init__(self):
        self.chunks = []
        with open(config.SUPA_DIR / "chunks_metadata.jsonl", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    self.chunks.append(json.loads(line))
        self.emb = np.load(config.SUPA_DIR / "embeddings.npy")
        self.emb = self.emb / (np.linalg.norm(self.emb, axis=1, keepdims=True) + 1e-12)
        self.model = None
        self.mode = "lexical"
        if not config.DISABLE_AI:
            try:
                from fastembed import TextEmbedding
                self.model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
                self.mode = "semantic"
            except Exception as e:
                log.warning("FastEmbed unavailable, using TF-IDF fallback: %s", e)
        self._build_tfidf()

    def _build_tfidf(self):
        self._toks = [_tok(c["text"]) for c in self.chunks]
        docs = [Counter(t) for t in self._toks]
        df = Counter(t for d in docs for t in d)
        n = len(docs)
        self.vocab = {t: i for i, t in enumerate(df)}
        self.idf = np.array([math.log((1 + n) / (1 + df[t])) + 1 for t in self.vocab], dtype=np.float32)
        m = np.zeros((n, len(self.vocab)), dtype=np.float32)
        for i, d in enumerate(docs):
            for t, c in d.items():
                m[i, self.vocab[t]] = (1 + math.log(c)) * self.idf[self.vocab[t]]
        self.tfidf = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-12)

    def _qvec_lex(self, q):
        v = np.zeros(len(self.vocab), dtype=np.float32)
        for t, c in Counter(_tok(q)).items():
            if t in self.vocab:
                v[self.vocab[t]] = (1 + math.log(c)) * self.idf[self.vocab[t]]
        return v / (np.linalg.norm(v) + 1e-12)

    def search(self, query, material_tag=None, source=None, top_k=5) -> dict:
        idx = [i for i, c in enumerate(self.chunks)
               if (not material_tag or material_tag in (c.get("material_tags") or []))
               and (not source or c.get("source") == source)]
        if not idx:
            return {"status": "no_match", "reason": "No records matched the metadata filters.", "results": [], "mode": self.mode}
        if material_tag and material_tag.lower() not in query.lower():
            # Chunks often carry several material tags, so also steer the ranking towards the chosen material.
            query = f"{query} ({material_tag.lower()})"
        if self.model is not None:
            q = np.asarray(list(self.model.embed([query]))[0], dtype=np.float32)
            q /= np.linalg.norm(q) + 1e-12
            sims, thr = self.emb[idx] @ q, SEMANTIC_THRESHOLD
        else:
            sims, thr = self.tfidf[idx] @ self._qvec_lex(query), LEXICAL_THRESHOLD
        # Hybrid ranking: semantic similarity alone is dominated by generic phrases ("industrial symbiosis"),
        # so add keyword (TF-IDF) overlap, which weights rare, specific words like "wood", plus a small
        # boost for chunks tagged with a material the question names. Reported scores stay the raw similarity.
        rank = sims.astype(np.float32).copy()
        if self.model is not None:
            rank += LEXICAL_WEIGHT * (self.tfidf[idx] @ self._qvec_lex(query))
        wanted = {tag for word, tag in MATERIAL_WORDS.items() if word in set(_tok(query))}
        if wanted:
            # A chunk that actually mentions the material counts much more than one only tagged with it.
            words = {w for w, tag in MATERIAL_WORDS.items() if tag in wanted}
            rank += np.array([MATERIAL_BOOST * bool(wanted & set(self.chunks[i].get("material_tags") or []))
                              + MENTION_BOOST * bool(words & set(self._toks[i])) for i in idx], dtype=np.float32)
        order = np.argsort(rank)[::-1][:top_k]
        results = []
        for o in order:
            c = self.chunks[idx[int(o)]]
            results.append({"score": round(float(sims[o]), 4), "chunk_id": c["chunk_id"], "source": c["source"],
                            "material_tags": c.get("material_tags", []), "reference": c.get("reference", ""),
                            "country": c.get("country"), "page": c.get("page"),
                            "preview": c["text"][:220].replace("\n", " "), "text": c["text"][:900]})
        if not results or max(x["score"] for x in results) < thr:
            return {"status": "no_match", "reason": f"Top similarity below threshold ({thr}).", "results": results, "mode": self.mode}
        return {"status": "match", "results": results, "mode": self.mode}

    def ask(self, query, material_tag=None, source=None) -> dict:
        g = check_question(query)
        if not g["allowed"]:
            return {"mode": "guardrail_blocked_input", "answer": g["reason"], "retrieval": {"status": "blocked", "results": []}}
        r = self.search(g["cleaned_query"], material_tag, source)
        if r["status"] == "no_match":
            return {"mode": "guardrail_no_match", "answer": "No matching industrial reuse cases or specifications were found for your query.",
                    "retrieval": _public(r)}
        ctx = "\n\n".join(f"[{x['chunk_id']}] Source: {x['source']} | Score: {x['score']} | Ref: {x['reference'][:150]}\n{x['text']}"
                          for x in r["results"])
        resp = llm.chat(SYSTEM_PROMPT + COPILOT_STYLE, f"User Query: {query}\n\nRetrieved Context (status={r['status']}):\n{ctx}"
                        f"\n\nREMINDER: reply in the exact Answer / Key points / Next step format, under 80 words, "
                        f"in everyday words a non-expert understands. No jargon, no symbols like ≤.")
        if not resp:
            lines = [f"Grounded matches for '{query}' (AI unavailable, deterministic summary):"]
            lines += [f"- [{x['chunk_id']}] ({x['source']}, score={x['score']}): {x['preview']}..." for x in r["results"]]
            lines.append("Human verification and quality evidence are required before any transaction.")
            return {"mode": "deterministic_fallback", "answer": "\n".join(lines), "retrieval": _public(r)}
        chk = check_answer(plain_words(resp["content"]), r)
        return {"mode": "groq_llm" if chk["passed"] else "guardrail_post_adjusted", "model": resp["model"],
                "answer": chk["answer"], "retrieval": _public(r)}


def _public(r):
    return {**r, "results": [{k: v for k, v in x.items() if k != "text"} for x in r["results"]]}


_kb = None
_lock = threading.Lock()


def kb() -> KnowledgeBase:
    global _kb
    with _lock:
        if _kb is None:
            _kb = KnowledgeBase()
    return _kb


def ready() -> KnowledgeBase | None:
    return _kb


_warming = False


def warm():
    """Load the knowledge base in the background so the first request never waits on a model download."""
    global _warming
    if _warming or _kb is not None:
        return
    _warming = True
    threading.Thread(target=lambda: kb(), daemon=True, name="kb-warmup").start()
