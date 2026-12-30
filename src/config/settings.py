"""Application settings via Pydantic BaseSettings."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DB_", extra="ignore")

    server: str = Field(r"localhost", alias="DB_SERVER")
    name: str = Field("ALI", alias="DB_NAME")
    driver: str = Field("ODBC Driver 18 for SQL Server", alias="DB_DRIVER")
    trusted_connection: str = Field("yes", alias="DB_TRUSTED_CONNECTION")
    trust_server_certificate: str = Field("yes", alias="DB_TRUST_SERVER_CERTIFICATE")
    user: str = Field("", alias="DB_USER")
    password: str = Field("", alias="DB_PASSWORD")
    url: str = Field("", alias="DATABASE_URL")
    include_tables: str = Field("", alias="DB_INCLUDE_TABLES")
    # real = the company database (DB_NAME); demo = synthetic tables only, in DEMO_DB_NAME
    # (built by scripts/make_demo_data.py). Switched in .env only, never from the UI.
    data_mode: str = Field("real", alias="DATA_MODE")
    demo_name: str = Field("ALI_DEMO", alias="DEMO_DB_NAME")
    pool_min: int = 1
    pool_max: int = 5
    max_rows: int = 10_000

    @field_validator("data_mode")
    @classmethod
    def _check_mode(cls, value: str) -> str:
        mode = (value or "real").strip().lower()
        if mode not in ("real", "demo"):
            raise ValueError(f"DATA_MODE must be 'real' or 'demo', not {value!r}")
        return mode

    @property
    def demo(self) -> bool:
        return self.data_mode == "demo"

    @property
    def database_name(self) -> str:
        """The database the app reads: DEMO_DB_NAME in demo mode, else DB_NAME."""
        return self.demo_name if self.demo else self.name

    def tables_list(self) -> list[str]:
        """Comma-separated table allowlist; empty means all tables."""
        return [t.strip() for t in self.include_tables.split(",") if t.strip()]

    def connection_string(self) -> str:
        """Build the pyodbc connection string."""
        if self.url:
            if self.demo:
                raise ValueError("DATA_MODE=demo needs DB_SERVER + DEMO_DB_NAME; remove DATABASE_URL")
            return self.url
        if self.demo and self.demo_name.strip().lower() == self.name.strip().lower():
            raise ValueError("DEMO_DB_NAME must differ from DB_NAME (the demo database holds only fake data)")
        parts = [
            f"DRIVER={{{self.driver}}}",
            f"SERVER={self.server}",
            f"DATABASE={self.database_name}",
        ]
        if self.user:
            parts += [f"UID={self.user}", f"PWD={self.password}"]
        else:
            parts.append(f"Trusted_Connection={self.trusted_connection}")
        parts.append(f"TrustServerCertificate={self.trust_server_certificate}")
        return ";".join(parts)


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OPENAI_", extra="ignore")

    api_key: str = ""
    base_url: str = ""
    model: str = "gpt-4o"
    temperature: float = 0.0
    max_tokens: int = 4096
    request_timeout: int = 60
    # Fast/cheap model used only for the SQL fallback (intent, answers, charts
    # and self-checks are done in code, so this is the only LLM call left).
    fast_model: str = ""
    fast_max_tokens: int = 1000


class LangSmithSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LANGSMITH_", extra="ignore")

    enabled: bool = False
    api_key: str = Field("", alias="LANGCHAIN_API_KEY")
    project: str = Field("ai-data-analyst", alias="LANGCHAIN_PROJECT")
    tracing_v2: bool = Field(True, alias="LANGCHAIN_TRACING_V2")


class LangfuseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LANGFUSE_", extra="ignore")

    enabled: bool = False
    public_key: str = ""
    secret_key: str = ""
    host: str = "https://cloud.langfuse.com"


class HeliconeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="HELICONE_", extra="ignore")

    enabled: bool = False
    api_key: str = ""


class BraintrustSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BRAINTRUST_", extra="ignore")

    enabled: bool = False
    api_key: str = ""


class EmailSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EMAIL_", extra="ignore")

    enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    from_address: str = ""
    use_tls: bool = True
    allowed_domains: str = ""

    def domains(self) -> set[str]:
        return {domain.strip().lower() for domain in self.allowed_domains.split(",") if domain.strip()}


class AnalystSettings(BaseSettings):
    """Catalog-driven telecom analyst (plans SQL over the telecom schema, explains results)."""

    model_config = SettingsConfigDict(env_prefix="ANALYST_", extra="ignore")

    enabled: bool = True
    model: str = ""  # empty -> OPENAI_MODEL
    max_tokens: int = 3000  # final answers use ~1.5k; caps runaway turns; raise when ANALYST_REASONING is on
    temperature: float = 0.2  # a little sampling stops greedy repetition loops of identical tool calls
    max_queries: int = 3
    max_rows: int = 500
    query_timeout: int = 90
    catalog_path: str = ""  # empty -> semantic/telecom_kpi_catalog.yaml
    # ReAct loop: tool-calling turns before the agent must answer, and self-critique
    max_steps: int = 6
    critic: str = "llm"  # llm (rules + LLM review) | rules (number/SQL checks only) | off
    critic_model: str = ""  # empty -> OPENAI_FAST_MODEL, then the analyst model
    max_critiques: int = 1  # revision rounds the critic may ask for
    reasoning: str = "off"  # hidden reasoning of the agent: off | low | medium | high | "" (provider default)
    quick_model: str = ""  # Quick answer mode only: a faster tool-calling model; empty -> the agent model


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ai-data-analyst"
    log_level: str = "INFO"
    output_dir: str = "output"

    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    langsmith: LangSmithSettings = Field(default_factory=LangSmithSettings)
    langfuse: LangfuseSettings = Field(default_factory=LangfuseSettings)
    helicone: HeliconeSettings = Field(default_factory=HeliconeSettings)
    braintrust: BraintrustSettings = Field(default_factory=BraintrustSettings)
    email: EmailSettings = Field(default_factory=EmailSettings)
    analyst: AnalystSettings = Field(default_factory=AnalystSettings)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
