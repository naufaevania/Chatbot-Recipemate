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

# Gambar resep: berkas bernama {id_resep}_{nama}_{asal}.jpg + indeks JSON (id_resep -> berkas, kredit, status verifikasi).
IMAGES_DIR = Path(os.getenv("RECIPEMATE_IMAGES_DIR", DATA_DIR / "images"))
IMAGE_INDEX_PATH = Path(os.getenv("RECIPEMATE_IMAGE_INDEX", DATA_DIR / "image_index.json"))
IMAGES_URL_PREFIX = "/api/images"

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
GEMINI_TIMEOUT_S = float(os.getenv("GEMINI_TIMEOUT_S", "25"))
GEMINI_MAX_RETRIES = int(os.getenv("GEMINI_MAX_RETRIES", "2"))
GEMINI_TEMPERATURE = float(os.getenv("GEMINI_TEMPERATURE", "0.45"))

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
