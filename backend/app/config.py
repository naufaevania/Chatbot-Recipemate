"""Konfigurasi aplikasi RecipeMate (dibaca dari environment / file .env)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env", override=False)
except Exception:
    pass

DATA_DIR = Path(os.getenv("RECIPEMATE_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.getenv("RECIPEMATE_DB", BASE_DIR / "recipemate.db"))

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# Default: gemini-3.5-flash-lite (pengganti resmi gemini-2.5-flash yang deprecated; tersedia di Free Tier Google AI Studio & hemat kuota)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
GEMINI_TIMEOUT_S = float(os.getenv("GEMINI_TIMEOUT_S", "25"))
# Retry dibatasi agar tidak memboroskan kuota RPM/RPD Free Tier
GEMINI_MAX_RETRIES = min(2, max(0, int(os.getenv("GEMINI_MAX_RETRIES", "1"))))
GEMINI_TEMPERATURE = float(os.getenv("GEMINI_TEMPERATURE", "0.45"))
# Mode NLU Gemini: "fallback" (hemat kuota: pakai SVM+Rule lokal dulu, panggil Gemini NLU hanya saat ambigu) atau "always"
GEMINI_NLU_MODE = os.getenv("GEMINI_NLU_MODE", "fallback").strip().lower() or "fallback"
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "minimal").strip().lower() or "minimal"
GEMINI_MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "1024"))
GEMINI_MAX_CONTEXT_CHARS = int(os.getenv("GEMINI_MAX_CONTEXT_CHARS", "3500"))
GEMINI_HISTORY_MAX_CHARS = int(os.getenv("GEMINI_HISTORY_MAX_CHARS", "450"))

# Berapa pasang giliran (user + asisten) terakhir yang dikirim ke Gemini sebagai memori percakapan
MEMORY_TURNS = int(os.getenv("MEMORY_TURNS", "8"))
TOP_K = int(os.getenv("TOP_K", "3"))
INTENT_THRESHOLD = float(os.getenv("INTENT_THRESHOLD", "-0.3"))
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:8443,http://127.0.0.1:5173,http://127.0.0.1:8443",
    ).split(",")
    if o.strip()
]
