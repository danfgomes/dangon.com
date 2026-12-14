from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    SECRET_KEY: SecretStr
    DATABASE_URL: str
    algorithm: str = "HS256"
    access_token_ex: int = 30

    s3_bucket_name: str
    s3_region: str = "us-east-2"
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    s3_endpoint_url: str | None = None

    max_upload_size_bytes: int = 5 * 1024 * 1024

    posts_per_page: int = 5

    reset_token_expiration_minutes: int = 60
    verification_code_expiration_minutes: int = 15
    verification_max_attempts: int = 3
    profile_picture_max_uploads: int = 3
    profile_picture_window_seconds: int = 3600
    email_resend_max_requests: int = 3
    email_resend_window_seconds: int = 900

    environment: str = "production"

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    resend_api_key: SecretStr | None = None

    mail_server: str = "sandbox.smtp.mailtrap.io"
    mail_port: int = 587
    mail_username: str = ""
    mail_password: SecretStr = SecretStr("")

    mail_use_tls: bool = True
    mail_from: str = "noreply@dangon.com"
    mail_from_name: str = "Dangon.com"
    frontend_url: str = "http://localhost:8000"


settings = Settings()
