import os

from dotenv import load_dotenv

load_dotenv()

DB = {
    "host": os.getenv("POSTGRES_HOST", "localhost"),
    "port": int(os.getenv("POSTGRES_PORT", "5433")),
    "user": os.getenv("POSTGRES_USER", "sample_user"),
    "password": os.getenv("POSTGRES_PASSWORD", "sample_password"),
    "dbname": os.getenv("POSTGRES_DB", "laptops_db"),
}

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
LLM_MODEL = os.getenv("LLM_MODEL", "gemma4:26b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")

