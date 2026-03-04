#!/usr/bin/env python3
"""Check consistency between CSV manifest and extracted document files."""

import csv
import re
from pathlib import Path
from collections import defaultdict

EXTRACT_DIR = Path("/home/robjshore/galleria-aps/batch_upload")
CSV_FILE = EXTRACT_DIR / "export_2026-01-23T12_53_43.csv"


def normalize_key(filename: str) -> tuple:
    """Extract (suite_number, doc_type) from a filename for matching.

    Handles various naming conventions:
      CSV:    "1301 - AMENDMENT (ASSIGNMENT RIGHTS).pdf"
      Folder: "GALLERIA 03 - SUITE 1301 - AMENDMENT (ASSIGNMENT RIGHTS).pdf"
      Folder: "APS - Suite 1301.pdf"
      Folder: "Galleria03 - Suite 703 - APS.pdf"
    """
    name = Path(filename).stem

    # Try to extract suite number
    suite_match = re.search(r'(?:SUITE|Suite)\s+(\d+)', name, re.IGNORECASE)
    if suite_match:
        suite = suite_match.group(1)
    else:
        # CSV format: starts with suite number like "1301 - ..."
        suite_match = re.match(r'(\d+)\s*[-–]', name)
        if suite_match:
            suite = suite_match.group(1)
        else:
            # Last resort: find any number that looks like a suite
            suite_match = re.search(r'(\d{3,4})', name)
            suite = suite_match.group(1) if suite_match else None

    # Extract document type (everything after suite info)
    # Remove prefix patterns
    doc_type = name
    doc_type = re.sub(r'^.*?SUITE\s+\d+\s*[-–]\s*', '', doc_type, flags=re.IGNORECASE)
    doc_type = re.sub(r'^.*?Suite\s+\d+\s*[-–]?\s*', '', doc_type, flags=re.IGNORECASE)
    doc_type = re.sub(r'^\d+\s*[-–]\s*', '', doc_type)
    doc_type = re.sub(r'^GALLERIA\s*\d*\s*[-–]\s*', '', doc_type, flags=re.IGNORECASE)
    doc_type = re.sub(r'^APS\s*[-–]\s*', '', doc_type, flags=re.IGNORECASE)

    # Normalize whitespace and case
    doc_type = re.sub(r'\s+', ' ', doc_type).strip().upper()

    # If doc_type is empty (e.g., "APS - Suite 1301.pdf"), use the prefix as type
    if not doc_type:
        if 'APS' in name.upper() and 'TARION' in name.upper():
            doc_type = 'APS & TARION'
        elif 'APS' in name.upper():
            doc_type = 'APS'
        elif 'TARION' in name.upper():
            doc_type = 'TARION'
        else:
            doc_type = name.upper()

    return (suite, doc_type)


def read_csv_entries() -> list:
    """Read document entries from the CSV manifest."""
    entries = []
    with open(CSV_FILE, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        for row in reader:
            title = row.get('Title', '').strip()
            if title:
                entries.append({
                    'title': title,
                    'type': row.get('Type', ''),
                    'version': row.get('Version', ''),
                    'doc_number': row.get('Document Number', ''),
                    'created_date': row.get('Created Date', ''),
                    'file_size': row.get('File Size', ''),
                })
    return entries


def scan_folders() -> list:
    """Scan all date-range folders for document files."""
    files = []
    for folder in sorted(EXTRACT_DIR.iterdir()):
        if folder.is_dir():
            for f in sorted(folder.iterdir()):
                if f.is_file() and f.suffix.lower() == '.pdf':
                    files.append({
                        'path': f,
                        'folder': folder.name,
                        'filename': f.name,
                    })
    return files


def main():
    print("=" * 60)
    print("Document Consistency Check")
    print("=" * 60)

    # Read CSV
    csv_entries = read_csv_entries()
    print(f"\nCSV manifest: {len(csv_entries)} entries")

    # Scan folders
    folder_files = scan_folders()
    print(f"Folder files: {len(folder_files)} PDFs")

    # Show folder breakdown
    folder_counts = defaultdict(int)
    for f in folder_files:
        folder_counts[f['folder']] += 1
    print("\nFolder breakdown:")
    for folder, count in sorted(folder_counts.items()):
        print(f"  {folder}: {count} files")

    # Build lookup indexes using normalized keys
    csv_by_key = defaultdict(list)
    csv_unmatched_keys = []
    for entry in csv_entries:
        key = normalize_key(entry['title'])
        if key[0] is None:
            csv_unmatched_keys.append(entry['title'])
        else:
            csv_by_key[key].append(entry)

    folder_by_key = defaultdict(list)
    folder_unmatched_keys = []
    for f in folder_files:
        key = normalize_key(f['filename'])
        if key[0] is None:
            folder_unmatched_keys.append(f['filename'])
        else:
            folder_by_key[key].append(f)

    # Find discrepancies
    csv_keys = set(csv_by_key.keys())
    folder_keys = set(folder_by_key.keys())

    in_csv_not_folder = csv_keys - folder_keys
    in_folder_not_csv = folder_keys - csv_keys
    in_both = csv_keys & folder_keys

    # Report
    print(f"\n{'=' * 60}")
    print("MATCHING SUMMARY")
    print(f"{'=' * 60}")
    print(f"  Matched (in both CSV and folders): {len(in_both)}")
    print(f"  In CSV only (missing from folders): {len(in_csv_not_folder)}")
    print(f"  In folders only (missing from CSV): {len(in_folder_not_csv)}")
    if csv_unmatched_keys:
        print(f"  CSV entries with unparseable names: {len(csv_unmatched_keys)}")
    if folder_unmatched_keys:
        print(f"  Folder files with unparseable names: {len(folder_unmatched_keys)}")

    # Duplicates check
    csv_dupes = {k: v for k, v in csv_by_key.items() if len(v) > 1}
    folder_dupes = {k: v for k, v in folder_by_key.items() if len(v) > 1}

    if csv_dupes:
        print(f"\n{'=' * 60}")
        print(f"DUPLICATE ENTRIES IN CSV ({len(csv_dupes)} keys with duplicates)")
        print(f"{'=' * 60}")
        for key, entries in sorted(csv_dupes.items()):
            print(f"  Suite {key[0]}, {key[1]}:")
            for e in entries:
                print(f"    - {e['title']} (created: {e['created_date']})")

    if folder_dupes:
        print(f"\n{'=' * 60}")
        print(f"DUPLICATE FILES IN FOLDERS ({len(folder_dupes)} keys with duplicates)")
        print(f"{'=' * 60}")
        for key, files in sorted(folder_dupes.items()):
            print(f"  Suite {key[0]}, {key[1]}:")
            for f in files:
                print(f"    - {f['folder']}/{f['filename']}")

    if in_csv_not_folder:
        print(f"\n{'=' * 60}")
        print(f"IN CSV BUT NOT IN FOLDERS ({len(in_csv_not_folder)} entries)")
        print(f"{'=' * 60}")
        for key in sorted(in_csv_not_folder):
            entries = csv_by_key[key]
            for e in entries:
                print(f"  Suite {key[0]}: {e['title']}")

    if in_folder_not_csv:
        print(f"\n{'=' * 60}")
        print(f"IN FOLDERS BUT NOT IN CSV ({len(in_folder_not_csv)} entries)")
        print(f"{'=' * 60}")
        for key in sorted(in_folder_not_csv):
            files = folder_by_key[key]
            for f in files:
                print(f"  Suite {key[0]}: {f['folder']}/{f['filename']}")

    if csv_unmatched_keys:
        print(f"\n{'=' * 60}")
        print(f"UNPARSEABLE CSV ENTRIES ({len(csv_unmatched_keys)})")
        print(f"{'=' * 60}")
        for title in csv_unmatched_keys:
            print(f"  {title}")

    if folder_unmatched_keys:
        print(f"\n{'=' * 60}")
        print(f"UNPARSEABLE FOLDER FILES ({len(folder_unmatched_keys)})")
        print(f"{'=' * 60}")
        for name in folder_unmatched_keys:
            print(f"  {name}")

    # Final verdict
    print(f"\n{'=' * 60}")
    if not in_csv_not_folder and not in_folder_not_csv and not csv_unmatched_keys and not folder_unmatched_keys:
        print("RESULT: All documents are consistent.")
    else:
        total_issues = len(in_csv_not_folder) + len(in_folder_not_csv) + len(csv_unmatched_keys) + len(folder_unmatched_keys)
        print(f"RESULT: {total_issues} inconsistencies found.")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
