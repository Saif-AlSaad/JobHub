import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# Automatically load environment variables from backend/.env and root .env
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

class Settings(BaseSettings):
    PROJECT_NAME: str = "JOB HUB - AI-Powered Placement Platform"
    PROJECT_VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    
    # Security
    JWT_SECRET: str = os.getenv("JWT_SECRET", "super-secret-key-job-hub-prototype-2026-secure-jwt")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days for dev/prototype convenience
    
    # Database (Default to SQLite for zero-config local run, or Supabase PostgreSQL via env)
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./job_hub.db")
    
    # Supabase Cloud Integration
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "")
    SUPABASE_ANON_KEY: str = os.getenv("SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    SUPABASE_JWT_SECRET: str = os.getenv("SUPABASE_JWT_SECRET", "")
    SUPABASE_RESUMES_BUCKET: str = os.getenv("SUPABASE_RESUMES_BUCKET", "resumes")
    SUPABASE_LOGOS_BUCKET: str = os.getenv("SUPABASE_LOGOS_BUCKET", "company-logos")
    
    # AI / LLM (Google Gemini by default; "ollama" for a local model; "none" for deterministic logic only)
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "gemini")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    GEMINI_FALLBACK_MODEL: str = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash")  # Used once if the main model is busy or retired; "" disables
    OLLAMA_URL: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.2")
    AI_TIMEOUT_SECONDS: int = int(os.getenv("AI_TIMEOUT_SECONDS", "20"))
    AI_RATE_LIMIT_COOLDOWN_SECONDS: int = int(os.getenv("AI_RATE_LIMIT_COOLDOWN_SECONDS", "60"))

    # Job alerts: seekers scoring within this many points below their minimum match score are
    # sent to the AI for review; the AI reviews at most this many candidates/jobs per request.
    JOB_ALERT_AI_MARGIN: float = float(os.getenv("JOB_ALERT_AI_MARGIN", "10"))
    JOB_ALERT_AI_BATCH_SIZE: int = int(os.getenv("JOB_ALERT_AI_BATCH_SIZE", "20"))
    
    # Matching Engine Weights (Configurable)
    WEIGHT_SEMANTIC: float = 0.40
    WEIGHT_SKILL: float = 0.30
    WEIGHT_EXP_EDU: float = 0.15
    WEIGHT_LOCATION: float = 0.15
    
    # Frontend Origin
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173")

    class Config:
        case_sensitive = True

settings = Settings()
