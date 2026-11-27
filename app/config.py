import os
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
DB_PATH = DATA_DIR / "ledger.db"
UPLOAD_DIR = DATA_DIR / "uploads"

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "60"))

MAX_ATTEMPTS = 3
LEASE_SECONDS = 180
RETRY_BASE_SECONDS = 5
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MIN_OCR_CONFIDENCE = 0.80
REVIEW_AMOUNT_PAISE = 100_000 * 100
