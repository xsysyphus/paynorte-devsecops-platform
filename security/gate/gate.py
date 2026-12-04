#!/usr/bin/env python3
"""Gate de segurança: decide, de forma determinística, se o pipeline pode seguir.

Lê apenas os relatórios dos scanners listados na política e as exceções versionadas. Não acessa a rede, não lê
análises de IA e falha fechado: relatório ausente, vazio ou inválido também bloqueia.

Códigos de saída: 0 aprovado, 1 bloqueado por achado, 2 erro de configuração ou de relatório.
"""

import argparse
import hashlib
import json
import re
import sys
import tomllib
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

SEVERITIES = ("critical", "high", "medium", "low")
CATEGORIES = ("vulnerability", "misconfiguration", "sast", "secret", "dast")
SEMGREP_SEVERITY = {
    "CRITICAL": "critical", "ERROR": "high", "HIGH": "high", "WARNING": "medium", "MEDIUM": "medium",
    "INFO": "low", "LOW": "low",
}  # fmt: skip
# ferramentas que cada etapa precisa ter, qualquer que seja a política
REQUIRED_TOOLS = {"source": {"gitleaks", "semgrep", "trivy"}, "image": {"trivy"}, "dast": {"zap"}}
# risco do ZAP: 3 alto, 2 médio, 1 baixo. O 0 é informativo e não vira achado; um valor desconhecido vira alto.
ZAP_RISK = {"3": "high", "2": "medium", "1": "low"}
NON_HUMAN = re.compile(r"\[bot\]|(?:^|[-_.])(?:bot|ai|ia|agent|agente|service|pipeline|foundry)(?:$|[-_.])", re.I)


class GateError(Exception):
    """Entrada em que não dá para confiar. O gate bloqueia em vez de adivinhar."""


@dataclass(frozen=True, order=True)
class Finding:
    severity: str
    category: str
    tool: str
    id: str
    component: str
    fixed_version: str
    title: str

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.tool, self.id, self.component)


@dataclass(frozen=True)
class GateException:
    name: str
    kind: str
    tool: str
    id: str
    component: str
    justification: str
    ticket: str
    requested_by: str
    approved_by: tuple[str, ...]
    created_at: date
    expires_at: date

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.tool, self.id, self.component)


def severity(value: object) -> str:
    """Severidade desconhecida vira alta: falta de informação não pode aprovar."""
    normalized = str(value).lower()
    return normalized if normalized in SEVERITIES else "high"


def parse_trivy(data: Any) -> list[Finding]:
    if not isinstance(data, dict) or "SchemaVersion" not in data:
        raise GateError("não é um relatório do Trivy")
    findings = []
    for result in data.get("Results") or []:
        target = str(result["Target"])
        for item in result.get("Vulnerabilities") or []:
            component = f"{item['PkgName']}@{item['InstalledVersion']}"
            findings.append(
                Finding(
                    severity(item.get("Severity")),
                    "vulnerability",
                    "trivy",
                    item["VulnerabilityID"],
                    component,
                    item.get("FixedVersion") or "",
                    item.get("Title") or "",
                )
            )
        for item in result.get("Misconfigurations") or []:
            if item.get("Status", "FAIL") == "FAIL":
                findings.append(
                    Finding(
                        severity(item.get("Severity")),
                        "misconfiguration",
                        "trivy",
                        item["ID"],
                        target,
                        "",
                        item.get("Title") or "",
                    )
                )
        findings += [
            # o campo Match traz o segredo e nunca é lido
            Finding("critical", "secret", "trivy", item["RuleID"], f"{target}:{item['StartLine']}", "", "segredo")
            for item in result.get("Secrets") or []
        ]
    return findings


def parse_semgrep(data: Any) -> list[Finding]:
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise GateError("não é um relatório do Semgrep")
    fatal = [error for error in data.get("errors", []) if error.get("level") == "error"]
    if fatal:
        raise GateError(f"o Semgrep terminou com {len(fatal)} erro(s) e a análise pode estar incompleta")
    if not data.get("paths", {}).get("scanned"):
        raise GateError("o Semgrep não analisou nenhum arquivo")
    return [
        Finding(
            SEMGREP_SEVERITY.get(str(item["extra"].get("severity")).upper(), "high"),
            "sast",
            "semgrep",
            item["check_id"],
            f"{item['path']}:{item['start']['line']}",
            "",
            item["extra"].get("message") or "",
        )
        for item in data["results"]
    ]


def parse_gitleaks(data: Any) -> list[Finding]:
    if not isinstance(data, list):
        raise GateError("não é um relatório do Gitleaks")
    return [
        # os campos Secret e Match trazem o segredo e nunca são lidos
        Finding("critical", "secret", "gitleaks", item["RuleID"], f"{item['File']}:{item['StartLine']}", "", "segredo")
        for item in data
    ]


def parse_zap(data: Any) -> list[Finding]:
    """Um achado por alerta e rota. A rota não leva a consulta, que muda a cada ataque."""
    if not isinstance(data, dict) or not isinstance(data.get("site"), list):
        raise GateError("não é um relatório do OWASP ZAP")
    if not data["site"]:
        raise GateError("o ZAP não atacou nenhum endereço")
    findings = set()
    for site in data["site"]:
        for alert in site.get("alerts") or []:
            code = str(alert.get("riskcode"))
            if code == "0":
                continue
            rule = str(alert.get("alertRef") or alert.get("pluginid") or "")
            if not rule:
                raise GateError("alerta do ZAP sem identificador")
            for instance in alert.get("instances") or [{}]:
                # só o caminho: sem esquema, endereço, consulta e fragmento
                path = re.sub(r"^[a-z][a-z0-9+.-]*://[^/?#]*|[?#].*$", "", str(instance.get("uri", ""))) or "/"
                component = f"{str(instance.get('method', '')).upper()} {path}".strip()
                title = str(alert.get("name") or alert.get("alert") or "")
                findings.add(Finding(ZAP_RISK.get(code, "high"), "dast", "zap", rule, component, "", title))
    return sorted(findings)


PARSERS = {"trivy": parse_trivy, "semgrep": parse_semgrep, "gitleaks": parse_gitleaks, "zap": parse_zap}


def load_findings(reports: Path, required: dict[str, str]) -> tuple[list[Finding], dict[str, str]]:
    """Lê só os relatórios exigidos pela política. Qualquer outro arquivo da pasta é ignorado."""
    findings: set[Finding] = set()
    hashes = {}
    for name, tool in sorted(required.items()):
        path = reports / name
        if Path(name).name != name or tool not in PARSERS:
            raise GateError(f"relatório mal definido na política: {name}")
        try:
            content = path.read_bytes()
            findings.update(PARSERS[tool](json.loads(content)))
        except FileNotFoundError:
            raise GateError(f"relatório obrigatório ausente: {name}") from None
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
            raise GateError(f"relatório inválido: {name} ({type(error).__name__})") from error
        except GateError as error:
            raise GateError(f"{name}: {error}") from error
        hashes[name] = hashlib.sha256(content).hexdigest()
    return sorted(findings, key=lambda item: (SEVERITIES.index(item.severity), item)), hashes


def load_exceptions(data: dict[str, Any], policy: dict[str, Any], today: date) -> list[GateException]:
    exceptions = []
    for raw in data.get("exception", []):
        name = str(raw.get("name", "sem nome"))
        try:
            item = GateException(**(raw | {"approved_by": tuple(raw["approved_by"])}))
        except (TypeError, KeyError) as error:
            raise GateError(f"exceção {name}: campo ausente ou desconhecido") from error
        validate_exception(item, policy, today)
        exceptions.append(item)
    repeated = [key for key, count in Counter(item.key for item in exceptions).items() if count > 1]
    if repeated:
        raise GateError(f"mais de uma exceção para o mesmo achado: {repeated[0]}")
    return exceptions


def validate_exception(item: GateException, policy: dict[str, Any], today: date) -> None:
    rules = policy["exceptions"]

    def require(condition: bool, message: str) -> None:
        if not condition:
            raise GateError(f"exceção {item.name}: {message}")

    texts = (item.name, item.tool, item.id, item.component, item.ticket, item.requested_by, item.justification)
    require(all(isinstance(text, str) and text.strip() for text in texts), "há campo vazio ou com tipo errado")
    require(not any(char in "".join(item.key) for char in "*?"), "não aceita curinga")
    require(item.kind in rules["max_days"], f"tipo desconhecido: {item.kind}")
    require(len(item.justification.strip()) >= rules["min_justification"], "a justificativa é curta demais")
    require(type(item.created_at) is date and type(item.expires_at) is date, "as datas precisam ser AAAA-MM-DD")
    require(item.created_at <= today, "a criação está no futuro")
    days = (item.expires_at - item.created_at).days
    limit = rules["max_days"][item.kind]
    require(0 < days <= limit, f"o prazo precisa ser de 1 a {limit} dias")
    people = {person.casefold() for person in item.approved_by}
    require(bool(people) and len(people) == len(item.approved_by), "falta aprovador ou há aprovador repetido")
    require(item.requested_by.casefold() not in people, "quem pede não pode aprovar")
    require(not any(NON_HUMAN.search(person) for person in item.approved_by), "agente, bot ou serviço não aprova")
    allowed = {person.casefold() for person in rules["approvers"]}
    require(people <= allowed, "há aprovador fora da lista da política")


def exception_error(finding: Finding, item: GateException, policy: dict[str, Any], today: date) -> str | None:
    """Diz por que a exceção não vale para este achado, ou ``None`` se ela vale."""
    rules = policy["exceptions"]
    if item.expires_at < today:
        return f"exceção {item.name} venceu em {item.expires_at} e precisa ser revalidada"
    if finding.category == "secret" and item.kind != "false-positive":
        return f"exceção {item.name}: risco de segredo exposto não pode ser aceito"
    if finding.severity == "critical":
        if len(item.approved_by) < rules["critical_approvers"]:
            return f"exceção {item.name}: achado crítico exige {rules['critical_approvers']} aprovadores"
        if (item.expires_at - item.created_at).days > rules["critical_max_days"]:
            return f"exceção {item.name}: achado crítico aceita no máximo {rules['critical_max_days']} dias"
    return None


def blocks(finding: Finding, policy: dict[str, Any]) -> bool:
    rule = policy["severity"][finding.severity]
    if finding.category == "secret":
        return True
    if rule == "block-if-fixable":
        # configuração e código próprio sempre podem ser corrigidos; dependência, só quando há versão corrigida
        return finding.category != "vulnerability" or bool(finding.fixed_version)
    return bool(rule == "block")


def validate_policy(policy: dict[str, Any]) -> None:
    try:
        levels = policy["severity"]
        rules = policy["exceptions"]
        valid = (
            set(levels) == set(SEVERITIES)
            and set(levels.values()) <= {"block", "block-if-fixable", "warn"}
            and levels["critical"] == "block"
            and levels["high"] != "warn"
            and policy["reports"].keys() == REQUIRED_TOOLS.keys()
            and all(tools <= set(policy["reports"][stage].values()) for stage, tools in REQUIRED_TOOLS.items())
            and set(rules["max_days"]) == {"false-positive", "risk-accepted"}
            and rules["critical_approvers"] >= 2
            and len(rules["approvers"]) >= rules["critical_approvers"]
            and rules["min_justification"] >= 1
            and rules["critical_max_days"] >= 1
        )
    except (KeyError, TypeError, AttributeError) as error:
        raise GateError("política incompleta") from error
    if not valid:
        raise GateError("a política enfraquece uma regra mínima ou tem valor inválido")


def evaluate(
    findings: list[Finding], exceptions: list[GateException], policy: dict[str, Any], today: date
) -> dict[str, Any]:
    by_key = {item.key: item for item in exceptions}
    blocked, exempted, warnings = [], [], []
    used = set()
    for finding in findings:
        entry = asdict(finding)
        if not blocks(finding, policy):
            warnings.append(entry)
            continue
        item = by_key.get(finding.key)
        reason = exception_error(finding, item, policy, today) if item else None
        if item:
            used.add(item.name)
        if item and reason is None:
            exempted.append(entry | {"exception": item.name, "expires_at": item.expires_at.isoformat()})
        else:
            blocked.append(entry | {"reason": reason or "sem exceção válida"})
    return {
        "decision": "blocked" if blocked else "approved",
        "counts": {level: sum(finding.severity == level for finding in findings) for level in SEVERITIES},
        "blocked": blocked,
        "exempted": exempted,
        "warnings": warnings,
        # exceção sem uso deve sair do arquivo, para não valer para um achado futuro
        "unused_exceptions": sorted(item.name for item in exceptions if item.name not in used),
    }


def markdown(result: dict[str, Any]) -> str:
    titles = {"approved": "Aprovado", "blocked": "Bloqueado", "error": "Bloqueado por erro"}
    lines = [f"## Gate de segurança ({result['stage']}): {titles[result['decision']]}", ""]
    if result["decision"] == "error":
        return "\n".join([*lines, f"- Erro: {safe(result['error'])}", ""])
    lines.append("- Achados: " + ", ".join(f"{level} {count}" for level, count in result["counts"].items()))
    lines.append(f"- Bloqueados: {len(result['blocked'])}")
    lines.append(f"- Com exceção válida: {len(result['exempted'])}")
    lines.append(f"- Avisos: {len(result['warnings'])}")
    for title, key, extra in (("Bloqueios", "blocked", "reason"), ("Exceções usadas", "exempted", "exception")):
        if result[key]:
            lines += ["", f"### {title}", ""]
            for item in result[key][:50]:
                fix = f", corrigido em {safe(item['fixed_version'])}" if item["fixed_version"] else ""
                finding = f"{safe(item['id'])} em {safe(item['component'])}"
                lines.append(f"- **{item['severity']}** {finding}{fix}: {safe(item[extra])}")
    if result["unused_exceptions"]:
        lines += ["", "### Exceções sem uso, para remover", ""]
        lines += [f"- {safe(name)}" for name in result["unused_exceptions"]]
    return "\n".join([*lines, ""])


def safe(text: str) -> str:
    """Relatório é dado não confiável: não pode criar link, HTML, menção nem linha nova no resumo."""
    # o ponto médio impede que "www." e "https://" virem link automático
    # o @ só fica entre nome e versão (lib@1.0), onde o GitHub não o interpreta como menção
    cleaned = re.sub(r"[^\w .,:;/+=()@-]|(?<!\w)@|@(?!\d)", "_", text[:200])
    return cleaned.replace("://", ":/ /").replace("www.", "www·")


def run(args: argparse.Namespace) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": args.commit,
        "stage": args.stage,
        "decided_by": "security/gate/gate.py",
    }
    try:
        policy_bytes = args.policy.read_bytes()
        exceptions_bytes = args.exceptions.read_bytes()
        policy = tomllib.loads(policy_bytes.decode())
        validate_policy(policy)
        exceptions = load_exceptions(tomllib.loads(exceptions_bytes.decode()), policy, args.today)
        findings, hashes = load_findings(args.reports, policy["reports"][args.stage])
    except (GateError, OSError, ValueError) as error:
        return metadata | {"decision": "error", "error": str(error)}
    return metadata | {
        "policy_sha256": hashlib.sha256(policy_bytes).hexdigest(),
        "exceptions_sha256": hashlib.sha256(exceptions_bytes).hexdigest(),
        "reports_sha256": hashes,
        **evaluate(findings, exceptions, policy, args.today),
    }


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", type=Path, required=True, help="pasta com os relatórios dos scanners")
    parser.add_argument("--policy", type=Path, default=root / "policies" / "gate.toml")
    parser.add_argument("--exceptions", type=Path, default=root / "policies" / "exceptions.toml")
    parser.add_argument("--stage", choices=sorted(REQUIRED_TOOLS), required=True)
    parser.add_argument("--output", type=Path, required=True, help="decisão em JSON")
    parser.add_argument("--summary", type=Path, help="arquivo que recebe o resumo em Markdown")
    parser.add_argument("--commit", default="local")
    parser.set_defaults(today=datetime.now(UTC).date())
    args = parser.parse_args(argv)

    result = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = markdown(result)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as file:
            file.write(summary)
    sys.stdout.write(summary)
    return {"approved": 0, "blocked": 1, "error": 2}[result["decision"]]


if __name__ == "__main__":
    sys.exit(main())
