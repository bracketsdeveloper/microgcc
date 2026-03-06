"""
POST /api/query — accepts a session_id + question,
calls the LLM to generate pandas code, safely executes it, returns result.
"""
from fastapi import APIRouter, HTTPException, status

import session_store
from executor import execute_pandas_code
from llm_service import generate_pandas_code
from metadata_engine import load_dataframe
from schemas import QueryRequest, QueryResponse

router = APIRouter()


@router.post("/query", response_model=QueryResponse)
async def query_dataframe(request: QueryRequest):
    """
    Ask a natural-language question about the uploaded CSV.

    Flow:
      1. Look up session → metadata
      2. LLM generates pandas code using metadata context
      3. Reload DataFrame from disk
      4. Safely execute code in a sandboxed namespace
      5. Return result
    """
    # ── 1. Session lookup ─────────────────────────────────────────────────────
    record = session_store.get(request.session_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{request.session_id}' not found. Please upload a CSV first.",
        )

    # ── 2. LLM code generation ────────────────────────────────────────────────
    try:
        generated_code = await generate_pandas_code(
            question=request.question,
            metadata=record.metadata,
        )
    except ValueError as exc:
        # Missing API key etc.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM call failed: {exc}",
        )

    # ── 3. Load DataFrame from disk ───────────────────────────────────────────
    from pathlib import Path
    try:
        df = load_dataframe(Path(record.local_path))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to reload DataFrame: {exc}",
        )

    # ── 4. Safe execution ─────────────────────────────────────────────────────
    result, result_type, exec_error = execute_pandas_code(generated_code, df)

    return QueryResponse(
        session_id=request.session_id,
        question=request.question,
        generated_code=generated_code,
        result=result,
        result_type=result_type,
        execution_error=exec_error if exec_error else None,
    )


@router.get("/query/{session_id}/metadata")
async def get_session_metadata(session_id: str):
    """Return the metadata for an existing session without running any code."""
    record = session_store.get(session_id)
    if not record:
        raise HTTPException(status_code=404, detail="Session not found.")
    return record.metadata
