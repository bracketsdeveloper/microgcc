"""
LLM service — generates pandas code using direct OpenRouter / OpenAI HTTP calls.

Uses httpx.AsyncClient (already a transitive dep of the openai package).

Provider fallback chain:
  1. OpenRouter  →  openai/gpt-oss-120b:free  (reasoning enabled ✓)
  2. OpenRouter  →  meta-llama/llama-3.3-70b-instruct:free  (reasoning best-effort)
  3. OpenAI      →  gpt-3.5-turbo  (paid, only if OPENAI_API_KEY is a real key)
"""
import logging
from typing import Optional

import httpx

from config import settings
from metadata_engine import DataFrameMetadata, metadata_to_llm_context

logger = logging.getLogger(__name__)

# ── System Prompt ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT_TEMPLATE = """You are an expert Python/pandas data analyst.
You are given a dataset with the following schema:

{metadata_context}

Your task:
- Read the user's question carefully.
- Write ONLY the Python/pandas code (no markdown, no explanation) that answers it.
- The DataFrame is already loaded as `df`. Do NOT load any files.
- Store the final answer in a variable called `result`.
- Use only: pandas (pd), numpy (np), math — nothing else.
- Do NOT use print(), display(), or any I/O.
- Do NOT modify `df` in-place if you need the original later.
- Keep the code concise and correct.

Example:
  result = df['revenue'].sum()
"""


# ── Helpers ───────────────────────────────────────────────────────────────────
def _strip_fences(code: str) -> str:
    """Remove markdown code fences that some models wrap code in."""
    code = code.strip()
    if code.startswith("```"):
        lines = code.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        code = "\n".join(lines)
    return code.strip()


def _looks_like_real_key(key: Optional[str], prefix: str) -> bool:
    """Reject None and obvious placeholder strings."""
    if not key:
        return False
    if not key.startswith(prefix):
        return False
    bad_markers = ("your", "here", "xxx", "placeholder", "changeme", "example")
    if any(m in key.lower() for m in bad_markers):
        return False
    return True


# ── Core HTTP caller (OpenRouter style) ───────────────────────────────────────
async def _call_openrouter(
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    question: str,
) -> str:
    """
    Single OpenRouter chat-completions call with reasoning enabled.
    Follows the pattern from the OpenRouter docs:
      POST https://openrouter.ai/api/v1/chat/completions
      { model, messages, reasoning: {enabled: true}, provider: {data_collection: allow} }
    Returns the assistant content string.
    """
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": question},
        ],
        # Enable extended reasoning — the model thinks before answering.
        # This greatly improves pandas code correctness.
        "reasoning": {"enabled": True},
        # Override account-level Zero Data Retention so non-ZDR models respond.
        "provider": {
            "data_collection": "allow" if settings.OPENROUTER_ALLOW_DATA_COLLECTION else "deny",
            "allow_fallbacks": True,
        },
        "temperature": settings.LLM_TEMPERATURE,
    }

    resp = await client.post(
        f"{settings.OPENROUTER_BASE_URL}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:8000",
            "X-Title": "DataLens CSV Analyst",
        },
        json=payload,
        timeout=90,          # reasoning models can take longer
    )

    if resp.status_code != 200:
        raise httpx.HTTPStatusError(
            f"HTTP {resp.status_code}: {resp.text}",
            request=resp.request,
            response=resp,
        )

    data    = resp.json()
    message = data["choices"][0]["message"]
    content = message.get("content") or ""

    # Log reasoning summary if available (useful for debugging)
    reasoning_details = message.get("reasoning_details")
    if reasoning_details:
        logger.debug("Reasoning details received (%d tokens)", len(str(reasoning_details)))

    return _strip_fences(content)


# ── OpenAI fallback caller ────────────────────────────────────────────────────
async def _call_openai(
    client: httpx.AsyncClient,
    api_key: str,
    model: str,
    system_prompt: str,
    question: str,
) -> str:
    """Standard OpenAI chat-completions call (no reasoning extension)."""
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": question},
        ],
        "temperature": settings.LLM_TEMPERATURE,
    }

    resp = await client.post(
        f"{settings.OPENAI_BASE_URL}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=60,
    )

    if resp.status_code != 200:
        raise httpx.HTTPStatusError(
            f"HTTP {resp.status_code}: {resp.text}",
            request=resp.request,
            response=resp,
        )

    content = resp.json()["choices"][0]["message"].get("content") or ""
    return _strip_fences(content)


# ── Public entry point ────────────────────────────────────────────────────────
async def generate_pandas_code(
    question: str,
    metadata: DataFrameMetadata,
) -> str:
    """
    Try each provider in order; return the first successful pandas code string.
    Raises ValueError with diagnostics if all configured providers fail.
    """
    context       = metadata_to_llm_context(metadata)
    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(metadata_context=context)

    has_or = _looks_like_real_key(settings.OPENROUTER_API_KEY, "sk-or-")
    has_oa = _looks_like_real_key(settings.OPENAI_API_KEY, "sk-")

    if not has_or and not has_oa:
        raise ValueError(
            "No LLM provider configured. "
            "Set OPENROUTER_API_KEY=sk-or-... in your .env file."
        )

    failures: list[str] = []

    async with httpx.AsyncClient() as client:

        # ── 1. OpenRouter primary (reasoning enabled) ─────────────────────────
        if has_or:
            try:
                logger.info(
                    "LLM [1/3] → OpenRouter / %s (reasoning=on)",
                    settings.OPENROUTER_PRIMARY_MODEL,
                )
                code = await _call_openrouter(
                    client,
                    settings.OPENROUTER_API_KEY,
                    settings.OPENROUTER_PRIMARY_MODEL,
                    system_prompt,
                    question,
                )
                logger.info("LLM [1/3] succeeded.")
                return code
            except Exception as exc:
                msg = (
                    f"OpenRouter primary [{settings.OPENROUTER_PRIMARY_MODEL}] "
                    f"→ {type(exc).__name__}: {exc}"
                )
                logger.warning(msg)
                failures.append(msg)

        # ── 2. OpenRouter free fallback ───────────────────────────────────────
        if has_or:
            try:
                logger.info(
                    "LLM [2/3] → OpenRouter / %s",
                    settings.OPENROUTER_FALLBACK_MODEL,
                )
                code = await _call_openrouter(
                    client,
                    settings.OPENROUTER_API_KEY,
                    settings.OPENROUTER_FALLBACK_MODEL,
                    system_prompt,
                    question,
                )
                logger.info("LLM [2/3] succeeded.")
                return code
            except Exception as exc:
                msg = (
                    f"OpenRouter fallback [{settings.OPENROUTER_FALLBACK_MODEL}] "
                    f"→ {type(exc).__name__}: {exc}"
                )
                logger.warning(msg)
                failures.append(msg)

        # ── 3. OpenAI paid fallback ───────────────────────────────────────────
        if has_oa:
            try:
                logger.info(
                    "LLM [3/3] → OpenAI / %s",
                    settings.OPENAI_FALLBACK_MODEL,
                )
                code = await _call_openai(
                    client,
                    settings.OPENAI_API_KEY,
                    settings.OPENAI_FALLBACK_MODEL,
                    system_prompt,
                    question,
                )
                logger.info("LLM [3/3] succeeded.")
                return code
            except Exception as exc:
                msg = (
                    f"OpenAI fallback [{settings.OPENAI_FALLBACK_MODEL}] "
                    f"→ {type(exc).__name__}: {exc}"
                )
                logger.warning(msg)
                failures.append(msg)

    # ── All failed ────────────────────────────────────────────────────────────
    raise ValueError(
        "All LLM providers failed:\n"
        + "\n".join(f"  • {f}" for f in failures)
    )
