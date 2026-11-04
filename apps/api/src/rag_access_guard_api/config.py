"""Environment-backed application configuration."""

import ipaddress
import re
from pathlib import Path
from typing import ClassVar, Final, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, PostgresDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from rag_access_guard_api.services.model_profiles import ProfileId

DEFAULT_DATABASE_URL: Final[PostgresDsn] = PostgresDsn(
    "postgresql+psycopg://rag_guard:local-dev-only@127.0.0.1:55432/rag_access_guard"
)
DATABASE_MAX_OVERFLOW: Final = 5
DATABASE_POOL_SIZE: Final = 5
DATABASE_TIMEOUT_SECONDS: Final = 2
GENERATION_MAX_ATTEMPTS: Final = 2
GENERATION_TIMEOUT_SECONDS: Final = 60
INFERENCE_RECOVERY_SECONDS: Final = 20
PENDING_LEASE_SECONDS: Final = 180


class Settings(BaseSettings):
    """Validated process configuration."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="RAG_ACCESS_GUARD_",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    database_url: PostgresDsn = DEFAULT_DATABASE_URL
    auth_origin: str = "https://localhost:5173"
    auth_limit_secret: SecretStr = SecretStr("")
    loopback_development: bool = False
    bind_host: str = "127.0.0.1"
    retrieval_config_path: Path | None = None
    relevance_config_path: Path | None = None
    suggestions_path: Path | None = None
    llm_adapter: Literal["disabled", "fake", "ollama"] = "disabled"
    model_profile: ProfileId = "qwen3-thinking-legacy-v1"
    runtime_profile: Literal["standard", "local-fast-v1"] = "standard"
    local_fast_threads: int = Field(default=2, ge=2, le=4)
    e5_execution: Literal["isolated", "resident"] = "isolated"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_supervisor_config_path: Path | None = None
    generation_timeout_seconds: int = Field(default=GENERATION_TIMEOUT_SECONDS, gt=0, le=60)
    pending_lease_seconds: int = Field(default=PENDING_LEASE_SECONDS, gt=0)

    @model_validator(mode="after")
    def validate_fast_runtime(self) -> Self:
        """Keep process reuse opt-in and bound to the accepted local semantic bundle."""
        if self.local_fast_threads not in {2, 4}:
            message = "Fast runtime supports only two or four CPU threads"
            raise ValueError(message)
        if self.runtime_profile == "local-fast-v1" and (
            self.model_profile != "qwen25-extractive-small-demo-v3"
            or self.llm_adapter != "ollama"
            or not self.loopback_development
            or self.e5_execution != "isolated"
            or self.relevance_config_path is None
        ):
            message = "Fast runtime requires the local V5 Ollama bundle"
            raise ValueError(message)
        return self

    @model_validator(mode="after")
    def validate_relevance_profile(self) -> Self:
        """Enable the measured relevance bundle only through explicit local configuration."""
        enabled = self.relevance_config_path is not None
        mask_bundle = self.model_profile == "qwen25-extractive-small-demo-v3"
        if enabled != mask_bundle or (
            enabled and (self.llm_adapter != "ollama" or not self.loopback_development)
        ):
            message = "Relevance triage requires the local small-v3 Ollama bundle"
            raise ValueError(message)
        return self

    @model_validator(mode="after")
    def validate_e5_execution(self) -> Self:
        """Resident embeddings require the measured local CPU demonstration profile."""
        if self.e5_execution == "resident" and (
            self.model_profile != "qwen35-extractive-cpu-demo-v1"
            or self.llm_adapter != "ollama"
            or not self.loopback_development
        ):
            message = "Resident E5 requires the local CPU Ollama demonstration"
            raise ValueError(message)
        return self

    @model_validator(mode="after")
    def validate_generation_budget(self) -> Self:
        """Keep both bounded attempts within the non-renewable request lease."""
        if self.pending_lease_seconds <= (
            GENERATION_MAX_ATTEMPTS * self.generation_timeout_seconds + INFERENCE_RECOVERY_SECONDS
        ):
            message = "Lease must exceed both generation attempts"
            raise ValueError(message)
        return self

    @model_validator(mode="after")
    def validate_ollama_url(self) -> Self:
        """This prototype sends protected data only to a local, operator-set endpoint."""
        url = urlsplit(self.ollama_base_url)
        if (
            url.scheme != "http"
            or not url.hostname
            or not is_loopback(url.hostname)
            or url.username
            or url.password
            or url.path
            or url.query
            or url.fragment
            or url.port is None
        ):
            message = "Ollama requires an HTTP loopback origin with explicit port"
            raise ValueError(message)
        return self

    @model_validator(mode="after")
    def validate_auth_settings(self) -> Self:
        """Require operator secret and an exact origin with explicit local opt-in."""
        if not re.fullmatch(r"[0-9a-fA-F]{64}", self.auth_limit_secret.get_secret_value()):
            message = "Auth limit secret must be 32 bytes encoded as hexadecimal"
            raise ValueError(message)
        origin = urlsplit(self.auth_origin)
        if (
            not origin.hostname
            or origin.username
            or origin.password
            or origin.path
            or origin.query
            or origin.fragment
            or "*" in self.auth_origin
            or origin.scheme not in {"http", "https"}
        ):
            message = "Auth origin must be one exact scheme, host and optional port"
            raise ValueError(message)
        if self.loopback_development:
            if (
                origin.scheme != "http"
                or not is_loopback(origin.hostname)
                or not is_loopback(self.bind_host)
            ):
                message = "Development auth requires HTTP loopback origin and bind host"
                raise ValueError(message)
        elif origin.scheme != "https":
            message = "Authentication requires HTTPS unless loopback development is explicit"
            raise ValueError(message)
        return self


def is_loopback(host: str) -> bool:
    """Accept localhost or numeric loopback addresses without DNS trust."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
