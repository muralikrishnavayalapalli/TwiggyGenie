from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy"
    delivery_speed_kmh: float = 20.0
    road_factor: float = 1.3
    app_timezone: str = "Asia/Kolkata"
    mcp_allowed_hosts: str = "localhost:*,127.0.0.1:*,twiggygenie.onrender.com,twiggygenie.onrender.com:*"
    mcp_allowed_origins: str = "http://localhost:*,http://127.0.0.1:*,https://twiggygenie.onrender.com"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def mcp_hosts(self) -> list[str]:
        return [host.strip() for host in self.mcp_allowed_hosts.split(",") if host.strip()]

    @property
    def mcp_origins(self) -> list[str]:
        return [origin.strip() for origin in self.mcp_allowed_origins.split(",") if origin.strip()]


settings = Settings()
