from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    env: str = "dev"
    database_url: str = "sqlite:///./dev.db"
    redis_url: str = ""  # optional: shared cache and rate-limit storage; in-process memory when empty
    sentry_dsn: str = ""
    log_level: str = "INFO"

    # Where the SPA is served; OAuth redirects go back here
    frontend_origin: str = "http://localhost:5173"
    # Comma-separated extra origins allowed to call cookie-authenticated endpoints (frontend_origin always is)
    allowed_origins: str = ""
    # Public origin that serves /api; the OAuth redirect URI is built from it, never from the Host header
    api_base_url: str = "http://localhost:8000"
    admin_emails: str = ""

    # Auth
    google_client_id: str = ""
    google_client_secret: str = ""
    github_client_id: str = ""
    github_client_secret: str = ""
    jwt_secret: str = ""
    cookie_samesite: str = "lax"
    cookie_secure: bool = False
    access_token_minutes: int = 15
    refresh_token_days: int = 14

    # Data providers
    market_provider: str = "yfinance"  # yfinance | finnhub | alphavantage | twelvedata
    market_fallback_provider: str = "twelvedata"  # skipped while its API key is empty
    news_provider: str = "finnhub"  # finnhub | newsapi
    finnhub_api_key: str = ""
    alphavantage_api_key: str = ""
    twelvedata_api_key: str = ""
    newsapi_key: str = ""

    # LLM (Gemini)
    gemini_api_key: str = ""
    llm_model: str = "gemini-flash-lite-latest"
    llm_timeout_seconds: float = 30
    llm_max_output_tokens: int = 2048
    summary_daily_limit: int = 5
    demo_summary_daily_limit: int = 3

    # Rate limits
    rate_limit_default: str = "120/minute"
    rate_limit_auth: str = "10/minute"

    # Per-user and global caps
    max_portfolios: int = 10
    max_holdings: int = 50
    max_watchlist: int = 50
    max_tracked_tickers: int = 200

    # ML
    signal_horizon: int = 5  # which trained horizon (days) the public signal uses
    # A 5-day move is close to a coin toss, so calibrated probabilities rarely leave 25-50%. These cut-offs are
    # near the 90th percentile of each class on the holdout year: only the model's strongest views become calls.
    buy_threshold: float = 0.38  # P(up)
    sell_threshold: float = 0.30  # P(down), the rarest class
    finbert_model: str = "ProsusAI/finbert"
    headline_retention_days: int = 400

    # Older than this many days counts as stale (long weekends are fine)
    stale_after_days: int = 4

    @property
    def is_prod(self) -> bool:
        return self.env.lower() in ("prod", "production")

    @property
    def origins(self) -> set[str]:
        return {self.frontend_origin, *_csv(self.allowed_origins)}

    @property
    def admins(self) -> set[str]:
        return {e.lower() for e in _csv(self.admin_emails)}


settings = Settings()
