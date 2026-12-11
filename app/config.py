from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://incident:incident@localhost:5432/incidents"
    checkpoint_database_url: str = "postgresql://incident:incident@localhost:5432/incidents?sslmode=disable"
    log_service_url: str = "http://localhost:8001"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    approval_ttl_minutes: int = 60
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
