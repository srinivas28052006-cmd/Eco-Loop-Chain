import csv
import json
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "Data" / "processed"
OUT_FILE = PROCESSED_DIR / "chunks.jsonl"

MAX_CHARS = 1600  # ~400 tokens
OVERLAP_CHARS = 200  # ~50 tokens


def detect_material_tags(text: str) -> list[str]:
    low = text.lower()
    tags = []
    if any(k in low for k in ("plastic", "polymer", "pet", "hdpe", "ldpe", "pp", "pvc", "bioplastic")):
        tags.append("Plastic")
    if any(k in low for k in ("metal", "steel", "aluminum", "aluminium", "copper", "ferrous", "nonferrous", "scrap")):
        tags.append("Metal")
    if any(k in low for k in ("textile", "fabric", "cotton", "garment", "fiber", "fibre")):
        tags.append("Textile")
    if any(k in low for k in ("paper", "cardboard", "corrugated", "pulp", "occ")):
        tags.append("Paper and cardboard")
    if any(k in low for k in ("wood", "timber", "sawdust", "pallet", "biomass")):
        tags.append("Wood")
    return tags or ["General"]


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def recursive_sentence_chunk(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP_CHARS) -> list[str]:
    if len(text) <= max_chars:
        return [text.strip()] if text.strip() else []

    sentences = split_sentences(text)
    chunks = []
    current = ""

    for sent in sentences:
        if len(sent) > max_chars:
            # Fallback hard split for unusually long single sentences/tables
            if current:
                chunks.append(current.strip())
                current = ""
            for i in range(0, len(sent), max_chars - overlap):
                piece = sent[i : i + max_chars].strip()
                if piece:
                    chunks.append(piece)
            continue

        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current.strip())
            tail = current[-overlap:].strip() if overlap and current else ""
            current = f"{tail} {sent}".strip() if tail else sent

    if current.strip():
        chunks.append(current.strip())

    return chunks


def chunk_symba() -> list[dict]:
    chunks = []
    path = PROCESSED_DIR / "symba_is_solutions.csv"
    with open(path, encoding="utf-8") as f:
        for idx, row in enumerate(csv.DictReader(f), start=1):
            desc = row.get("Description", "").strip()
            if not desc:
                continue
            header_parts = [
                f"Category: {row.get('Category', '')}",
                f"IS Solution: {row.get('IS Solution', '')}",
                f"Sector: {row.get('Industrial Sector', '')}",
                f"Secondary Raw Materials: {row.get('Secondary raw materials', '')}",
                f"Waste: {row.get('Waste', '')}",
                f"Country: {row.get('Country', '')}",
                f"Readiness Score: {row.get('Single Score', '')}",
            ]
            prefix = " | ".join(p for p in header_parts if not p.endswith(": "))
            full_text = f"{prefix}\n{desc}"
            chunks.append({
                "chunk_id": f"symba_{idx:04d}",
                "source": "SYMBA_IS_Solutions_v3.0",
                "category": row.get("Category", ""),
                "industrial_sector": row.get("Industrial Sector", ""),
                "material_tags": detect_material_tags(full_text),
                "country": row.get("Country", ""),
                "single_score": row.get("Single Score", ""),
                "page": None,
                "reference": row.get("Reference", ""),
                "text": full_text,
            })
    return chunks


def chunk_pdf_csv(filename: str, source_name: str, prefix: str) -> list[dict]:
    chunks = []
    path = PROCESSED_DIR / filename
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            page = int(row["page"])
            text = row.get("text", "").strip()
            if not text:
                continue
            for c_idx, piece in enumerate(recursive_sentence_chunk(text), start=1):
                chunks.append({
                    "chunk_id": f"{prefix}_p{page:03d}_c{c_idx:02d}",
                    "source": source_name,
                    "category": "Specification" if "rema" in prefix else "Regulatory_Report",
                    "industrial_sector": "Cross-Sector",
                    "material_tags": detect_material_tags(piece),
                    "country": "USA/Global" if "rema" in prefix else "India",
                    "single_score": "",
                    "page": page,
                    "reference": f"{source_name} (Page {page})",
                    "text": piece,
                })
    return chunks


def main():
    all_chunks = []
    all_chunks.extend(chunk_symba())
    all_chunks.extend(chunk_pdf_csv("rema_specifications.csv", "ReMA_ISRI_2026", "rema"))
    all_chunks.extend(chunk_pdf_csv("reference_document.csv", "CPCB_Annual_Report_2022_23", "cpcb"))

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        for ch in all_chunks:
            f.write(json.dumps(ch, ensure_ascii=False) + "\n")

    print(f"Total chunks saved to {OUT_FILE}: {len(all_chunks)}")
    print("\n--- Sample Chunk 1 (SYMBA Record-Level) ---")
    print(json.dumps(all_chunks[0], indent=2, ensure_ascii=False))
    rema_sample = next(c for c in all_chunks if c["source"] == "ReMA_ISRI_2026" and len(c["text"]) > 300)
    print("\n--- Sample Chunk 2 (ReMA Sentence-Boundary) ---")
    print(json.dumps(rema_sample, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
