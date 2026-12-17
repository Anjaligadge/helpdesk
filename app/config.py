"""Settings loading.

Settings come from an optional ``settings.toml`` in the project root (see
``settings.example.toml``). The environment variable ``HELPDESK_DB`` overrides the
database URL, which is handy for tests and for running a second copy of the app.

Secrets such as an API key or the import token are never stored in the file. The settings
name the environment variable that holds each one.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS_FILE = ROOT / "settings.toml"
DEFAULT_DB_URL = f"sqlite:///{ROOT / 'data' / 'helpdesk.db'}"

# Hours allowed for a first reply, by urgency.
DEFAULT_SLA_HOURS = {"urgent": 1.0, "high": 4.0, "medium": 8.0, "low": 24.0}


@dataclass(frozen=True)
class LlmSettings:
    enabled: bool = False
    base_url: str = "http://localhost:11434/v1"   # Ollama. Any OpenAI-compatible endpoint works.
    model: str = "llama3.1"
    api_key_env: str = "HELPDESK_LLM_API_KEY"
    timeout_seconds: float = 30.0

    @property
    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) or None


@dataclass(frozen=True)
class SecuritySettings:
    ticket_limit: int = 5               # public tickets allowed per client address ...
    ticket_window_seconds: int = 600    # ... in this many seconds
    login_limit: int = 8                # failed sign-ins allowed per client address or username ...
    login_window_seconds: int = 900     # ... in this many seconds
    session_hours: int = 8
    secure_cookies: bool = False        # set true when the helpdesk is served over HTTPS
    import_token_env: str = "HELPDESK_IMPORT_TOKEN"

    @property
    def import_token(self) -> str | None:
        return os.environ.get(self.import_token_env) or None


@dataclass(frozen=True)
class Settings:
    db_url: str = DEFAULT_DB_URL
    confidence_threshold: float = 0.45
    timezone: str = "Asia/Kolkata"
    sla_hours: dict = field(default_factory=lambda: dict(DEFAULT_SLA_HOURS))
    llm: LlmSettings = field(default_factory=LlmSettings)
    security: SecuritySettings = field(default_factory=SecuritySettings)


def load_settings(path: Path = SETTINGS_FILE) -> Settings:
    data: dict = {}
    if path.exists():
        with path.open("rb") as fh:
            data = tomllib.load(fh)

    db_url = os.environ.get("HELPDESK_DB") or data.get("database", {}).get("url") or DEFAULT_DB_URL

    threshold = float(data.get("routing", {}).get("confidence_threshold", Settings.confidence_threshold))
    if not 0 <= threshold <= 1:
        raise ValueError("routing.confidence_threshold must be between 0 and 1")

    sla_hours = dict(DEFAULT_SLA_HOURS)
    for urgency, hours in data.get("sla", {}).items():
        if urgency not in DEFAULT_SLA_HOURS:
            raise ValueError(f"sla.{urgency} is not an urgency level (use urgent, high, medium or low)")
        if float(hours) <= 0:
            raise ValueError(f"sla.{urgency} must be more than 0 hours")
        sla_hours[urgency] = float(hours)

    llm_data = data.get("llm", {})
    llm = LlmSettings(
        enabled=bool(llm_data.get("enabled", LlmSettings.enabled)),
        base_url=str(llm_data.get("base_url", LlmSettings.base_url)).rstrip("/"),
        model=str(llm_data.get("model", LlmSettings.model)),
        api_key_env=str(llm_data.get("api_key_env", LlmSettings.api_key_env)),
        timeout_seconds=float(llm_data.get("timeout_seconds", LlmSettings.timeout_seconds)),
    )

    sec_data = data.get("security", {})
    defaults = SecuritySettings()
    security = SecuritySettings(
        ticket_limit=int(sec_data.get("ticket_limit", defaults.ticket_limit)),
        ticket_window_seconds=int(sec_data.get("ticket_window_seconds", defaults.ticket_window_seconds)),
        login_limit=int(sec_data.get("login_limit", defaults.login_limit)),
        login_window_seconds=int(sec_data.get("login_window_seconds", defaults.login_window_seconds)),
        session_hours=int(sec_data.get("session_hours", defaults.session_hours)),
        secure_cookies=bool(sec_data.get("secure_cookies", defaults.secure_cookies)),
        import_token_env=str(sec_data.get("import_token_env", defaults.import_token_env)),
    )
    for name in ("ticket_limit", "ticket_window_seconds", "login_limit", "login_window_seconds", "session_hours"):
        if getattr(security, name) < 1:
            raise ValueError(f"security.{name} must be 1 or more")

    return Settings(
        db_url=db_url,
        confidence_threshold=threshold,
        timezone=data.get("display", {}).get("timezone", Settings.timezone),
        sla_hours=sla_hours,
        llm=llm,
        security=security,
    )
