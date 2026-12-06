"""Runtime configuration and authenticated internal calls; no browser-supplied service URLs."""

import hmac
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
from fastapi import FastAPI, Header, HTTPException


@dataclass(frozen=True)
class Settings:
    service_token: str
    database_url: str = "sqlite:///data/runtime/app.sqlite"
    redis_url: str | None = None
    cookie_secure: bool = True
    allowed_origins: tuple[str, ...] = ()
    mode: str = "real"
    urls: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls, module: str = "") -> "Settings":
        token = os.environ.get("SERVICE_TOKEN", "")
        if len(token) < 32:
            raise ValueError("Set SERVICE_TOKEN to a generated secret of at least 32 characters")
        production = os.environ.get("ENVIRONMENT") == "production"
        database = os.environ.get("DATABASE_URL", "sqlite:///data/runtime/app.sqlite")
        if production and module in ("store", "kb", "agentops") and not database.startswith("postgresql"):
            raise ValueError("Production requires Postgres DATABASE_URL")
        if production and module == "gateway" and not os.environ.get("REDIS_URL"):
            raise ValueError("Production gateway requires Redis for shared rate limits")
        return cls(
            service_token=token,
            database_url=database,
            redis_url=os.environ.get("REDIS_URL"),
            cookie_secure=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
            allowed_origins=tuple(filter(None, os.environ.get("ALLOWED_ORIGINS", "").split(","))),
            mode=os.environ.get("WORKFLOW_MODE", "real"),
            urls={
                name: os.environ.get(f"{name.upper()}_URL", f"http://{name}:8000")
                for name in (
                    "store",
                    "orchestrator",
                    "verdict",
                    "tools",
                    "kb",
                    "analyst",
                    "ideation",
                    "validators",
                    "scorer",
                    "critic",
                    "agentops",
                )
            },
        )


def internal_auth(settings: Settings) -> Callable[..., None]:
    def check(x_service_token: str = Header(default="")) -> None:
        if not settings.service_token or not hmac.compare_digest(
            x_service_token.encode(), settings.service_token.encode()
        ):
            raise HTTPException(401, "Internal authentication required")

    return check


def health_routes(app: FastAPI, module: str, ready: Callable[[], bool]) -> None:
    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "alive", "module": module}

    @app.get("/ready")
    def readiness() -> dict[str, str]:
        if not ready():
            raise HTTPException(503, "Dependencies not ready")
        return {"status": "ready", "module": module}


class Service(Protocol):
    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any: ...


class ServiceClient:
    def __init__(self, url: str, token: str, timeout: float = 15):
        self.url = url
        self.token = token
        self.timeout = timeout

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            with httpx.Client(
                base_url=self.url,
                timeout=self.timeout,
                trust_env=False,
                follow_redirects=False,
                headers={"X-Service-Token": self.token},
            ) as client:
                response = client.request(method, path, json=body, params=params)
            if response.status_code >= 400:
                status = response.status_code if response.status_code < 500 else 502
                detail = response.json().get("detail", "Upstream service unavailable")
                raise HTTPException(status, detail)
            return response.json()
        except httpx.TimeoutException as error:
            raise HTTPException(504, "Internal service timed out") from error
        except (httpx.HTTPError, ValueError) as error:
            raise HTTPException(502, "Internal service unavailable") from error
