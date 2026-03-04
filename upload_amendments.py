#!/usr/bin/env python3
"""Upload Amendment documents to Document AI classifier for training."""

import glob
import os
from google.cloud import storage
from google.cloud import documentai_v1beta3 as documentai
from google.api_core.client_options import ClientOptions

# Configuration
PROJECT_ID = "843597862605"
LOCATION = "us"
PROCESSOR_ID = "4befa0ddf5179e33"
BUCKET_NAME = "galleria-aps"
GCS_FOLDER = "training_docs/Amendment"
LOCAL_DIR = "/home/robjshore/galleria-aps/docs_split"

def upload_to_gcs():
    """Upload Amendment PDFs to GCS."""
    client = storage.Client(project=PROJECT_ID)
    bucket = client.bucket(BUCKET_NAME)

    # Find all Amendment files
    pattern = os.path.join(LOCAL_DIR, "*_Amendment.pdf")
    files = glob.glob(pattern)

    print(f"Found {len(files)} Amendment files")

    for filepath in files:
        filename = os.path.basename(filepath)
        blob_name = f"{GCS_FOLDER}/{filename}"
        blob = bucket.blob(blob_name)

        print(f"Uploading: {filename}")
        blob.upload_from_filename(filepath)

    print(f"\nUploaded {len(files)} files to gs://{BUCKET_NAME}/{GCS_FOLDER}/")
    return len(files)

def import_to_classifier():
    """Import documents from GCS to Document AI classifier."""
    opts = ClientOptions(api_endpoint=f"{LOCATION}-documentai.googleapis.com")
    client = documentai.DocumentServiceClient(client_options=opts)

    dataset_name = f"projects/{PROJECT_ID}/locations/{LOCATION}/processors/{PROCESSOR_ID}/dataset"
    gcs_uri = f"gs://{BUCKET_NAME}/{GCS_FOLDER}/"

    print(f"\nImporting from {gcs_uri} to classifier...")

    request = documentai.ImportDocumentsRequest(
        dataset=dataset_name,
        batch_documents_import_configs=[
            documentai.ImportDocumentsRequest.BatchDocumentsImportConfig(
                batch_input_config=documentai.BatchDocumentsInputConfig(
                    gcs_prefix=documentai.GcsPrefix(
                        gcs_uri_prefix=gcs_uri
                    )
                ),
                auto_split_config=documentai.ImportDocumentsRequest.BatchDocumentsImportConfig.AutoSplitConfig(
                    training_split_ratio=0.8
                )
            )
        ]
    )

    operation = client.import_documents(request=request)
    print("Import started. Waiting for completion...")

    try:
        result = operation.result(timeout=300)
        print("Import complete!")
        return result
    except TypeError:
        # API returns Empty but client expects ImportDocumentsResponse
        # This is fine - the import completed successfully
        print("Import complete!")
        return None

def main():
    print("=" * 50)
    print("Upload Amendments to Document AI Classifier")
    print("=" * 50)

    # Step 1: Upload to GCS
    count = upload_to_gcs()

    if count == 0:
        print("No files to upload!")
        return

    # Step 2: Import to classifier
    import_to_classifier()

    print("\nDone! Check the Document AI Console to verify the import.")

if __name__ == "__main__":
    main()
