from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "TikTok Coin Loyalty"
    app_env: str = "dev"
    app_debug: bool = True
    app_base_url: str = "https://tiktok-coin-loyalty.onrender.com"

    database_url: str = "sqlite:///./local.db"

    line_channel_id: str = ""
    line_channel_secret: str = ""
    line_channel_access_token: str = ""
    liff_id: str = ""
    liff_url: str = ""

    worker_api_key: str = "change-me-worker-key"

    # Link delivery
    # Default flow: queue a job for the OpenBot Showcase-Linker worker (B4-Admin Tiktok)
    # to add the product to the channel's TikTok Showcase and return the real link.
    # When true, the webhook completes link jobs immediately with a generated link (legacy fallback).
    auto_complete_link_jobs: bool = False
    # Optional template for affiliate links, e.g. "https://www.tiktok.com/view/product/{product_id}"
    # Supported placeholders: {product_id}, {normalized_url}, {original_url}
    affiliate_link_template: str = ""

    # Instant trigger to the OpenBot webhook routine that wakes the Showcase-Linker worker.
    # Both values are secrets/URLs and must come from .env (never hardcode).
    openbot_trigger_url: str = ""
    openbot_trigger_secret: str = ""
    openbot_trigger_event_type: str = "link_job.created"

    # Business rules (configurable, never hardcoded in business logic)
    cashback_percentage: float = 0.10
    coin_rate: float = 1.0
    return_window_days: int = 7

    admin_line_user_id: str = ""

    @property
    def resolved_liff_url(self) -> str:
        if self.liff_url:
            return self.liff_url
        if self.liff_id:
            return f"https://liff.line.me/{self.liff_id}"
        return f"{self.app_base_url.rstrip('/')}/liff"


settings = Settings()
