import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "Data"
SEED_DIR = DATA_DIR / "seed"
SUPA_DIR = DATA_DIR / "supabase"
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(DATA_DIR / "uploads")))
MODEL_DIR = BASE_DIR / "models"

# Supabase: paste the Postgres connection string (Project Settings -> Database -> Connection string,
# use the "Session pooler" URI). Falls back to a local SQLite file so the app always runs.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or f"sqlite:///{DATA_DIR / 'ecoloop.db'}"
# Supabase gives "postgresql://..." or "postgres://..."; use the psycopg (v3) driver from requirements.txt.
for _p in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_p):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_p):]
if DATABASE_URL.startswith(("http://", "https://")):
    raise RuntimeError("DATABASE_URL must be the Supabase Postgres connection string (postgresql://...), "
                       "not the project URL. Put the https://...supabase.co address in SUPABASE_URL instead.")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
GROQ_FALLBACK_MODEL = os.getenv("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
GROQ_TEMPERATURE = float(os.getenv("GROQ_TEMPERATURE", "0.2"))
GROQ_MAX_TOKENS = int(os.getenv("GROQ_MAX_TOKENS", "500"))
# Image-capable Groq model used to read scanned / photographed lab reports (OCR) when Tesseract is not installed.
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
DISABLE_AI = os.getenv("DISABLE_AI", "").lower() in ("1", "true", "yes")  # forces fallbacks (tests/demo)

TRANSPORT_INR_PER_T_KM = float(os.getenv("TRANSPORT_INR_PER_T_KM", "6"))
ROAD_FACTOR = float(os.getenv("ROAD_FACTOR", "1.25"))
FIXED_PICKUP_INR = float(os.getenv("FIXED_PICKUP_INR", "2500"))
VISION_CONFIDENCE_MIN = float(os.getenv("VISION_CONFIDENCE_MIN", "0.6"))

MVP_CATEGORIES = ["Plastic", "Metal", "Textile", "Paper and cardboard", "Wood"]
