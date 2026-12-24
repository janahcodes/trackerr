import os

from pydantic import model_validator
from pydantic_settings import BaseSettings

# Example values that must never protect real data.
INSECURE_KEYS = {"", "change-me-in-production-use-long-random-string", "secret", "changeme", "dev"}


class Settings(BaseSettings):
    DATABASE_URL: str = "postgresql+asyncpg://trackerr:trackerr@localhost:5432/trackerr"
    SECRET_KEY: str = "change-me-in-production-use-long-random-string"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7
    # Shared with the context builder only. Empty means internal access is off.
    INTERNAL_TOKEN: str = ""
    LGBM_URL: str = "http://localhost:8003"
    CONTEXT_BUILDER_URL: str = "http://localhost:8001"
    DISTRACTION_THRESHOLD: float = 0.7
    # Set TRACKERR_DEV=1 only on your own machine to allow the example key.
    TRACKERR_DEV: bool = False

    class Config:
        env_file = ".env"
        extra = "allow"

    @model_validator(mode="after")
    def refuse_example_secret(self):
        weak = self.SECRET_KEY in INSECURE_KEYS or len(self.SECRET_KEY) < 32
        if weak and not self.TRACKERR_DEV:
            raise ValueError(
                "SECRET_KEY is missing, an example value or shorter than 32 characters. "
                "Run ./start.sh, which creates a random one, or set TRACKERR_DEV=1 for local development only."
            )
        return self


settings = Settings()
