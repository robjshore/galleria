#!/usr/bin/env python3
"""
End-to-end pipeline: OCR → Split → Classify Amendments.

Takes PDFs from docs/, OCRs them, splits into constituent documents,
classifies amendments by sub-type, and outputs to categorized folders.

Runs steps in parallel for throughput.
"""

import io
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from pathlib import Path

from google.cloud import documentai_v1 as documentai
from PyPDF2 import PdfReader, PdfWriter

# Configuration
PROJECT_ID = "843597862605"
LOCATION = "us"
SPLITTER_PROCESSOR_ID = "91201ebb5f5d8a0b"
CLASSIFIER_PROCESSOR_ID = "4befa0ddf5179e33"
MAX_PAGES = 15  # Document AI page limit for splitter

DOCS_DIR = Path("/home/robjshore/galleria-aps/batch_upload/all_docs")
OCR_DIR = Path("/home/robjshore/galleria-aps/batch_ocrd")
SPLIT_DIR = Path("/home/robjshore/galleria-aps/batch_split")
OUTPUT_DIR = Path("/home/robjshore/galleria-aps/batch_classified")

# Parallelism settings (32-core, 32GB RAM)
OCR_WORKERS = 8          # CPU-bound; each ocrmypdf spawns ~4-6 tesseract threads
API_WORKERS = 10         # I/O-bound; Document AI quota is 120 req/min


def ocr_pdf(input_path: Path, output_path: Path) -> str:
    """Compress with Ghostscript and add OCR layer."""
    if output_path.exists():
        return f"[skip] {output_path.name}"

    subprocess.run([
        "gs", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.4",
        "-dPDFSETTINGS=/ebook", "-dNOPAUSE", "-dQUIET", "-dBATCH",
        "-dColorImageResolution=100", "-dGrayImageResolution=100",
        "-dMonoImageResolution=150",
        f"-sOutputFile={output_path}", str(input_path)
    ], check=True)

    subprocess.run([
        "ocrmypdf", "--redo-ocr", "--optimize", "1",
        str(output_path), str(output_path)
    ], check=True, capture_output=True)

    return f"[done] {output_path.name}"


def create_pdf_chunk(reader: PdfReader, start_page: int, end_page: int) -> bytes:
    """Create a PDF chunk from a range of pages."""
    writer = PdfWriter()
    for page_num in range(start_page, min(end_page, len(reader.pages))):
        writer.add_page(reader.pages[page_num])
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def split_pdf(file_path: Path) -> list:
    """Split a PDF into constituent documents using Document AI splitter."""
    # Skip if already split
    base = file_path.stem
    existing = list(SPLIT_DIR.glob(f"{base}_*.pdf"))
    if existing:
        return existing

    client = documentai.DocumentProcessorServiceClient(
        client_options={"api_endpoint": f"{LOCATION}-documentai.googleapis.com"}
    )
    splitter_name = client.processor_path(PROJECT_ID, LOCATION, SPLITTER_PROCESSOR_ID)

    reader = PdfReader(file_path)
    total_pages = len(reader.pages)
    all_entities = []

    for chunk_start in range(0, total_pages, MAX_PAGES):
        chunk_end = min(chunk_start + MAX_PAGES, total_pages)
        chunk_content = create_pdf_chunk(reader, chunk_start, chunk_end)

        raw_document = documentai.RawDocument(content=chunk_content, mime_type="application/pdf")
        request = documentai.ProcessRequest(name=splitter_name, raw_document=raw_document)
        result = client.process_document(request=request)

        for entity in result.document.entities:
            adjusted = {
                "type": entity.type_,
                "start_page": chunk_start,
                "end_page": chunk_start,
            }
            if entity.page_anchor and entity.page_anchor.page_refs:
                refs = entity.page_anchor.page_refs
                adjusted["start_page"] = chunk_start + int(refs[0].page)
                adjusted["end_page"] = chunk_start + int(refs[-1].page) if len(refs) > 1 else adjusted["start_page"]
            all_entities.append(adjusted)

    # Write split documents
    all_entities.sort(key=lambda x: x["start_page"])
    output_files = []

    for i, entity in enumerate(all_entities):
        writer = PdfWriter()
        for page_num in range(entity["start_page"], entity["end_page"] + 1):
            if page_num < len(reader.pages):
                writer.add_page(reader.pages[page_num])

        if len(writer.pages) == 0:
            continue

        doc_type = (entity["type"] or "section").replace("/", "-").replace(" ", "_")
        output_file = SPLIT_DIR / f"{base}_{i+1:02d}_{doc_type}.pdf"

        with open(output_file, "wb") as f:
            writer.write(f)
        output_files.append(output_file)

    return output_files


def classify_amendment(file_path: Path) -> tuple:
    """Classify an amendment PDF. Returns (file_path, sub_type)."""
    client = documentai.DocumentProcessorServiceClient(
        client_options={"api_endpoint": f"{LOCATION}-documentai.googleapis.com"}
    )
    classifier_name = client.processor_path(PROJECT_ID, LOCATION, CLASSIFIER_PROCESSOR_ID)

    content = file_path.read_bytes()
    raw_document = documentai.RawDocument(content=content, mime_type="application/pdf")
    request = documentai.ProcessRequest(name=classifier_name, raw_document=raw_document)
    result = client.process_document(request=request)

    if result.document.entities:
        best = max(result.document.entities, key=lambda e: e.confidence or 0)
        return (file_path, best.type_)
    return (file_path, "unknown")


def main():
    OCR_DIR.mkdir(exist_ok=True)
    SPLIT_DIR.mkdir(exist_ok=True)
    OUTPUT_DIR.mkdir(exist_ok=True)

    pdf_files = sorted(DOCS_DIR.glob("*.pdf"))
    print(f"Pipeline: {len(pdf_files)} files → OCR → Split → Classify")
    print(f"Workers: OCR={OCR_WORKERS} (CPU), API={API_WORKERS} (I/O)")
    print(f"{'='*50}")

    # All three pools run concurrently; files flow through as they finish each stage
    ocr_pool = ProcessPoolExecutor(max_workers=OCR_WORKERS)
    split_pool = ThreadPoolExecutor(max_workers=API_WORKERS)
    classify_pool = ThreadPoolExecutor(max_workers=API_WORKERS)

    split_futures = {}
    classify_futures = {}

    # Submit all OCR jobs
    ocr_futures = {
        ocr_pool.submit(ocr_pdf, pdf, OCR_DIR / pdf.name): pdf
        for pdf in pdf_files
    }

    # As OCR completes, submit to split
    for future in as_completed(ocr_futures):
        src = ocr_futures[future]
        try:
            print(f"  [ocr] {future.result()}")
            ocr_path = OCR_DIR / src.name
            sf = split_pool.submit(split_pdf, ocr_path)
            split_futures[sf] = ocr_path
        except Exception as e:
            print(f"  [ocr][error] {src.name}: {e}")

    ocr_pool.shutdown(wait=False)

    # As splits complete, submit amendments to classify
    for future in as_completed(split_futures):
        src = split_futures[future]
        try:
            results = future.result()
            amendments = [f for f in results if f.name.endswith("_Amendment.pdf")]
            print(f"  [split] {src.name}: {len(results)} segments, {len(amendments)} amendments")
            for amendment in amendments:
                cf = classify_pool.submit(classify_amendment, amendment)
                classify_futures[cf] = amendment
        except Exception as e:
            print(f"  [split][error] {src.name}: {e}")

    split_pool.shutdown(wait=False)

    # Collect classification results
    for future in as_completed(classify_futures):
        try:
            file_path, sub_type = future.result()
            print(f"  [classify] {file_path.name} → {sub_type}")
            type_dir = OUTPUT_DIR / sub_type
            type_dir.mkdir(exist_ok=True)
            shutil.copy2(file_path, type_dir / file_path.name)
        except Exception as e:
            print(f"  [classify][error] {classify_futures[future].name}: {e}")

    classify_pool.shutdown(wait=False)

    # Summary
    print(f"\n{'='*50}")
    print("Done! Classification summary:")
    print(f"{'='*50}")
    if OUTPUT_DIR.exists():
        for type_dir in sorted(OUTPUT_DIR.iterdir()):
            if type_dir.is_dir():
                count = len(list(type_dir.glob("*.pdf")))
                print(f"  {type_dir.name}: {count} files")


if __name__ == "__main__":
    main()
