"""Erros esperados. O ``code`` é público e estável; detalhe interno fica só no log."""


class ServiceError(Exception):
    code = "internal-error"


class InvalidInputError(ServiceError):
    code = "invalid-input"


class ModelOutputRejectedError(ServiceError):
    """A resposta do modelo não cumpriu o contrato ou citou evidência inexistente."""

    code = "model-output-rejected"


class FoundryUnavailableError(ServiceError):
    """Falha passageira. Pode ser repetida dentro do prazo da análise."""

    code = "foundry-unavailable"

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class FoundryRejectedError(ServiceError):
    """Falha que não melhora com repetição: autenticação, permissão, requisição inválida ou filtro de conteúdo."""

    code = "foundry-rejected"


class CapacityError(ServiceError):
    code = "capacity-exceeded"


class BudgetExceededError(ServiceError):
    code = "daily-token-budget-exceeded"
