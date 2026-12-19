"""Application configuration.

Connection settings come from environment variables / .env; tuning comes from
config/settings.yaml. Relative paths are resolved against the project root.
"""
from __future__ import annotations

import ipaddress
import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Disable runtime model downloads / telemetry in libraries that might be imported.
for _k, _v in {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "DO_NOT_TRACK": "1",
    "ANONYMIZED_TELEMETRY": "False",
}.items():
    os.environ.setdefault(_k, _v)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(PROJECT_ROOT / ".env"), extra="ignore")

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_chat_model: str = "qwen3.5:4b"
    ollama_embed_model: str = "bge-m3"
    ollama_num_ctx: int = 4096
    ollama_temperature: float = 0.1
    ollama_num_predict: int = 768
    ollama_timeout_seconds: float = 300.0
    ollama_keep_alive: str = "30m"  # how long Ollama keeps the model loaded after a request

    qdrant_mode: str = "local"  # local | server | memory
    qdrant_path: str = "./data/local/vector_store"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection: str = "policy_chunks"

    database_url: str = "sqlite:///./data/local/denials.db"
    data_root: str = "./data"

    allow_real_phi: bool = False
    allow_external_llm: bool = False

    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    allowed_hosts: str = "127.0.0.1,localhost"  # Host-header allowlist (DNS-rebinding defence)
    api_token: str = ""  # optional bearer token; mandatory when API_HOST is not a loopback address
    enable_api_docs: bool = True
    pdf_parser: str = "pymupdf"
    load_knowledge_packages: bool = True  # load config/settings.yaml knowledge_packages at startup
    max_upload_mb: int = 20

    # ---- derived helpers ----
    def resolve(self, p: str) -> Path:
        path = Path(p)
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    @property
    def data_dir(self) -> Path:
        return self.resolve(self.data_root)

    @property
    def local_dir(self) -> Path:
        return self.data_dir / "local"

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def sample_dir(self) -> Path:
        return self.data_dir / "sample"

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        if url.startswith("sqlite:///") and not url.startswith("sqlite:////") and ":memory:" not in url:
            rel = url[len("sqlite:///"):]
            if not Path(rel).is_absolute():
                return "sqlite:///" + str(self.resolve(rel)).replace("\\", "/")
        return url

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.allowed_hosts.split(",") if h.strip()]


def is_loopback_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in {"localhost"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def assert_local_llm(settings: Settings) -> None:
    """Refuse to send any prompt (which may contain case facts) off this machine."""
    if not settings.allow_external_llm and not is_loopback_url(settings.ollama_base_url):
        raise RuntimeError(
            "OLLAMA_BASE_URL must point to localhost while ALLOW_EXTERNAL_LLM=false "
            f"(got host {urlparse(settings.ollama_base_url).hostname!r})."
        )


def assert_safe_bind(settings: Settings) -> None:
    """An unauthenticated API must never listen beyond this machine."""
    host = settings.api_host.strip().lower()
    loopback = host == "localhost" or is_loopback_url(f"http://{host if ':' not in host else '[' + host + ']'}")
    if not loopback and not settings.api_token:
        raise RuntimeError(
            f"API_HOST={settings.api_host!r} is not a loopback address. Set API_TOKEN (and put TLS in front) "
            "before exposing the API, or bind to 127.0.0.1."
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_app_config() -> dict[str, Any]:
    path = PROJECT_ROOT / "config" / "settings.yaml"
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def ensure_data_dirs(settings: Settings | None = None) -> None:
    s = settings or get_settings()
    for d in (s.local_dir, s.raw_dir, s.processed_dir, s.data_dir / "approved"):
        d.mkdir(parents=True, exist_ok=True)
