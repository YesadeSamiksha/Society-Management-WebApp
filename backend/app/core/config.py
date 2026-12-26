from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_SECRET_KEYS = {
    "dev-secret-change-in-production",
    "change-me-to-a-strong-random-secret",
}
_DEFAULT_ADMIN_PASSWORDS = {
    "admin123",
    "change-me-admin-password",
}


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
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 5
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 900
    TRUST_PROXY_HEADERS: bool = False
    PROXY_SECRET: str = ""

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

    @property
    def cookie_secure(self) -> bool:
        return self.APP_ENV.strip().lower() != "development"

    @property
    def auth_cookie_name(self) -> str:
        return "__Host-access_token" if self.cookie_secure else "access_token"

    @property
    def resolved_templates_dir(self) -> Path:
        p = Path(self.TEMPLATES_DIR)
        if p.is_absolute():
            return p
        return (BACKEND_ROOT / p).resolve()

    def validate_production_settings(self) -> None:
        if self.APP_ENV.strip().lower() != "production":
            return
        invalid: List[str] = []
        if not self.SECRET_KEY.strip() or self.SECRET_KEY.strip() in _DEFAULT_SECRET_KEYS:
            invalid.append("SECRET_KEY")
        if not self.ADMIN_PASSWORD.strip() or self.ADMIN_PASSWORD.strip() in _DEFAULT_ADMIN_PASSWORDS:
            invalid.append("ADMIN_PASSWORD")
        if self.ACCESS_TOKEN_EXPIRE_MINUTES <= 0 or self.ACCESS_TOKEN_EXPIRE_MINUTES > 120:
            invalid.append("ACCESS_TOKEN_EXPIRE_MINUTES (must be between 1 and 120)")
        if not self.PROXY_SECRET.strip():
            invalid.append("PROXY_SECRET")
        if invalid:
            raise RuntimeError(
                f"Production configuration error: {', '.join(invalid)} must be set to non-default values."
            )


@lru_cache
def get_settings() -> Settings:
    return Settings()
