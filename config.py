import os
from dotenv import load_dotenv

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-prod")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///anaxion.db")
FLASK_ENV = os.getenv("FLASK_ENV", "development")

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
ML_DIR = os.path.join(BASE_DIR, "ml")

FEEDBACK_FILE = os.path.join(DATA_DIR, "feedback_data.json")
SEED_FILE = os.path.join(DATA_DIR, "seed_training.json")
MODEL_FILE = os.path.join(ML_DIR, "model.pkl")

# Gemini model — primary and fallbacks in order of preference
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_FALLBACK_MODELS = [
    "gemini-2.0-flash",
    "gemini-1.5-flash",
]

# Sentence-transformer model (downloads automatically on first run)
SENTENCE_MODEL = os.getenv("SENTENCE_MODEL", "all-MiniLM-L6-v2")

# Semantic similarity threshold — how similar a chunk must be to a sensitive template
# before it is flagged.  Kept high to avoid false positives.
SEMANTIC_THRESHOLD = float(os.getenv("SEMANTIC_THRESHOLD", "0.72"))
