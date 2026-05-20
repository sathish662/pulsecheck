from functools import lru_cache
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class Settings(BaseSettings):
    port: int = 8000
    cpu_threshold: int = 90
    memory_threshold: int = 90
    external_check_timeout: int = 5
    external_check_url: Optional[str] = None
    log_level: str = "INFO"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @field_validator("port")
    @classmethod
    def validate_port(cls, v: int) -> int:
        if not (1 <= v <= 65535):
            raise ValueError(
                f"port must be in the range 1–65535, got {v}"
            )
        return v

    @field_validator("cpu_threshold")
    @classmethod
    def validate_cpu_threshold(cls, v: int) -> int:
        if not (1 <= v <= 100):
            raise ValueError(
                f"cpu_threshold must be in the range 1–100, got {v}"
            )
        return v

    @field_validator("memory_threshold")
    @classmethod
    def validate_memory_threshold(cls, v: int) -> int:
        if not (1 <= v <= 100):
            raise ValueError(
                f"memory_threshold must be in the range 1–100, got {v}"
            )
        return v

    @field_validator("external_check_timeout")
    @classmethod
    def validate_external_check_timeout(cls, v: int) -> int:
        if not (1 <= v <= 300):
            raise ValueError(
                f"external_check_timeout must be in the range 1–300, got {v}"
            )
        return v

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        upper = v.upper()
        if upper not in VALID_LOG_LEVELS:
            raise ValueError(
                f"log_level must be one of {sorted(VALID_LOG_LEVELS)}, got '{v}'"
            )
        return upper


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings singleton for use as a FastAPI dependency."""
    return Settings()
