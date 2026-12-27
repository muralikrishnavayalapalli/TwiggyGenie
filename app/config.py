from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy"
    delivery_speed_kmh: float = 20.0
    road_factor: float = 1.3
    app_timezone: str = "Asia/Kolkata"
    mcp_allowed_hosts: str = "localhost:*,127.0.0.1:*"
    mcp_allowed_origins: str = "http://localhost:*,http://127.0.0.1:*"

    render_external_hostname: str = ""

    port: int = 8000
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"
    # Tried in order when the main model is rate limited or unavailable.
    llm_fallback_model: str = ""
    llm_fallback_base_url: str = ""
    llm_fallback_api_key: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def mcp_hosts(self) -> list[str]:
        hosts = [host.strip() for host in self.mcp_allowed_hosts.split(",") if host.strip()]
        # Render sets this variable. The SDK does not accept wildcard subdomains.
        if self.render_external_hostname:
            hosts.append(self.render_external_hostname)
        return hosts

    @property
    def mcp_origins(self) -> list[str]:
        origins = [item.strip() for item in self.mcp_allowed_origins.split(",") if item.strip()]
        if self.render_external_hostname:
            origins.append(f"https://{self.render_external_hostname}")
        return origins


settings = Settings()
