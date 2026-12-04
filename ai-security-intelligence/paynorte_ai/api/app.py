"""API REST do serviço. Todas as rotas, menos as de saúde, exigem token."""

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import start_http_server

from paynorte_ai.agents.definitions import SPECS
from paynorte_ai.api.body_limit import BodyLimitMiddleware
from paynorte_ai.config import Principal, Role, Settings
from paynorte_ai.errors import BudgetExceededError, CapacityError, InvalidInputError, ServiceError
from paynorte_ai.integrations.foundry import AgentRunner, FoundryRunner
from paynorte_ai.orchestration.service import AnalysisService
from paynorte_ai.persistence.store import Store
from paynorte_ai.schemas.common import ALLOWED_KINDS
from paynorte_ai.schemas.requests import (
    Accepted,
    AgentInfo,
    Analysis,
    AuditEvent,
    AuditVerification,
    ReviewRequest,
    SubmitRequest,
    WorkflowRequest,
)
from paynorte_ai.security.auth import require

LOG = logging.getLogger(__name__)

Reader = Annotated[Principal, Depends(require(Role.READER, Role.ANALYST, Role.REVIEWER))]
Analyst = Annotated[Principal, Depends(require(Role.ANALYST))]
Reviewer = Annotated[Principal, Depends(require(Role.REVIEWER))]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=10_000)]

_ERROR_STATUS: dict[type[ServiceError], int] = {
    InvalidInputError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    CapacityError: status.HTTP_429_TOO_MANY_REQUESTS,
    BudgetExceededError: status.HTTP_429_TOO_MANY_REQUESTS,
}


def create_app(settings: Settings, runner: AgentRunner | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        store = Store(settings.database)
        interrupted = store.fail_interrupted()
        if interrupted:
            LOG.warning("%s análises interrompidas foram marcadas como falha", interrupted)
        app.state.store = store
        app.state.service = AnalysisService(settings, store, runner or FoundryRunner(settings))
        metrics_server = start_http_server(settings.metrics_port)[0] if settings.metrics_port else None
        yield
        await app.state.service.drain()
        if metrics_server:
            metrics_server.shutdown()
        store.close()

    app = FastAPI(
        title="PayNorte AI Security Intelligence",
        version="1.0.0",
        description=(
            "Análises consultivas de segurança. Nenhuma resposta libera pipeline, aceita risco, altera "
            "infraestrutura ou declara conformidade. Toda análise exige revisão humana."
        ),
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_body_bytes)
    _add_headers(app)
    _add_error_handlers(app)
    _add_health(app)
    _add_analysis_routes(app)
    _add_audit_routes(app)
    return app


def _add_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        return response


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ServiceError)
    async def service_error(request: Request, error: ServiceError) -> JSONResponse:
        code = _ERROR_STATUS.get(type(error), status.HTTP_500_INTERNAL_SERVER_ERROR)
        detail = str(error) if code < status.HTTP_500_INTERNAL_SERVER_ERROR else "erro interno"
        return JSONResponse({"code": error.code, "detail": detail}, code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        # a resposta padrão repetiria o conteúdo enviado, que pode ter dados sensíveis
        fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()[:20]]
        return JSONResponse({"code": "invalid-request", "fields": fields}, status.HTTP_422_UNPROCESSABLE_CONTENT)


def _add_health(app: FastAPI) -> None:
    @app.get("/health/live", tags=["saúde"])
    async def live() -> dict[str, str]:
        return {"status": "up"}

    @app.get("/health/ready", tags=["saúde"])
    def ready(request: Request) -> dict[str, str]:
        """Não consulta o Foundry: a indisponibilidade dele não pode reiniciar nem isolar o serviço."""
        _store(request).ping()
        return {"status": "up"}


def _add_analysis_routes(app: FastAPI) -> None:
    @app.get("/v1/agents", tags=["agentes"])
    def agents(_: Reader) -> list[AgentInfo]:
        return [
            AgentInfo(
                id=spec.id,
                title=spec.title,
                model=spec.model,
                accepts=sorted(ALLOWED_KINDS[spec.id]),
                tools=[],
                definition_sha256=spec.fingerprint(),
            )
            for spec in SPECS.values()
        ]

    @app.post("/v1/analyses", status_code=status.HTTP_202_ACCEPTED, tags=["análises"])
    async def submit(body: SubmitRequest, request: Request, principal: Analyst) -> Accepted:
        """Executa um agente. O resultado é consultado depois pelo identificador."""
        correlation = body.correlation_id or str(uuid.uuid4())
        return Accepted(
            correlation_id=correlation, analysis_ids=_service(request).submit([body], principal.name, correlation)
        )

    @app.post("/v1/workflows", status_code=status.HTTP_202_ACCEPTED, tags=["análises"])
    async def workflow(body: WorkflowRequest, request: Request, principal: Analyst) -> Accepted:
        """Executa até quatro agentes em sequência, com a mesma correlação."""
        correlation = body.correlation_id or str(uuid.uuid4())
        return Accepted(
            correlation_id=correlation,
            analysis_ids=_service(request).submit(body.steps, principal.name, correlation),
        )

    @app.get("/v1/analyses", tags=["análises"])
    def history(
        request: Request, _: Reader, limit: Limit = 20, offset: Offset = 0, correlation_id: str | None = None
    ) -> list[Analysis]:
        rows = _store(request).list_analyses(limit, offset, correlation_id)
        return [Analysis.model_validate(row) for row in rows]

    @app.get("/v1/analyses/{analysis_id}", tags=["análises"])
    def analysis(analysis_id: uuid.UUID, request: Request, _: Reader) -> Analysis:
        return _find(request, analysis_id)

    @app.post("/v1/analyses/{analysis_id}/review", status_code=status.HTTP_201_CREATED, tags=["revisão humana"])
    def review(analysis_id: uuid.UUID, body: ReviewRequest, request: Request, principal: Reviewer) -> Analysis:
        """Registra a opinião de uma pessoa. Não altera o gate, o relatório nem a severidade."""
        found = _find(request, analysis_id)
        if found.status != "succeeded":
            raise HTTPException(status.HTTP_409_CONFLICT, "só uma análise concluída pode ser revisada")
        if found.requested_by == principal.name:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "quem pediu a análise não pode revisá-la")
        if not _store(request).add_review(found.id, principal.name, body.decision, body.comment):
            raise HTTPException(status.HTTP_409_CONFLICT, "a análise já foi revisada")
        return _find(request, analysis_id)


def _add_audit_routes(app: FastAPI) -> None:
    @app.get("/v1/audit/events", tags=["auditoria"])
    def events(
        request: Request, _: Reviewer, after: Annotated[int, Query(ge=0)] = 0, limit: Limit = 100
    ) -> list[AuditEvent]:
        return [AuditEvent.model_validate(row) for row in _store(request).audit_trail(after, limit)]

    @app.get("/v1/audit/verification", tags=["auditoria"])
    def verification(request: Request, _: Reviewer) -> AuditVerification:
        """Recalcula toda a cadeia de hashes. Compare ``head`` com o último valor exportado."""
        return AuditVerification.model_validate(_store(request).verify_audit_trail())


def _store(request: Request) -> Store:
    store: Store = request.app.state.store
    return store


def _service(request: Request) -> AnalysisService:
    service: AnalysisService = request.app.state.service
    return service


def _find(request: Request, analysis_id: uuid.UUID) -> Analysis:
    row = _store(request).get_analysis(str(analysis_id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "análise não encontrada")
    return Analysis.model_validate(row)
