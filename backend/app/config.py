"""Konfigurasi aplikasi RecipeMate (dibaca dari environment / file .env)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env", override=False)
except Exception:
    pass


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def _env_float(name: str, default: float, positive: bool = True) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        if positive and value <= 0:
            raise ValueError
        return value
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        value = int(os.getenv(name, str(default)))
        return max(minimum, value)
    except (TypeError, ValueError):
        return default


_data_dir = os.getenv("RECIPEMATE_DATA_DIR")
_db_path = os.getenv("RECIPEMATE_DB")
DATA_DIR = Path(_data_dir).expanduser() if _data_dir else (BASE_DIR / "data")
DB_PATH = Path(_db_path).expanduser() if _db_path else (BASE_DIR / "recipemate.db")

# Gambar resep: berkas bernama {id_resep}_{nama}_{asal}.jpg + indeks JSON (id_resep -> berkas, kredit, status verifikasi).
IMAGES_DIR = Path(os.getenv("RECIPEMATE_IMAGES_DIR", DATA_DIR / "images"))
IMAGE_INDEX_PATH = Path(os.getenv("RECIPEMATE_IMAGE_INDEX", DATA_DIR / "image_index.json"))
IMAGES_URL_PREFIX = "/api/images"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "minimal").strip().lower() or "minimal"
GEMINI_TIMEOUT_S = _env_float("GEMINI_TIMEOUT_S", 15)
GEMINI_MAX_RETRIES = _env_int("GEMINI_MAX_RETRIES", 1, 0)
GEMINI_TEMPERATURE = _env_float("GEMINI_TEMPERATURE", 0.45)

# Mode online wajib: bila true dan Gemini tidak bisa menjawab, API membalas 503 (tanpa jawaban templat).
# Default false agar aplikasi tetap berjalan offline (templat + retrieval lokal) bila belum ada API key.
ONLINE_MODE_REQUIRED = _env_bool("RECIPEMATE_ONLINE_MODE_REQUIRED", False)
# API sesi tidak punya login; secara bawaan hanya boleh diakses dari localhost. Aktifkan hanya untuk demo/Docker.
ALLOW_REMOTE_SESSIONS = _env_bool("RECIPEMATE_ALLOW_REMOTE_SESSIONS", False)
# Bila true, permintaan "aku punya X, Y" dijawab dengan resep yang disusun Gemini (bukan dari database resep).
# Default false: rekomendasi tetap berasal dari database 1.000 resep (lengkap dengan foto & validasi pantangan).
GENERATE_PANTRY_RECIPES = _env_bool("RECIPEMATE_GENERATE_PANTRY_RECIPES", False)

# Berapa pasang giliran (user + asisten) terakhir yang dikirim ke Gemini sebagai memori percakapan
MEMORY_TURNS = _env_int("MEMORY_TURNS", 4)
TOP_K = _env_int("TOP_K", 3)
INTENT_THRESHOLD = _env_float("INTENT_THRESHOLD", -0.3, positive=False)
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://localhost:8443,http://127.0.0.1:5173,http://127.0.0.1:8443",
    ).split(",")
    if o.strip()
]
