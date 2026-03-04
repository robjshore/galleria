#!/usr/bin/env python3
"""
Split PDFs using Google Document AI Splitter Processor.
Reads PDFs from docs_to_split/ and outputs split documents to docs_split/
Handles large documents by processing in 30-page chunks.
"""

import os
import io
from pathlib import Path
from google.cloud import documentai_v1 as documentai
from PyPDF2 import PdfReader, PdfWriter

# Configuration from endpoint URL
PROJECT_ID = "843597862605"
LOCATION = "us"
PROCESSOR_ID = "91201ebb5f5d8a0b"
MAX_PAGES = 15  # Document AI limit for non-imageless PDFs

INPUT_DIR = Path("/home/robjshore/galleria-aps/docs_to_split")
OUTPUT_DIR = Path("/home/robjshore/galleria-aps/docs_split")


def create_pdf_chunk(reader: PdfReader, start_page: int, end_page: int) -> bytes:
    """Create a PDF chunk from a range of pages."""
    writer = PdfWriter()
    for page_num in range(start_page, min(end_page, len(reader.pages))):
        writer.add_page(reader.pages[page_num])

    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def process_chunk(content: bytes, client, processor_name: str) -> documentai.Document:
    """Send a PDF chunk to Document AI."""
    raw_document = documentai.RawDocument(content=content, mime_type="application/pdf")
    request = documentai.ProcessRequest(name=processor_name, raw_document=raw_document)
    result = client.process_document(request=request)
    return result.document


def process_document(file_path: Path) -> list:
    """Process document in chunks and return all split points."""
    client = documentai.DocumentProcessorServiceClient(
        client_options={"api_endpoint": f"{LOCATION}-documentai.googleapis.com"}
    )
    processor_name = client.processor_path(PROJECT_ID, LOCATION, PROCESSOR_ID)

    reader = PdfReader(file_path)
    total_pages = len(reader.pages)
    print(f"Processing {file_path.name} ({total_pages} pages)...")

    all_entities = []

    # Process in chunks of MAX_PAGES
    for chunk_start in range(0, total_pages, MAX_PAGES):
        chunk_end = min(chunk_start + MAX_PAGES, total_pages)
        print(f"  Processing pages {chunk_start + 1}-{chunk_end}...")

        chunk_content = create_pdf_chunk(reader, chunk_start, chunk_end)
        document = process_chunk(chunk_content, client, processor_name)

        # Adjust page numbers to global page numbers
        for entity in document.entities:
            adjusted_entity = {
                "type": entity.type_,
                "start_page": chunk_start,
                "end_page": chunk_start,
                "confidence": entity.confidence if entity.confidence else 0
            }

            if entity.page_anchor and entity.page_anchor.page_refs:
                refs = entity.page_anchor.page_refs
                adjusted_entity["start_page"] = chunk_start + int(refs[0].page)
                adjusted_entity["end_page"] = chunk_start + int(refs[-1].page) if len(refs) > 1 else adjusted_entity["start_page"]

            all_entities.append(adjusted_entity)

    return all_entities, reader


def split_pdf(file_path: Path, entities: list, reader: PdfReader, output_dir: Path):
    """Split PDF based on entity boundaries."""
    base_name = file_path.stem

    if not entities:
        print(f"  No split points found for {file_path.name}")
        return

    # Sort by start page but keep each entity separate
    entities.sort(key=lambda x: x["start_page"])
    print(f"  Found {len(entities)} document segments")

    for i, entity in enumerate(entities):
        writer = PdfWriter()

        start_page = entity["start_page"]
        end_page = entity["end_page"]

        for page_num in range(start_page, end_page + 1):
            if page_num < len(reader.pages):
                writer.add_page(reader.pages[page_num])

        doc_type = entity["type"] if entity["type"] else f"section"
        doc_type = doc_type.replace("/", "-").replace(" ", "_")

        output_file = output_dir / f"{base_name}_{i+1:02d}_{doc_type}.pdf"

        if len(writer.pages) > 0:
            with open(output_file, "wb") as f:
                writer.write(f)
            print(f"  Created: {output_file.name} ({len(writer.pages)} pages)")


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    pdf_files = list(INPUT_DIR.glob("*.pdf"))
    if not pdf_files:
        print(f"No PDF files found in {INPUT_DIR}")
        return

    print(f"Found {len(pdf_files)} PDF files to process\n")

    for pdf_file in pdf_files:
        try:
            entities, reader = process_document(pdf_file)
            split_pdf(pdf_file, entities, reader, OUTPUT_DIR)
            print()
        except Exception as e:
            print(f"Error processing {pdf_file.name}: {e}\n")


if __name__ == "__main__":
    main()
