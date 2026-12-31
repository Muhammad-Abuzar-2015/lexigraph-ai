"""Environment-driven configuration. No secrets are hard-coded; nothing here reads a
.env file by itself (``config.py`` loads it once at start-up)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float_opt(name: str) -> float | None:
    raw = os.getenv(name)
    if raw in (None, ""):
        return None
    try:
        return float(raw)
    except ValueError:
        return None


@dataclass(frozen=True)
class Settings:
    # paths
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("LEGALLENS_DATA_DIR", BASE_DIR / "data")))
    upload_dir: Path = field(default_factory=lambda: Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads")))
    reports_dir: Path = field(default_factory=lambda: Path(os.getenv("REPORTS_DIR", BASE_DIR / "reports")))
    db_path: Path = field(default_factory=lambda: Path(os.getenv("LEGALLENS_DB", BASE_DIR / "contract_review.db")))
    knowledge_dir: Path = field(default_factory=lambda: Path(os.getenv("KNOWLEDGE_DIR", BASE_DIR / "knowledge")))
    # llm
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto").lower())
    llm_api_key: str | None = field(default_factory=lambda: os.getenv("LLM_API_KEY") or None)
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "openai/gpt-oss-120b"))
    llm_base_url: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1"))
    llm_temperature: float = field(default_factory=lambda: float(os.getenv("LLM_TEMPERATURE", "0.1")))
    llm_timeout_s: int = field(default_factory=lambda: _int("LLM_TIMEOUT_S", 90))
    llm_concurrency: int = field(default_factory=lambda: _int("LLM_CONCURRENCY", 3))
    price_in_per_1m: float | None = field(default_factory=lambda: _float_opt("LLM_PRICE_INPUT_PER_1M"))
    price_out_per_1m: float | None = field(default_factory=lambda: _float_opt("LLM_PRICE_OUTPUT_PER_1M"))
    # workflow
    human_review: str = field(default_factory=lambda: os.getenv("HUMAN_REVIEW", "on_flags").lower())  # always|on_flags|never
    max_verification_loops: int = field(default_factory=lambda: _int("MAX_VERIFICATION_LOOPS", 2))
    node_timeout_s: int = field(default_factory=lambda: _int("NODE_TIMEOUT_S", 300))
    pages_per_chunk: int = field(default_factory=lambda: _int("PAGES_PER_CHUNK", 6))
    chunk_overlap_pages: int = field(default_factory=lambda: _int("CHUNK_OVERLAP_PAGES", 1))
    enable_research: bool = field(default_factory=lambda: _bool("ENABLE_RESEARCH", True))
    enable_negotiation: bool = field(default_factory=lambda: _bool("ENABLE_NEGOTIATION", True))
    max_parallel_workflows: int = field(default_factory=lambda: _int("MAX_PARALLEL_WORKFLOWS", 2))
    # uploads / security
    max_upload_mb: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 20))
    max_pages: int = field(default_factory=lambda: _int("MAX_PAGES", 250))
    api_keys_raw: str = field(default_factory=lambda: os.getenv("LEGALLENS_API_KEYS", ""))  # "alice:key1,bob:key2"
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",") if o.strip()
        )
    )
    retention_days: int = field(default_factory=lambda: _int("RETENTION_DAYS", 0))  # 0 = keep forever
    rate_limit_uploads: int = field(default_factory=lambda: _int("RATE_LIMIT_UPLOADS_PER_MIN", 30))  # 0 turns a limit off
    rate_limit_writes: int = field(default_factory=lambda: _int("RATE_LIMIT_WRITES_PER_MIN", 120))
    rate_limit_reads: int = field(default_factory=lambda: _int("RATE_LIMIT_READS_PER_MIN", 1200))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())
    # rag
    embeddings_provider: str = field(default_factory=lambda: os.getenv("EMBEDDINGS_PROVIDER", "lsa").lower())
    cuad_extractor: str = field(default_factory=lambda: os.getenv("CUAD_EXTRACTOR", "auto").lower())  # auto|cuad-combined|cuad-roberta|cuad-linear|off
    ocr_enabled: bool = field(default_factory=lambda: _bool("OCR_ENABLED", True))

    # ---- derived -------------------------------------------------------------------
    @property
    def checkpoint_path(self) -> Path:
        return self.data_dir / "checkpoints.sqlite"

    @property
    def resolved_provider(self) -> str:
        p = self.llm_provider
        if p == "auto":
            return "openai_compatible" if self.llm_api_key else "mock"
        return p

    @property
    def is_mock(self) -> bool:
        return self.resolved_provider == "mock"

    @property
    def llm_host(self) -> str | None:
        """Where document text is sent. ``None`` for mock / local providers."""
        if self.resolved_provider == "mock":
            return None
        if self.resolved_provider == "ollama":
            return urlparse(os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).netloc
        return urlparse(self.llm_base_url).netloc or None

    @property
    def api_keys(self) -> dict[str, str]:
        """key -> principal name"""
        out: dict[str, str] = {}
        for part in self.api_keys_raw.split(","):
            if ":" in part:
                name, key = part.split(":", 1)
                if name.strip() and key.strip():
                    out[key.strip()] = name.strip()
        return out

    @property
    def auth_enabled(self) -> bool:
        return bool(self.api_keys)

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.upload_dir, self.reports_dir, self.knowledge_dir):
            d.mkdir(parents=True, exist_ok=True)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        if not os.getenv("LEGALLENS_SKIP_DOTENV"):
            from dotenv import load_dotenv

            load_dotenv(BASE_DIR / ".env", override=False)  # real env vars win over .env
        _settings = Settings()
        _settings.ensure_dirs()
    return _settings


def reload_settings() -> Settings:
    """Re-read the environment (used by tests)."""
    global _settings
    _settings = None
    return get_settings()
