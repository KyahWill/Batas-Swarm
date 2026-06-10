from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime config. Model ids are pinned here, not in code (ADR 0002)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"

    # Tier mapping (doc 08). Dev may run `mid` everywhere per ADR 0007 D6;
    # override per environment in .env.
    model_high: str = "qwen-max"
    model_mid: str = "qwen-plus"
    model_fast: str = "qwen-turbo"

    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()
