from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "postgresql+asyncpg://vpn:vpn@localhost:5432/vpndb"
    SECRET_KEY: str = "insecure-dev-key"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    LOGIN_CODE_EXPIRE_MINUTES: int = 10
    EMAIL_PROVIDER: str = "console"
    FIRST_ADMIN_EMAIL: str = "admin@example.com"


settings = Settings()
