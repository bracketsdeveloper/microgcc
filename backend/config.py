from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional

# Absolute path to .env — always resolves correctly regardless of cwd
_ENV_FILE = Path(__file__).parent / ".env"


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables + .env file.

    pydantic-settings v2 resolution order (highest → lowest priority):
      1. Real environment variables (os.environ)
      2. .env file (loaded via model_config below)
      3. Field defaults defined here
    """

    # ── pydantic-settings v2 config (replaces the old inner class Config) ──────
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,   # OPENROUTER_API_KEY == openrouter_api_key
        extra="ignore",         # ignore unknown env vars silently
    )

    # ── File upload ────────────────────────────────────────────────────────────
    MAX_FILE_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: set = {"csv"}

    # ── Local temp storage ─────────────────────────────────────────────────────
    TEMP_DIR: Path = Path("./temp_uploads")

    # ── S3 socket ──────────────────────────────────────────────────────────────
    S3_BUCKET: Optional[str] = None
    S3_REGION: Optional[str] = None
    AWS_ACCESS_KEY_ID: Optional[str] = None
    AWS_SECRET_ACCESS_KEY: Optional[str] = None
    USE_S3: bool = False

    # ── Primary LLM: OpenRouter ────────────────────────────────────────────────
    OPENROUTER_API_KEY: Optional[str] = None
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_PRIMARY_MODEL: str = "openai/gpt-oss-120b:free"
    # llama-3.1-8b:free was deprecated on OpenRouter — using 3.3 70b instead
    OPENROUTER_FALLBACK_MODEL: str = "meta-llama/llama-3.3-70b-instruct:free"
    # Override Zero Data Retention per-request so non-ZDR models can respond
    OPENROUTER_ALLOW_DATA_COLLECTION: bool = True

    # ── Secondary Fallback: OpenAI ─────────────────────────────────────────────
    # Only activated when OPENAI_API_KEY is a real key (not a placeholder)
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_FALLBACK_MODEL: str = "gpt-3.5-turbo"

    # ── Shared generation params ───────────────────────────────────────────────
    LLM_TEMPERATURE: float = 0.0


settings = Settings()

# ── Debug helper — printed once at startup ─────────────────────────────────────
import logging
_log = logging.getLogger(__name__)
_log.info("Config loaded from: %s", _ENV_FILE)
_log.info(
    "OPENROUTER_API_KEY present: %s",
    bool(settings.OPENROUTER_API_KEY),
)
_log.info(
    "OPENAI_API_KEY present: %s",
    bool(settings.OPENAI_API_KEY),
)
