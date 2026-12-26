"""Runtime configuration for Social-Commerce Value & Trust AI Agent."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Social-Commerce Value & Trust AI Agent"
    app_version: str = "1.1.0"
    app_env: str = "development"  # "development" | "production"
    cors_allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    console_admin_key: Optional[str] = None

    # Gateway (thai-ai-gateway v1.5.0)
    thai_ai_gateway_url: str = "http://localhost:8001"
    thai_ai_gateway_admin_key: str = "tgw-admin-change-me-in-prod"
    gateway_mode: str = "embedded"  # "live" in Docker Compose | "embedded" in standalone pytest
    thb_per_usd: float = 34.5

    # Sprint 3 Live Thai Pilot Adapters (default mock for zero-cost local dev & CI)
    adapter_mode: str = "mock"  # "mock" | "live"
    line_channel_secret: Optional[str] = None
    line_channel_access_token: Optional[str] = None
    slip_provider: str = "slipok"  # "slipok" | "easyslip"
    slipok_branch_id: Optional[str] = None
    slipok_api_key: Optional[str] = None
    easyslip_api_key: Optional[str] = None

    # Encrypted Session PII Vault (Fernet local/pilot; KMS envelope key ID in prod)
    pii_vault_fernet_key: Optional[str] = None
    pii_vault_kms_key_id: Optional[str] = None

    # Merchant & Policy Settings
    shop_id: str = "shop_siamglow"
    shop_name: str = "SiamGlow Studio (สยามโกลว์ สตูดิโอ)"
    shop_daily_budget_thb: float = 50.00
    return_window_days: int = 7
    free_shipping_threshold_thb: float = 990.00
    standard_shipping_fee_thb: float = 45.00

    # Persistence
    db_path: str = "./data/commerce.db"
    checkpoint_db_path: str = "./data/checkpoints.sqlite"

    # Optional Observability (Langfuse)
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # Optional Live LLM Credentials
    aws_region: str = "ap-southeast-7"
    openai_api_key: Optional[str] = None

    def ensure_data_dirs(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.checkpoint_db_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_data_dirs()
    return settings
