import csv
import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from pypdf import PdfReader

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "Data"
OUT_DIR = BASE_DIR / "Data" / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)

NS = {"main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def clean_str(val: str) -> str:
    if val is None:
        return ""
    s = re.sub(r"\s+", " ", str(val)).strip()
    return "" if s.upper() in {"NA", "N/A", "NONE", "NULL", "-"} else s


def load_xlsx_sheets(xlsx_path: Path):
    with zipfile.ZipFile(xlsx_path, "r") as z:
        sst = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("main:si", NS):
                sst.append("".join(t.text or "" for t in si.findall(".//main:t", NS)))

        def parse_sheet(sheet_xml: str):
            root = ET.fromstring(z.read(sheet_xml))
            rows = []
            for r in root.findall(".//main:row", NS):
                vals = []
                for c in r.findall("main:c", NS):
                    t = c.attrib.get("t")
                    v = c.find("main:v", NS)
                    val = v.text if v is not None else ""
                    if t == "s" and val != "":
                        val = sst[int(val)]
                    vals.append(clean_str(val))
                if any(vals):
                    rows.append(vals)
            return rows

        # Sheet 1: Information about the Dataset
        info_rows = parse_sheet("xl/worksheets/sheet1.xml")
        info_out = OUT_DIR / "symba_dataset_info.json"
        with open(info_out, "w", encoding="utf-8") as f:
            json.dump({"rows": info_rows}, f, indent=2, ensure_ascii=False)

        # Sheet 2: Database IS Solutions
        db_rows = parse_sheet("xl/worksheets/sheet2.xml")
        headers = [h if h else f"col_{i}" for i, h in enumerate(db_rows[0])]
        seen = set()
        cleaned = []
        for row in db_rows[1:]:
            padded = row + [""] * (len(headers) - len(row))
            record = dict(zip(headers, padded[: len(headers)]))
            key = (record.get("IS Solution", ""), record.get("Country", ""), record.get("Description", "")[:80])
            if key in seen or not record.get("IS Solution"):
                continue
            seen.add(key)
            cleaned.append(record)

        out_csv = OUT_DIR / "symba_is_solutions.csv"
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()
            writer.writerows(cleaned)

        return len(cleaned), cleaned[:3], headers


def extract_pdf(pdf_path: Path, out_name: str, source_label: str):
    reader = PdfReader(str(pdf_path))
    rows = []
    for idx, page in enumerate(reader.pages, start=1):
        text = clean_str(page.extract_text() or "")
        if text:
            rows.append({
                "source": source_label,
                "page": idx,
                "char_count": len(text),
                "text": text,
            })
    out_csv = OUT_DIR / out_name
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["source", "page", "char_count", "text"])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows), rows[:3]


def map_mvp_category(raw_label: str) -> str:
    low = raw_label.lower()
    if "plastic" in low:
        return "Plastic"
    if "metal" in low or "aluminum" in low or "steel" in low:
        return "Metal"
    if "textile" in low or "fabric" in low:
        return "Textile"
    if "paper" in low or "cardboard" in low:
        return "Paper and cardboard"
    if "wood" in low:
        return "Wood"
    return "Other/ManualConfirmation"


def index_image_zip(zip_path: Path, out_name: str, dataset_name: str):
    rows = []
    with zipfile.ZipFile(zip_path, "r") as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            ext = Path(info.filename).suffix.lower()
            if ext not in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
                continue
            parts = Path(info.filename).parts
            raw_cat = parts[-2] if len(parts) >= 2 else "unknown"
            rows.append({
                "dataset": dataset_name,
                "file_path": info.filename,
                "raw_category": raw_cat,
                "mvp_category": map_mvp_category(raw_cat),
                "file_size_bytes": info.file_size,
            })
    out_csv = OUT_DIR / out_name
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["dataset", "file_path", "raw_category", "mvp_category", "file_size_bytes"])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows), rows[:3]


def main():
    print("=== Phase 1: Load and Clean Data ===")

    symba_count, symba_sample, _ = load_xlsx_sheets(DATA_DIR / "Database of IS Solutions_v3.0.xlsx")
    print(f"\n1. symba_is_solutions.csv: {symba_count} rows")
    for r in symba_sample:
        print("  -", r.get("Category"), "|", r.get("IS Solution"), "|", r.get("Country"), "| Score:", r.get("Single Score"))

    rema_count, rema_sample = extract_pdf(DATA_DIR / "2026-January-ReMA_ISRI_Specifications.pdf", "rema_specifications.csv", "ReMA_ISRI_2026")
    print(f"\n2. rema_specifications.csv: {rema_count} pages")
    for r in rema_sample:
        print(f"  - Page {r['page']} ({r['char_count']} chars): {r['text'][:100]}...")

    doc_count, doc_sample = extract_pdf(DATA_DIR / "88800320-0e6d-40f9-b25d-3a068e46f69e.pdf", "reference_document.csv", "Reference_PDF")
    print(f"\n3. reference_document.csv: {doc_count} pages")
    for r in doc_sample:
        print(f"  - Page {r['page']} ({r['char_count']} chars): {r['text'][:100]}...")

    tn_count, tn_sample = index_image_zip(DATA_DIR / "dataset-resized.zip", "trashnet_images.csv", "TrashNet")
    print(f"\n4. trashnet_images.csv: {tn_count} images")
    for r in tn_sample:
        print("  -", r["file_path"], "|", r["raw_category"], "->", r["mvp_category"])

    rw_count, rw_sample = index_image_zip(DATA_DIR / "realwaste.zip", "realwaste_images.csv", "RealWaste")
    print(f"\n5. realwaste_images.csv: {rw_count} images")
    for r in rw_sample:
        print("  -", r["file_path"], "|", r["raw_category"], "->", r["mvp_category"])


if __name__ == "__main__":
    main()
