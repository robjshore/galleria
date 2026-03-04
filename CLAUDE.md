# Galleria APS Project

## Commands

### sync
Sync files from the GCS bucket to the local `docs/` folder:
```bash
gsutil -m rsync -r gs://galleria-aps/ /home/robjshore/galleria-aps/
```

### ocr
Process all PDFs in `docs/` - compress images aggressively and add OCR text layer, output to `docs_ocrd/`:

1. First compress with Ghostscript (100 DPI for images):
```bash
for f in /home/robjshore/galleria-aps/docs/*.pdf; do
  gs -sDEVICE=pdfwrite -dCompatibilityLevel=1.4 -dPDFSETTINGS=/ebook \
     -dNOPAUSE -dQUIET -dBATCH \
     -dColorImageResolution=100 -dGrayImageResolution=100 -dMonoImageResolution=150 \
     -sOutputFile="/home/robjshore/galleria-aps/docs_ocrd/$(basename "$f")" "$f"
done
```

2. Then add OCR text layer with ocrmypdf:
```bash
for f in /home/robjshore/galleria-aps/docs_ocrd/*.pdf; do
  ocrmypdf --redo-ocr --optimize 1 "$f" "$f"
done
```

### split
Split PDFs in `docs_to_split/` into constituent documents using Google Document AI:
```bash
source .venv/bin/activate && python split_documents.py
```
Output goes to `docs_split/`. Document types detected: ID, ID_Summary, Amendment, Acknowledgement, Tarion_Summary, Tarion_Addendum, APS_Body, Feature_Sheet, Floor_Plan.

### sync-and-ocr
Full workflow - sync from GCS, then compress and OCR any new files:
```bash
gsutil -m rsync -r gs://galleria-aps/ /home/robjshore/galleria-aps/
```
Then run the `ocr` steps above for any new files.
