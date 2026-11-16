"""Settings from the environment (and Icurus/.env). Secrets never reach the browser (NF-12)."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(ROOT / ".env", ROOT / "backend" / ".env"), env_prefix="ICURUS_", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+asyncpg://localhost/icurus"
    redis_url: str = "redis://localhost:6379/0"
    # public origin of the web app, for links in emails and OAuth redirects
    web_origin: str = "http://localhost:3000"
    # the API's own public origin as the browser sees it (the web build proxies /api)
    api_public: str = "http://localhost:3000/api"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000", "http://localhost:4173", "tauri://localhost", "http://tauri.localhost"])
    secret_key: str = "dev-only-change-me"  # = DEV_SECRET; refused outside development
    session_days: int = 30
    cookie_secure: bool = False

    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "ICURUS <no-reply@icurus.app>"

    google_client_id: str = ""
    google_client_secret: str = ""

    # "local" keeps objects under data_dir; "s3" uses the S3-compatible endpoint below
    storage: str = "local"
    data_dir: str = str(ROOT / "backend" / ".data")
    # "inline" runs jobs in the API process; "redis" queues them for `arq icurus.worker.WorkerSettings`
    queue: str = "inline"
    max_region_km2: float = 2500.0
    # R-11 (provisional until OQ-8): confirm above, refuse above, and a monthly Project quota
    run_confirm_units: float = 20.0
    run_hard_limit_units: float = 200.0
    project_quota_units: float = 1000.0
    user_quota_units: float = 500.0
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "icurus"
    s3_access_key: str = "icurus"
    s3_secret_key: str = "icurus-dev-secret"
    titiler_url: str = "http://localhost:8001"

    groq_api_key: str = Field(default="", validation_alias="GROQ_API_KEY")
    openai_api_key: str = Field(default="", validation_alias="OPENAI_API_KEY")
    llm_provider: str = Field(default="", validation_alias="LLM_PROVIDER")
    use_openai: bool = Field(default=False, validation_alias="USE_OPENAI")
    openai_model: str = Field(default="", validation_alias="OPENAI_MODEL")
    llm_model: str = "openai/gpt-oss-120b"

    @property
    def is_openai(self) -> bool:
        if self.use_openai or self.llm_provider.lower() == "openai":
            return True
        if self.llm_provider.lower() == "groq":
            return False
        return bool(self.openai_api_key and not self.groq_api_key)

    @property
    def active_llm_api_key(self) -> str:
        return self.openai_api_key if self.is_openai else self.groq_api_key

    @property
    def active_llm_model(self) -> str:
        if self.is_openai:
            return self.openai_model or ("gpt-4o" if "gpt-oss" in self.llm_model else self.llm_model)
        return self.llm_model

    # ---- ICU-BE-003 research engine (WP-01; spec p. 27 Table 13, p. 61 §22.1) ----
    # LLM: a smaller model for cheap steps (Q-9) and the Groq limits the token scheduler paces to
    llm_model_small: str = "openai/gpt-oss-20b"
    llm_tpm: int = 8000
    llm_tpd: int = 200000
    llm_rpm: int = 30
    llm_rpd: int = 1000
    # Q-1: Table 17 (p. 33) ceilings are hard limits; Table 7 (p. 16) typical use plans quotas
    mode_tokens_max: dict[str, int] = Field(default_factory=lambda: {"base": 6000, "mild": 12000, "deep": 40000})
    mode_tokens_typical: dict[str, int] = Field(default_factory=lambda: {"base": 4500, "mild": 9000, "deep": 30000})
    # Q-2: answers per user per day by mode (p. 61), a second limit beside the compute units above
    mode_daily_quota: dict[str, int] = Field(default_factory=lambda: {"base": 40, "mild": 15, "deep": 3})
    # selection weights per mode (Table 16, p. 31); overrides merge over the defaults in conversation/modes.py
    selection_weights: dict[str, dict[str, float]] = Field(default_factory=dict)

    # Kaggle model workers reached through ngrok (p. 37 to 39); an empty URL means not configured
    worker_terra_url: str = ""
    worker_helios_url: str = ""
    worker_cosmos_url: str = ""
    worker_token: str = ""
    worker_secret: str = ""  # HMAC-SHA256 key for X-ICURUS-Signature
    worker_health_ttl_s: int = 300
    worker_offline_recheck_s: int = 600
    worker_month_requests: int = 20000
    worker_quota_warn: float = 0.7

    # exchange bucket the workers upload to through pre-signed PUT URLs (Q-7; p. 25, p. 38)
    exchange_endpoint: str = ""
    exchange_bucket: str = ""
    exchange_access_key: str = ""
    exchange_secret_key: str = ""
    exchange_put_ttl_s: int = 1800
    # Spending guards for the bucket (Cloudflare R2 free tier: 10 GB stored, 1 million Class A and
    # 10 million Class B operations a month). R2 itself has no spending cap, so the backend refuses
    # to issue upload URLs once any of these would be crossed; outputs then stay on the worker disk.
    # A pre-signed PUT cannot cap the size of what is sent, so each object is measured after the
    # task and deleted when it is over the per-object limit.
    exchange_max_object_mb: int = 200
    exchange_max_total_gb: float = 9.0  # 1 GB of headroom under the 10 GB free tier
    exchange_daily_uploads: int = 1000
    exchange_daily_gb: float = 2.0
    exchange_month_class_a: int = 1_000_000
    exchange_month_class_b: int = 10_000_000
    exchange_quota_warn: float = 0.7
    # temporary model outputs are deleted this long after their URL was issued
    exchange_retention_h: int = 24
    exchange_cleanup_interval_s: int = 3600

    def exchange_configured(self) -> bool:
        return bool(self.exchange_endpoint and self.exchange_bucket and self.exchange_access_key and self.exchange_secret_key)

    # data providers (p. 46 to 47)
    copernicus_marine_username: str = ""
    copernicus_marine_password: str = ""
    cds_api_key: str = ""  # optional; ERA5 through the Copernicus CDS is experimental
    openmeteo_base: dict[str, str] = Field(default_factory=dict)  # per-API host overrides, e.g. {"archive": "https://..."}
    user_agent: str = "ICURUS/1.0 (+https://icurus.app/contact)"

    # connector cache time to live in seconds by source type (Table 28, p. 47); None keeps an
    # entry until the source's release changes
    cache_ttl: dict[str, int | None] = Field(
        default_factory=lambda: {"realtime": 300, "forecast": 3600, "recent": 21600, "archive": 2592000, "static": None}
    )

    # deployment owners who may use /admin (G-5); emails, compared case-insensitively
    admin_emails: list[str] = Field(default_factory=list)

    def worker_urls(self) -> dict[str, str]:
        return {"terra": self.worker_terra_url, "helios": self.worker_helios_url, "cosmos": self.worker_cosmos_url}


DEV_SECRET = "dev-only-change-me"


def check_production(s: Settings) -> list[str]:
    """What stops a non-development deployment from starting: a secret anyone can read signs
    sessions, tile and picture links; cookies must not travel without TLS; worker requests must
    be signed with a strong secret."""
    if s.env == "dev":
        return []
    problems = []
    if s.secret_key == DEV_SECRET or len(s.secret_key) < 32:
        problems.append("ICURUS_SECRET_KEY must be set to a random value of at least 32 characters")
    if not s.cookie_secure:
        problems.append("ICURUS_COOKIE_SECURE must be true outside development")
    if not s.web_origin.startswith("https://"):
        problems.append("ICURUS_WEB_ORIGIN must be an https:// origin outside development")
    if any(s.worker_urls().values()) and len(s.worker_secret) < 32:
        problems.append("ICURUS_WORKER_SECRET must be at least 32 characters when a worker URL is set")
    if s.exchange_configured() and s.exchange_retention_h * 3600 <= s.exchange_put_ttl_s:
        problems.append("ICURUS_EXCHANGE_RETENTION_H must outlast ICURUS_EXCHANGE_PUT_TTL_S, or cleanup can delete objects a worker is still uploading")
    return problems


@lru_cache
def settings() -> Settings:
    s = Settings()
    if problems := check_production(s):
        raise RuntimeError("ICURUS will not start: " + "; ".join(problems))
    return s
