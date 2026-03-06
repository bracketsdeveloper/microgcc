"""
Storage layer — local filesystem by default.
The S3 socket is defined here: swap `_upload_to_s3()` with real boto3 logic
when config.USE_S3 is True.
"""
import shutil
import uuid
from pathlib import Path
from typing import Optional

from config import settings


def generate_session_id() -> str:
    return str(uuid.uuid4())


def save_locally(tmp_file_path: Path, original_filename: str, session_id: str) -> Path:
    """Persist an uploaded file to the local temp directory."""
    dest_dir = settings.TEMP_DIR / session_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / original_filename
    shutil.copy2(tmp_file_path, dest_path)
    return dest_path


# ─── S3 Socket ─────────────────────────────────────────────────────────────────
# Replace the body of this function with real boto3 calls when ready.
# Required env vars: S3_BUCKET, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, S3_REGION
def upload_to_s3(local_path: Path, session_id: str) -> Optional[str]:
    """
    S3 upload socket — currently a no-op placeholder.
    Uncomment and implement when S3 is required.
    """
    if not settings.USE_S3:
        return None

    # ── IMPLEMENT ME ──────────────────────────────────────────────────────────
    # import boto3
    # from botocore.exceptions import BotoCoreError
    #
    # s3 = boto3.client(
    #     "s3",
    #     region_name=settings.S3_REGION,
    #     aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
    #     aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
    # )
    # key = f"uploads/{session_id}/{local_path.name}"
    # s3.upload_file(str(local_path), settings.S3_BUCKET, key)
    # return f"s3://{settings.S3_BUCKET}/{key}"
    # ── END IMPLEMENT ME ──────────────────────────────────────────────────────

    raise NotImplementedError("S3 upload is not yet implemented. Set USE_S3=False or implement boto3 logic.")


def get_local_path(session_id: str, filename: str) -> Path:
    """Reconstruct the local file path for an existing session."""
    return settings.TEMP_DIR / session_id / filename


def cleanup_session(session_id: str) -> None:
    """Delete all temporary files for a session."""
    session_dir = settings.TEMP_DIR / session_id
    if session_dir.exists():
        shutil.rmtree(session_dir)
