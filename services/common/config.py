"""Shared configuration and settings for CityOps AI."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"
    supported_languages: str = "en,te,hi,mixed"

    # LLM
    llm_provider: str = "anthropic"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-sonnet-20241022"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"

    # Models
    embedding_model: str = "BAAI/bge-m3"
    classifier_model: str = "xlm-roberta-base"
    classifier_confidence_threshold: float = 0.75

    # Database
    database_url: str = (
        "postgresql+psycopg2://cityops:cityops_dev_password@localhost:5432/cityops"
    )

    # Redis & Qdrant
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    # Kafka / Redpanda
    kafka_bootstrap_servers: str = "localhost:19092"
    kafka_topic_complaints_raw: str = "complaints.raw"
    kafka_topic_sensors_traffic: str = "sensors.traffic"
    kafka_topic_sensors_water: str = "sensors.water"
    kafka_topic_news_raw: str = "news.raw"
    kafka_topic_tickets_events: str = "tickets.events"
    kafka_topic_dlq: str = "complaints.dlq"

    # Security
    jwt_secret_key: str = "change-me-in-production-super-secret-key"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    rate_limit_per_minute: int = 120

    @property
    def language_list(self) -> list[str]:
        """Return configured complaint languages as a list."""
        return [lang.strip() for lang in self.supported_languages.split(",") if lang.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
