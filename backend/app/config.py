from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VAULTS_DIR = PROJECT_ROOT / "vaults"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_prefix="LEGACYLENS_",
        extra="ignore",
    )

    app_name: str = "LegacyLens AI"
    vaults_dir: str = str(DEFAULT_VAULTS_DIR)

    # Privacy & enterprise controls
    redaction_enabled: bool = True
    strict_local_only: bool = False

    # Optional RBAC Authentication (enable for multi-user / banking deployments)
    auth_enabled: bool = False
    auth_secret: str = ""

    # Hybrid LLM config: ollama | gemini | openai | anthropic | mock
    llm_provider: str = "ollama"
    llm_model: str = "qwen2.5-coder:7b"
    vision_model: str = "llava:7b"
    ollama_base_url: str = "http://localhost:11434"

    # Embeddings: local_hash | ollama | openai | gemini
    embedding_provider: str = "local_hash"
    embedding_model: str = "nomic-embed-text"

    # Optional external API keys (read directly from env without prefix as well)
    gemini_api_key: Optional[str] = os.getenv("GEMINI_API_KEY")
    openai_api_key: Optional[str] = os.getenv("OPENAI_API_KEY")
    anthropic_api_key: Optional[str] = os.getenv("ANTHROPIC_API_KEY")

    cors_origins: str = "http://localhost:3000"

    @property
    def vaults_path(self) -> Path:
        raw = self.vaults_dir.strip()
        if raw in ("../vaults", "./vaults", "vaults", ""):
            p = DEFAULT_VAULTS_DIR
        else:
            p = Path(raw)
            if not p.is_absolute():
                p = (PROJECT_ROOT / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
