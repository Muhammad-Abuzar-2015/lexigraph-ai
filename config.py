"""Loads .env once and exposes the settings object. Kept as a thin module so older
imports (``from config import ...``) keep working.

The previous hand-written ``call_llm`` HTTP client has been replaced by the provider
gateway in ``core/llm.py`` (LangChain chat models, retries, token accounting)."""
from dotenv import load_dotenv

load_dotenv(override=False)  # real environment variables win over .env

from core.settings import get_settings  # noqa: E402

settings = get_settings()
UPLOAD_DIR = settings.upload_dir
REPORTS_DIR = settings.reports_dir
DB_PATH = settings.db_path
DATABASE_URL = f"sqlite:///{DB_PATH}"
