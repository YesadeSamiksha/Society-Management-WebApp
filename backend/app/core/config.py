from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_ENV: str = "development"
    APP_NAME: str = "Society Maintenance & Billing Management System"
    SECRET_KEY: str = "dev-secret-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "society_billing"
    MONGODB_TEST_DB_NAME: str = "society_management_test"
    RUN_MONGO_INTEGRATION: str = "0"

    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "admin123"

    CORS_ORIGINS: str = "http://localhost:5173"
    LIBREOFFICE_BIN: str = "soffice"
    LOG_LEVEL: str = "INFO"

    STORAGE_BACKEND: str = "local"  # "s3" for production, "local" for dev
    S3_ENDPOINT_URL: str = ""
    S3_BUCKET_NAME: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"
    LOCAL_STORAGE_DIR: str = "./storage"
    TEMPLATES_DIR: str = "./templates"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
