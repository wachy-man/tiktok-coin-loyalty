from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "TikTok Coin Loyalty"
    app_env: str = "dev"
    app_debug: bool = True
    app_base_url: str = "http://localhost:8000"

    database_url: str = "sqlite:///./local.db"

    line_channel_id: str = ""
    line_channel_secret: str = ""
    line_channel_access_token: str = ""

    worker_api_key: str = "change-me-worker-key"

    # Business rules (configurable, never hardcoded in business logic)
    cashback_percentage: float = 0.10
    coin_rate: float = 1.0
    return_window_days: int = 7

    admin_line_user_id: str = ""


settings = Settings()
