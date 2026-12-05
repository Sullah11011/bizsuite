from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./data/bizsuite.db"
    secret_key: str = ""
    token_ttl_minutes: int = 60 * 24
    allow_signup: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        if load_dotenv is not None:
            load_dotenv()
        secret = os.environ.get("BIZSUITE_SECRET_KEY", "")
        if not secret:
            # Fine for local development; tokens are invalidated on restart.
            secret = secrets.token_urlsafe(48)
        return cls(
            database_url=os.environ.get("BIZSUITE_DATABASE_URL", cls.database_url),
            secret_key=secret,
            token_ttl_minutes=int(os.environ.get("BIZSUITE_TOKEN_TTL_MINUTES", cls.token_ttl_minutes)),
            allow_signup=os.environ.get("BIZSUITE_ALLOW_SIGNUP", "true").lower() in ("1", "true", "yes"),
        )
