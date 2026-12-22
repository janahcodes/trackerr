from pydantic_settings import BaseSettings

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

    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()
