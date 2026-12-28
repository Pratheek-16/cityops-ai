"""Shared configuration and settings for CityOps AI."""

from functools import lru_cache
from pathlib import Path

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
    base_dir: str = ""
    supported_languages: str = "en,te,hi,mixed"

    # LLM
    llm_provider: str = "anthropic"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: float = 15.0
    llm_max_retries: int = 2

    # Models
    embedding_backend: str = "bge_m3"
    embedding_model: str = "BAAI/bge-m3"
    allow_stub_models: bool = False
    classifier_model: str = "xlm-roberta-base"
    classifier_confidence_threshold: float = 0.75
    classifier_artifact_path: str = ""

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
    api_internal_url: str = "http://api:8000"
    internal_worker_token: str = ""

    # Geo / Sensors
    sensor_window_minutes: int = 60

    # Security
    jwt_secret_key: str = "change-me-in-production-super-secret-key"
    citizen_jwt_secret_key: str = "change-me-in-production-citizen-secret-key"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    rate_limit_per_minute: int = 120
    login_rate_limit_per_minute: int = 20
    citizen_login_max_failures: int = 5
    citizen_max_complaints_per_day: int = 10
    notification_retention_days: int = 180
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    trusted_proxy_ips: str = ""
    worker_threads: int = 8
    enable_demo_users: bool = False
    demo_admin_password: str = ""
    demo_operator_password: str = ""
    demo_officer_password: str = ""
    demo_viewer_password: str = ""

    # Observability
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "http://localhost:3001"

    @property
    def resolved_base_dir(self) -> Path:
        """Return configured BASE_DIR or the repository root (G2)."""
        if self.base_dir:
            return Path(self.base_dir).resolve()
        return Path(__file__).resolve().parents[2]

    @property
    def language_list(self) -> list[str]:
        """Return configured complaint languages as a list."""
        return [lang.strip() for lang in self.supported_languages.split(",") if lang.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        """Return configured CORS origins as a strict allowlist (never '*')."""
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip() and origin.strip() != "*"
        ]


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
