"""Configuração por variáveis de ambiente com o prefixo PAYNORTE_AI_."""

from enum import StrEnum
from functools import cached_property
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Role(StrEnum):
    READER = "reader"
    ANALYST = "analyst"
    REVIEWER = "reviewer"


class Principal(BaseModel):
    """Cliente da API. A configuração só guarda o SHA-256 do token, nunca o token."""

    name: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{3,40}$")]
    role: Role
    kind: Literal["human", "service"]
    token_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

    @model_validator(mode="after")
    def reviewer_is_human(self) -> "Principal":
        if self.role is Role.REVIEWER and self.kind != "human":
            raise ValueError("a revisão é exclusiva de pessoas")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAYNORTE_AI_", extra="ignore", frozen=True)

    foundry_endpoint: Annotated[
        str, StringConstraints(pattern=r"^https://[a-z0-9-]+\.services\.ai\.azure\.com/api/projects/[A-Za-z0-9_-]+$")
    ]
    # azure-cli só no laboratório. Em produção a identidade é federada, sem segredo armazenado.
    identity: Literal["azure-cli", "workload-identity", "managed-identity"] = "azure-cli"
    principals: Annotated[list[Principal], Field(min_length=1)]
    agents_lock: Path = Path(__file__).parent / "agents" / "agents.lock.json"
    database: Path = Path("data/analyses.db")

    request_timeout_seconds: Annotated[float, Field(ge=5, le=300)] = 120
    analysis_deadline_seconds: Annotated[float, Field(ge=10, le=900)] = 300
    max_attempts: Annotated[int, Field(ge=1, le=4)] = 3
    max_output_tokens: Annotated[int, Field(ge=1_000, le=64_000)] = 24_000
    max_concurrency: Annotated[int, Field(ge=1, le=8)] = 2
    max_queue: Annotated[int, Field(ge=1, le=100)] = 10
    daily_token_budget: Annotated[int, Field(ge=1_000)] = 1_500_000
    max_body_bytes: Annotated[int, Field(ge=10_000, le=20_000_000)] = 6_000_000
    metrics_port: Annotated[int, Field(ge=0, le=65_535)] = 8091
    docs_enabled: bool = True

    @cached_property
    def principals_by_hash(self) -> dict[str, Principal]:
        return {principal.token_sha256: principal for principal in self.principals}
