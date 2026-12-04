"""Métricas do serviço, no formato do Prometheus."""

from prometheus_client import Counter, Histogram

EXECUTIONS = Counter("ai_agent_executions", "Execuções por agente e resultado", ["agent", "status"])
TOKENS = Counter("ai_agent_tokens", "Tokens consumidos", ["agent", "direction"])
DURATION = Histogram(
    "ai_agent_duration_seconds",
    "Duração da análise, com novas tentativas",
    ["agent"],
    buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300),
)
