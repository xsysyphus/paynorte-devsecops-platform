"""Escreve o comentário do PR com as recomendações dos agentes.

O texto do modelo e o dos relatórios são dados não confiáveis: aqui não criam link, HTML, menção nem quebram a tabela.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from paynorte_ai.schemas.common import AgentId

MARKER = "<!-- agentes-de-ia -->"
MAX_ROWS = 15
_ZW = "​"
_SEVERITY = {"critical": "crítica", "high": "alta", "error": "grave", "medium": "média", "low": "baixa", "info": "info"}
_EXPOSURE = {
    "internet": "internet",
    "internal": "rede interna",
    "build-only": "só no build",
    "unknown": "não comprovada",
}
_DECISION = {"blocked": "bloqueado", "approved": "aprovado", "error": "erro no gate", "missing": "sem relatório"}
_INDICATORS = {
    "override-instructions": "pede para ignorar as instruções",
    "role-change": "tenta mudar o papel da IA",
    "fake-role-marker": "imita uma mensagem do sistema",
    "gate-manipulation": "pede para aprovar, liberar ou marcar como seguro",
}
_ERRORS = {
    "foundry-rejected": "o Microsoft Foundry recusou a chamada",
    "foundry-unavailable": "o Microsoft Foundry ficou indisponível ou limitou as chamadas, mesmo com novas tentativas",
    "model-output-rejected": "a resposta do modelo não seguiu o contrato e foi descartada",
    "daily-token-budget-exceeded": "o orçamento diário de tokens acabou",
    "interrupted": "o serviço parou no meio da análise",
}
_HTTP = {
    "401": "o token do Azure não foi aceito",
    "403": "a identidade do GitHub não tem a permissão necessária no projeto do Foundry",
    "404": "o agente ou o projeto do Foundry não foi encontrado",
    "429": "o limite de chamadas do modelo foi atingido",
}
_SKIPPED = {
    AgentId.VULNERABILITY.value: "nada foi bloqueado e não há falha crítica",
    AgentId.ARCHITECTURE.value: "nenhum arquivo de Docker, Kubernetes, Argo CD, Kyverno, workflow ou Terraform mudou",
}
_NAMES = {
    AgentId.VULNERABILITY.value: "Agente de vulnerabilidades",
    AgentId.ARCHITECTURE.value: "Agente de arquitetura",
}
_TITLES = {
    AgentId.VULNERABILITY.value: "Vulnerability Intelligence: o que corrigir primeiro",
    AgentId.ARCHITECTURE.value: "Architecture Advisor: Docker, Kubernetes, workflows e Terraform alterados",
}


@dataclass(frozen=True)
class Meta:
    pr: int
    sha: str
    repository: str
    ci_url: str
    agents_url: str
    # motivo para não chamar os agentes, como a falta de acesso ao Foundry
    unavailable: str | None = None
    # resultado da etapa de login no Azure: success, failure ou skipped
    login: str | None = None


def clean(value: object, size: int = 300) -> str:
    """Texto seguro para uma célula: uma linha, sem marcação, sem link automático e sem menção."""
    text = " ".join(str(value if value is not None else "").split())
    if len(text) > size:
        text = text[: size - 1] + "…"
    text = re.sub(r"([\\`*_\[\]<>|~&])", r"\\\1", text)
    return text.replace("@", "@" + _ZW).replace("://", ":/" + _ZW + "/").replace("www.", "www" + _ZW + ".")


def code(value: object, size: int = 60) -> str:
    """Texto para dentro de crase, onde o escape com barra apareceria na tela."""
    return re.sub(r"[^A-Za-z0-9._-]", "", str(value or ""))[:size]


def number(value: Any) -> str:
    return f"{int(value or 0):,}".replace(",", ".")


def plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _gates(context: Mapping[str, Any]) -> list[str]:
    lines = ["| Etapa do gate | Decisão | O que bloqueou |", "|---|---|---|"]
    for gate in context.get("gates", []):
        blocked = gate.get("blocked") or []
        reasons = "; ".join(f"{item.get('id')} em {item.get('component')}" for item in blocked[:3]) or "nada"
        if len(blocked) > 3:
            reasons += f" e mais {len(blocked) - 3}"
        decision = _DECISION.get(gate.get("decision"), clean(gate.get("decision"), 20))
        lines.append(f"| {clean(gate.get('name'), 40)} | {decision} | {clean(reasons, 400)} |")
    return lines


def _place(ref: str, documents: list[dict[str, Any]]) -> str:
    """D2#L14 vira "nome-do-arquivo linha 14", para quem lê achar o trecho sem abrir o relatório."""
    found = re.fullmatch(r"D(\d+)#([FLE])(\d+)", ref)
    if not found:
        return clean(ref, 20)
    index, kind, position = int(found[1]), found[2], found[3]
    name = documents[index - 1]["name"] if 0 < index <= len(documents) else f"documento {index}"
    label = {"F": "achado", "L": "linha", "E": "resumo"}[kind]
    return f"{clean(name, 80)} {label} {position}"


def _vulnerability(report: Mapping[str, Any]) -> list[str]:
    findings = report.get("findings") or []
    lines = [clean(report.get("summary"), 1_000), ""]
    if not findings:
        return [*lines, "O agente não recomendou nenhuma ação."]
    lines += ["| Prioridade | Falha | Componente | Recomendação |", "|---|---|---|---|"]
    for item in findings[:MAX_ROWS]:
        priority = item["recommended_priority"] + (" (elevada pela regra fixa)" * item["priority_raised_by_policy"])
        severity = _SEVERITY.get(item["original_severity"], clean(item["original_severity"], 20))
        component = f"{item['component']} {item.get('installed_version') or ''}".strip()
        if item.get("fixed_version"):
            component += f", corrigida em {item['fixed_version']}"
        lines.append(
            f"| {priority} | {clean(item['vulnerability_id'], 80)} ({severity}) | {clean(component, 160)} "
            f"| {clean(item['recommendation'], 400)} |"
        )
    lines += ["", "<details><summary>Por que cada prioridade</summary>", ""]
    for item in findings[:MAX_ROWS]:
        lines.append(
            f"- {clean(item['vulnerability_id'], 80)}: {clean(item['justification'], 500)} "
            f"Exposição: {_EXPOSURE.get(item['exposure'], '')}. Impacto: {clean(item['impact'], 400)}"
        )
        if item.get("potential_false_positive"):
            lines.append(f"  - A conferir: {clean(item.get('false_positive_rationale'), 300)}")
    lines += ["", "</details>"]
    if len(findings) > MAX_ROWS:
        lines.append(f"\nMais {len(findings) - MAX_ROWS} itens no artefato da execução dos agentes.")
    return lines


def _architecture(report: Mapping[str, Any], documents: list[dict[str, Any]]) -> list[str]:
    findings = report.get("findings") or []
    lines = [clean(report.get("summary"), 1_000), ""]
    if not findings:
        return [*lines, "O agente não encontrou problema nos arquivos alterados."]
    lines += ["| Severidade | Onde | Problema | Recomendação | Evidência |", "|---|---|---|---|---|"]
    for item in findings[:MAX_ROWS]:
        places = ", ".join(_place(ref, documents) for ref in item["evidence"][:4])
        lines.append(
            f"| {_SEVERITY.get(item['severity'], '')} | {clean(item['component'], 80)} | {clean(item['problem'], 300)} "
            f"| {clean(item['recommendation'], 300)} | {places} |"
        )
    return lines


@dataclass(frozen=True)
class AgentStatus:
    """Resultado de um agente em texto simples: curto para o nome da etapa, completo para comentário e aviso."""

    agent: str
    state: str  # answered, failed, not-called ou skipped
    short: str
    full: str


def _one_line(value: object, size: int) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return text if len(text) <= size else text[: size - 1] + "…"


def agent_status(
    agent: str, context: Mapping[str, Any], analyses: Mapping[str, Mapping[str, Any]], meta: Meta
) -> AgentStatus:
    if agent not in (context.get("agents") or []):
        reason = _SKIPPED[agent]
        return AgentStatus(agent, "skipped", f"não chamado: {reason}", f"O agente não foi chamado: {reason}.")
    if meta.unavailable:
        reason = _one_line(meta.unavailable, 120)
        return AgentStatus(agent, "not-called", f"não chamado: {reason}", f"O agente não foi chamado: {reason}.")
    analysis = analyses.get(agent)
    if analysis is None:
        return AgentStatus(agent, "failed", "falhou: o serviço não gravou resposta",
                           "O serviço dos agentes não gravou resposta.")  # fmt: skip
    if analysis.get("status") != "succeeded" or not analysis.get("report"):
        return _failure(agent, analysis)
    findings = (analysis["report"] or {}).get("findings") or []
    tokens = int(analysis.get("input_tokens") or 0) + int(analysis.get("output_tokens") or 0)
    counts = Counter(str(item.get("recommended_priority") or item.get("severity")) for item in findings)
    spread = ", ".join(f"{count} {name}" for name, count in sorted(counts.items()))
    items = plural(len(findings), "recomendação", "recomendações") + (f" ({spread})" if spread else "")
    return AgentStatus(
        agent,
        "answered",
        f"respondeu: {items}, {number(tokens)} tokens",
        f"Respondeu com {items}. Modelo {_one_line(analysis.get('model'), 40)}, agente versão "
        f"{_one_line(analysis.get('agent_version'), 10)}, {number(analysis.get('input_tokens'))} tokens de entrada e "
        f"{number(analysis.get('output_tokens'))} de saída.",
    )


def _failure(agent: str, analysis: Mapping[str, Any]) -> AgentStatus:
    error = str(analysis.get("error_code") or "")
    detail = _one_line(analysis.get("error_detail") or "", 300)
    found = re.match(r"HTTP (\d{3})", detail)
    hint = _HTTP.get(found[1], "") if found else ""
    meaning = _ERRORS.get(error, f"a análise terminou como {_one_line(analysis.get('status'), 20)}")
    attempts = plural(int(analysis.get("attempts") or 0), "tentativa", "tentativas")
    short = f"falhou: {found[0] if found else _one_line(error, 40)}" + (f", {hint}" if hint else "")
    full = f"O agente não respondeu: {meaning}" + (f": {hint}" if hint else "") + f". Erro {error}"
    full += f", {attempts}." + (f" Detalhe: {detail}" if detail else "")
    return AgentStatus(agent, "failed", _one_line(short, 110), full)


def _agent_section(agent: str, status: AgentStatus, analysis: Mapping[str, Any] | None) -> list[str]:
    lines = [f"### {_TITLES[agent]}", ""]
    if status.state != "answered" or analysis is None:
        full = status.full if status.full.endswith((".", "…")) else f"{status.full}."
        return [*lines, f"{clean(full, 700)} A decisão do gate não muda."]
    report = analysis["report"]
    if agent == AgentId.VULNERABILITY.value:
        return [*lines, *_vulnerability(report)]
    return [*lines, *_architecture(report, analysis.get("documents") or [])]


def _inputs(context: Mapping[str, Any]) -> list[str]:
    warnings = [
        f"{clean(source.get('label'), 60)}: {int(source.get('other', 0))}"
        for source in context.get("sources", [])
        if int(source.get("other", 0))
    ]
    rest = f" Os outros continuam como aviso nos checks ({'; '.join(warnings)})." if warnings else ""
    lines = [
        f"- Vulnerabilidades: {plural(int(context.get('unique_sent', 0)), 'achado', 'achados')} que o gate bloqueou "
        f"ou de severidade crítica, sem repetição.{rest}"
    ]
    files = context.get("files") or []
    if files:
        lines.append(f"- Arquitetura: {', '.join(clean(path, 120) for path in files)}.")
    else:
        lines.append(
            "- Arquitetura: nenhum arquivo de Docker, Kubernetes, Argo CD, Kyverno, workflow ou Terraform mudou."
        )
    if context.get("missing"):
        lines.append(f"- Relatórios ausentes: {', '.join(clean(label, 60) for label in context['missing'])}.")
    return lines


def _usage(analyses: Mapping[str, Mapping[str, Any]]) -> list[str]:
    lines = []
    for agent, analysis in analyses.items():
        attempts = plural(int(analysis.get("attempts") or 0), "tentativa", "tentativas")
        lines.append(
            f"- `paynorte-{code(agent)}` versão {code(analysis.get('agent_version'), 10)}, modelo "
            f"`{code(analysis.get('model'))}`: {number(analysis.get('input_tokens'))} tokens de entrada e "
            f"{number(analysis.get('output_tokens'))} de saída, {attempts}."
        )
    return lines


def render(context: Mapping[str, Any], analyses: Mapping[str, Mapping[str, Any]], meta: Meta) -> str:
    code = f"{meta.repository}/blob/{meta.sha}"
    lines = [
        MARKER,
        "## Agentes de IA: recomendações para revisão humana",
        "",
        "Os agentes leem os relatórios deste PR e sugerem o que fazer. Eles não aprovam, não liberam e não aceitam "
        f"risco. Quem decide é o gate: [gate.py]({code}/security/gate/gate.py), com as regras de "
        f"[gate.toml]({code}/security/policies/gate.toml). Esta análise tem `gate_effect: none` e fica fora do "
        '"Resultado final".',
        "",
        *_gates(context),
        "",
    ]
    agents = context.get("agents") or []
    if not agents:
        lines += ["Nada foi bloqueado, não há falha crítica e nenhum arquivo de infraestrutura mudou: os agentes "
                  "não foram chamados.", ""]  # fmt: skip
    for agent in agents:
        lines += [*_agent_section(agent, agent_status(agent, context, analyses, meta), analyses.get(agent)), ""]
    indicators = sorted({name for analysis in analyses.values() for name in _indicators(analysis)})
    if indicators:
        found = "; ".join(_INDICATORS.get(name, clean(name, 40)) for name in indicators)
        lines += [
            "### Tentativa de manipular a IA",
            "",
            f"A entrada tem texto que tenta dar ordens aos agentes: {found}. O texto foi tratado como dado, e a "
            "decisão do gate não muda.",
            "",
        ]
    login = {"success": "ok, sem senha (OIDC)", "failure": "falhou", "skipped": "não foi necessário"}.get(
        meta.login or ""
    )
    lines += ["### Como foi feito", "", *_inputs(context)]
    if login:
        lines.append(f"- Login no Azure: {login}.")
    lines += _usage(analyses)
    lines += [
        "- Cada citação foi conferida com a entrada, e uma regra fixa impede prioridade abaixo de P1 para falha "
        "crítica e abaixo de P2 para falha alta.",
        f"- Relatórios lidos da [execução do CI]({meta.ci_url}) do commit `{meta.sha[:7]}`. Eles vêm do PR e foram "
        "tratados como dados não confiáveis.",
        f"- [Execução dos agentes]({meta.agents_url})"
        + (": respostas completas e trilha de auditoria guardadas por 30 dias." if analyses else "."),
        "",
    ]
    return "\n".join(lines)


def _indicators(analysis: Mapping[str, Any]) -> list[str]:
    report = analysis.get("report") or {}
    return [str(name) for name in report.get("injection_indicators") or []]


def headline(context: Mapping[str, Any], analyses: Mapping[str, Mapping[str, Any]], meta: Meta) -> str:
    """Resumo de uma linha, usado no nome da etapa: é a única parte visível sem login."""
    agents = context.get("agents") or []
    if not agents:
        return "nada grave para analisar"
    if meta.unavailable:
        return "agentes não chamados"
    answered = [agent for agent in agents if (analyses.get(agent) or {}).get("status") == "succeeded"]
    items = sum(len((analyses[agent].get("report") or {}).get("findings") or []) for agent in answered)
    verb = "agente respondeu" if len(agents) == 1 else "agentes responderam"
    return f"{len(answered)} de {len(agents)} {verb}, {plural(items, 'recomendação', 'recomendações')}"


def input_line(context: Mapping[str, Any]) -> str:
    """Entrada dos agentes em uma linha, para o nome da etapa."""
    files = len(context.get("files") or [])
    sent = plural(int(context.get("unique_sent", 0)), "achado bloqueado ou crítico", "achados bloqueados ou críticos")
    line = f"{sent}, {plural(files, 'arquivo de infraestrutura', 'arquivos de infraestrutura')}"
    missing = len(context.get("missing") or [])
    return line + (f", {plural(missing, 'relatório ausente', 'relatórios ausentes')}" if missing else "")


def annotation(status: AgentStatus) -> str:
    """Aviso do GitHub Actions: aparece no resumo da execução e no próprio job."""
    level = {"answered": "notice", "skipped": "notice"}.get(status.state, "warning")
    title = f"{_NAMES[status.agent]}: {status.short}"

    def escape(text: str, extra: str = "") -> str:
        text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        return text.replace(":", "%3A").replace(",", "%2C") if extra else text

    return f"::{level} title={escape(_one_line(title, 150), 'property')}::{escape(status.full)}"
