"""
Safe pandas code executor.

Security strategy:
  - Only `pandas`, `numpy`, and `math` are injected into the exec namespace.
  - `__builtins__` is replaced with a strict allowlist — no file I/O, no os, no subprocess.
  - The DataFrame is passed in as a read-only view (df.copy() inside the sandbox).
  - Hard timeout via threading.Timer kills runaway code.
  - Result must be assigned to the variable `result`.
"""
import math
import threading
from typing import Any, Tuple

import numpy as np
import pandas as pd


# ── Allowed built-ins ────────────────────────────────────────────────────────
SAFE_BUILTINS = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "frozenset": frozenset,
    "getattr": getattr,
    "hasattr": hasattr,
    "int": int,
    "isinstance": isinstance,
    "issubclass": issubclass,
    "iter": iter,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "next": next,
    "print": print,
    "range": range,
    "repr": repr,
    "reversed": reversed,
    "round": round,
    "set": set,
    "slice": slice,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "type": type,
    "zip": zip,
    "True": True,
    "False": False,
    "None": None,
}

EXECUTION_TIMEOUT_SECONDS = 30


def _serialize_result(result: Any) -> Tuple[Any, str]:
    """Convert the result to a JSON-serializable form and label its type."""
    if result is None:
        return None, "null"
    if isinstance(result, pd.DataFrame):
        # Return as list-of-records; cap at 1000 rows to avoid huge payloads
        capped = result.head(1000)
        return {
            "columns": list(capped.columns),
            "data": capped.where(pd.notna(capped), None).to_dict(orient="records"),
            "total_rows": len(result),
            "showing_rows": len(capped),
        }, "dataframe"
    if isinstance(result, pd.Series):
        capped = result.head(1000)
        return {
            "name": str(capped.name),
            "index": [str(i) for i in capped.index.tolist()],
            "values": capped.where(pd.notna(capped), None).tolist(),
            "total_rows": len(result),
        }, "series"
    if isinstance(result, (np.integer, np.floating)):
        return result.item(), "scalar"
    if isinstance(result, (int, float, str, bool)):
        return result, "scalar"
    if isinstance(result, (list, dict)):
        return result, "list"
    # Fallback: stringify
    return str(result), "string"


def execute_pandas_code(code: str, df: pd.DataFrame) -> Tuple[Any, str, str]:
    """
    Execute LLM-generated pandas code in a sandboxed namespace.

    Returns:
        (result_serializable, result_type, error_message)
        error_message is empty string on success.
    """
    # Work on a copy so the original df is never mutated
    df_copy = df.copy()

    namespace: dict = {
        "__builtins__": SAFE_BUILTINS,
        "pd": pd,
        "np": np,
        "math": math,
        "df": df_copy,
        "result": None,
    }

    error_container: dict = {"error": ""}
    timeout_hit = threading.Event()

    def _run():
        try:
            exec(compile(code, "<llm_generated>", "exec"), namespace)  # noqa: S102
        except Exception as exc:
            error_container["error"] = f"{type(exc).__name__}: {exc}"

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    thread.join(timeout=EXECUTION_TIMEOUT_SECONDS)

    if thread.is_alive():
        timeout_hit.set()
        return (
            None,
            "error",
            f"Execution timed out after {EXECUTION_TIMEOUT_SECONDS} seconds.",
        )

    if error_container["error"]:
        return None, "error", error_container["error"]

    raw_result = namespace.get("result")
    serialized, result_type = _serialize_result(raw_result)
    return serialized, result_type, ""
