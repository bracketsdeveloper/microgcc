"""
Metadata engine — generates a rich DataFrameMetadata snapshot from a CSV file.
Called before the LLM so the prompt contains full schema context.
"""
import math
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from schemas import ColumnSchema, DataFrameMetadata


def _safe_float(value) -> Optional[float]:
    """Convert numpy scalar to Python float, returns None for NaN/Inf."""
    if value is None:
        return None
    try:
        f = float(value)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return None


def _column_schema(series: pd.Series, total_rows: int) -> ColumnSchema:
    null_count = int(series.isna().sum())
    null_pct = round((null_count / total_rows) * 100, 2) if total_rows else 0.0
    unique_count = int(series.nunique(dropna=True))

    # Numeric stats
    mean = std = min_ = max_ = sum_ = p25 = p50 = p75 = None
    top_values = None

    if pd.api.types.is_numeric_dtype(series):
        desc = series.describe(percentiles=[0.25, 0.5, 0.75])
        mean = _safe_float(desc.get("mean"))
        std = _safe_float(desc.get("std"))
        min_ = _safe_float(desc.get("min"))
        max_ = _safe_float(desc.get("max"))
        p25 = _safe_float(desc.get("25%"))
        p50 = _safe_float(desc.get("50%"))
        p75 = _safe_float(desc.get("75%"))
        sum_ = _safe_float(series.sum())
    else:
        # Top 5 most frequent values for categorical/string columns
        vc = series.value_counts().head(5)
        top_values = [str(v) for v in vc.index.tolist()]

    return ColumnSchema(
        name=series.name,
        dtype=str(series.dtype),
        null_count=null_count,
        null_pct=null_pct,
        unique_count=unique_count,
        mean=mean,
        std=std,
        min=min_,
        max=max_,
        sum=sum_,
        p25=p25,
        p50=p50,
        p75=p75,
        top_values=top_values,
    )


def load_dataframe(csv_path: Path) -> pd.DataFrame:
    """Load a CSV file into a pandas DataFrame with basic type inference."""
    df = pd.read_csv(csv_path, low_memory=False)
    # Auto-parse object columns that look like dates
    for col in df.select_dtypes(include="object").columns:
        try:
            df[col] = pd.to_datetime(df[col], infer_datetime_format=True)
        except (ValueError, TypeError):
            pass  # Keep as object
    return df


def generate_metadata(
    df: pd.DataFrame,
    session_id: str,
    filename: str,
    file_size_bytes: int,
) -> DataFrameMetadata:
    """Build the full DataFrameMetadata object from a DataFrame."""
    row_count, col_count = df.shape
    columns = [_column_schema(df[col], row_count) for col in df.columns]

    return DataFrameMetadata(
        session_id=session_id,
        filename=filename,
        row_count=row_count,
        column_count=col_count,
        columns=columns,
        file_size_bytes=file_size_bytes,
    )


def metadata_to_llm_context(metadata: DataFrameMetadata) -> str:
    """
    Render metadata as a compact text block for the LLM system prompt.
    Keeps token usage lean while giving the model everything it needs.
    """
    lines = [
        f"Dataset: {metadata.filename}",
        f"Rows: {metadata.row_count:,}  |  Columns: {metadata.column_count}",
        "",
        "Column details:",
    ]
    for col in metadata.columns:
        line = (
            f"  - {col.name!r} [{col.dtype}]  "
            f"nulls={col.null_count} ({col.null_pct}%)"
        )
        if col.mean is not None:
            line += (
                f"  mean={col.mean:.3g}  sum={col.sum:.3g}"
                f"  min={col.min:.3g}  max={col.max:.3g}"
            )
        if col.top_values:
            line += f"  top_values={col.top_values}"
        lines.append(line)

    return "\n".join(lines)
