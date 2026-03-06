"""
POST /api/upload — accepts a CSV file, validates it, stores it,
generates metadata, and returns a session_id for subsequent queries.
"""
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status

import session_store
import storage
from config import settings
from metadata_engine import generate_metadata, load_dataframe
from schemas import SessionRecord, UploadResponse

router = APIRouter()

MAX_FILE_SIZE_BYTES = settings.MAX_FILE_SIZE_MB * 1024 * 1024


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_csv(file: UploadFile = File(...)):
    """
    Upload a CSV file.
    - Validates MIME type and extension
    - Validates file size (configurable, default 50 MB)
    - Stores the file locally (S3 socket available in storage.py)
    - Generates full DataFrame metadata
    - Returns session_id + metadata
    """
    # ── 1. Type validation ────────────────────────────────────────────────────
    filename = file.filename or ""
    ext = Path(filename).suffix.lstrip(".").lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type '.{ext}'. Only CSV files are accepted.",
        )

    allowed_content_types = {"text/csv", "application/csv", "application/octet-stream"}
    if file.content_type and file.content_type.split(";")[0] not in allowed_content_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported content type '{file.content_type}'. Please upload a CSV.",
        )

    # ── 2. Read & size validation ─────────────────────────────────────────────
    contents = await file.read()
    file_size = len(contents)
    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    if file_size > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=(
                f"File too large ({file_size / 1_048_576:.1f} MB). "
                f"Maximum allowed size is {settings.MAX_FILE_SIZE_MB} MB."
            ),
        )

    # ── 3. Write to temp file, then persist ───────────────────────────────────
    session_id = storage.generate_session_id()

    with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    try:
        local_path = storage.save_locally(tmp_path, filename, session_id)
    finally:
        tmp_path.unlink(missing_ok=True)

    # S3 upload (no-op unless USE_S3=True)
    s3_uri = storage.upload_to_s3(local_path, session_id) if settings.USE_S3 else None

    # ── 4. Load into pandas & generate metadata ───────────────────────────────
    try:
        df = load_dataframe(local_path)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Could not parse CSV: {exc}",
        )

    metadata = generate_metadata(df, session_id, filename, file_size)

    # ── 5. Persist session ────────────────────────────────────────────────────
    record = SessionRecord(
        session_id=session_id,
        local_path=str(local_path),
        s3_uri=s3_uri,
        metadata=metadata,
    )
    session_store.put(record)

    return UploadResponse(
        session_id=session_id,
        message="File uploaded and processed successfully.",
        metadata=metadata,
    )


@router.delete("/upload/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: str):
    """Delete a session and its temporary files."""
    record = session_store.get(session_id)
    if not record:
        raise HTTPException(status_code=404, detail="Session not found.")
    storage.cleanup_session(session_id)
    session_store.delete(session_id)
