#!/usr/bin/env python3
"""Explica no GitHub a origem de cada resultado: ferramenta, o que foi analisado, onde está o problema e a regra usada.

Não decide nada. Lê os relatórios e a decisão já tomada pelo gate e prepara um check por ferramenta e o comentário do
PR. Se faltar algo, ou se a decisão não combinar com o relatório ou com o resultado da etapa, o check reprova.

Registros e relatórios são dados não confiáveis: podem conter texto escrito por quem abriu o PR.
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import gate
from gate import safe

ROOT = Path(__file__).resolve().parents[2]
MARKER = "<!-- resumo-do-ci -->"
SOURCE_JOB = "Código: varreduras e gate"
IMAGE_JOB = "Imagem {}: varredura e gate"
DAST_JOB = "Ataque simulado: ZAP e gate"
TESTS_CHECK = "8. Testes e validações"
MAX_ROWS = 20
RESULTS = {"success": "Aprovado", "failure": "Reprovado", "cancelled": "Cancelado", "skipped": "Não executado"}
SEVERITIES = {"critical": ("crítica", "críticas"), "high": ("alta", "altas"), "medium": ("média", "médias"),
              "low": ("baixa", "baixas")}  # fmt: skip


@dataclass(frozen=True)
class Scan:
    name: str
    report: str
    tool: str
    label: str
    purpose: str
    image: str = ""
    dast: bool = False

    @property
    def stage(self) -> str:
        return "dast" if self.dast else "image" if self.image else "source"

    @property
    def job(self) -> str:
        if self.dast:
            return DAST_JOB
        return IMAGE_JOB.format(self.image) if self.image else SOURCE_JOB

    @property
    def artifact(self) -> str:
        if self.dast:
            return "security-dast"
        return f"security-image-{self.image}" if self.image else "security-source"


SCANS = (
    Scan("1. Segredos (Gitleaks)", "gitleaks.json", "gitleaks", "Gitleaks", "Senhas, tokens e chaves no código"),
    Scan("2. Código-fonte (Semgrep)", "semgrep.json", "semgrep", "Semgrep", "Erros de segurança no código"),
    Scan("3. Dependências (Trivy)", "trivy-dependencies.json", "trivy", "Trivy", "Falhas conhecidas nas bibliotecas"),
    Scan("4. Configuração (Trivy)", "trivy-config.json", "trivy", "Trivy", "Docker, Kubernetes e Terraform inseguros"),
    Scan("5. Imagem da API (Trivy)", "trivy-image.json", "trivy", "Trivy", "Falhas e segredos na imagem da API",
         "payments-api"),
    Scan("6. Imagem dos agentes de IA (Trivy)", "trivy-image.json", "trivy", "Trivy",
         "Falhas e segredos na imagem dos agentes de IA", "ai-security-intelligence"),
    Scan("7. Ataque simulado (ZAP)", "zap.json", "zap", "OWASP ZAP",
         "Ataques à API em execução, com banco e autenticação reais", dast=True),
)  # fmt: skip

# nome do job em verify.yml: ferramenta e o que ela confere
TESTS = {
    "API Java: testes": ("Maven e JUnit", "Regras, segurança e acesso a um PostgreSQL real"),
    "Agentes de IA: testes": ("pytest, mypy e Ruff", "Limites dos agentes e do serviço"),
    "Gate: testes": ("pytest e Ruff", "Tentativas de burlar o gate e de enganar os checks"),
    "Kyverno: políticas": ("Kyverno CLI e pytest", "Cada regra com uma violação por vez"),
    "Kubernetes e Argo CD: formato": ("kubeconform", "Formato dos manifests"),
    "Alertas e painéis": ("promtool, amtool e unittest", "Cada alerta dispara e fica quieto quando deve"),
    "Terraform da AWS: testes": ("Terraform", "Módulos com AWS simulada, sem criar recursos"),
    "Workflows: segurança": ("actionlint e regras do projeto", "Actions fixadas e permissões mínimas"),
}


@dataclass(frozen=True)
class Place:
    """Onde está o problema. Só há arquivo e linhas quando existem no repositório."""

    text: str
    path: str = ""
    start: int = 0
    end: int = 0


@dataclass(frozen=True)
class Report:
    """Relatório de uma ferramenta, lido do mesmo jeito que o gate lê."""

    findings: list[gate.Finding]
    places: dict[str, Place]
    analyzed: str
    version: str
    digest: str


@dataclass
class Check:
    name: str
    tool: str
    purpose: str
    conclusion: str
    title: str
    summary: str = ""
    version: str = ""
    analyzed: str = ""
    warnings: str = ""
    unfixed: bool = False
    annotations: list[dict[str, Any]] = field(default_factory=list)
    blocked: list[tuple[dict[str, Any], str]] = field(default_factory=list)


# erros possíveis ao ler um relatório inválido
UNREADABLE = (gate.GateError, OSError, ValueError, KeyError, TypeError, AttributeError)
UNFIXED = "As altas são de pacotes sem correção disponível. Quando houver uma, elas passam a bloquear."


def plural(count: int, singular: str, many: str) -> str:
    return f"{count} {singular if count == 1 else many}"


def by_severity(levels: list[str], separator: str = ", ") -> str:
    counts = Counter(levels)
    return separator.join(plural(counts[level], *SEVERITIES[level]) for level in gate.SEVERITIES if counts[level])


def cell(text: object, size: int = 160) -> str:
    return safe(str(text)[:size]).replace("|", "/")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def tool_version(tool: str, data: Any) -> str:
    if tool == "semgrep":
        return str(data.get("version", ""))
    if tool == "zap":
        return str(data.get("@version", ""))
    lock = (ROOT / "scripts" / "tools.lock").read_text(encoding="utf-8")
    found = re.search(rf"^{tool}\|([^|]+)\|", lock, flags=re.M)
    return found[1] if found else ""


def latest(artifacts: Path, prefix: str) -> Path | None:
    """Pasta da tentativa mais recente: ao repetir só os jobs com falha, as outras continuam valendo."""
    found = {}
    for path in artifacts.glob(f"{prefix}-*"):
        attempt = path.name.removeprefix(f"{prefix}-")
        if path.is_dir() and attempt.isdecimal():
            found[int(attempt)] = path
    return found[max(found)] if found else None


def rule(item: dict[str, Any]) -> str:
    """Regra de security/policies/gate.toml que bloqueia o achado. Vazio quando ele só gera aviso."""
    if item["category"] == "secret":
        return "Segredo sempre bloqueia"
    if item["severity"] == "critical":
        return "Falha crítica sempre bloqueia, salvo exceção válida"
    if item["severity"] == "high" and item["category"] == "dast":
        return "Falha alta encontrada no ataque sempre bloqueia"
    if item["severity"] == "high" and item["category"] != "vulnerability":
        return "Falha alta em código ou configuração sempre bloqueia"
    if item["severity"] == "high" and item["fixed_version"]:
        return "Falha alta com correção disponível bloqueia"
    return ""


# ---------- origem ----------


def repository_place(path: str, start: Any, end: Any, suffix: str = "") -> Place:
    """Só aponta para um arquivo que existe no repositório. O caminho vem do relatório, que não é confiável."""
    known = re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", path) and ".." not in path.split("/") and (ROOT / path).is_file()
    valid = isinstance(start, int) and isinstance(end, int) and 0 < start <= end
    if not known or not valid:
        return Place(cell(path) + suffix)
    lines = f"linha {start}" if start == end else f"linhas {start} a {end}"
    return Place(f"{path}, {lines}{suffix}", path, start, end)


def places(scan: Scan, data: Any) -> dict[str, Place]:
    """Onde cada biblioteca está, segundo o Trivy."""
    found: dict[str, Place] = {}
    if scan.tool != "trivy":
        return found
    for result in data.get("Results") or []:
        target = str(result.get("Target"))
        for item in result.get("Vulnerabilities") or []:
            component = f"{item['PkgName']}@{item['InstalledVersion']}"
            if scan.image:
                found.setdefault(component, Place(f"{cell(item.get('PkgPath') or target)}, dentro da imagem"))
            else:
                found.setdefault(component, Place(cell(target)))
        for package in (result.get("Packages") or []) if not scan.image else []:
            component = f"{package.get('Name')}@{package.get('Version')}"
            spot = (package.get("Locations") or [{}])[0]
            direct = package.get("Relationship") in (None, "direct")
            suffix = "" if direct else " (trazida por outra biblioteca)"
            if component in found:
                found[component] = repository_place(target, spot.get("StartLine"), spot.get("EndLine"), suffix)
    return found


def place_of(item: dict[str, Any], known: dict[str, Place]) -> Place:
    component = str(item["component"])
    if component in known:
        return known[component]
    spot = re.fullmatch(r"(.+):(\d+)", component)
    if spot and item["category"] in ("sast", "secret"):
        return repository_place(spot[1], int(spot[2]), int(spot[2]))
    return Place(cell(component))


def scope(scan: Scan, data: Any) -> str:
    if scan.tool == "gitleaks":
        return "Todo o histórico do Git"
    if scan.tool == "semgrep":
        return plural(len(data["paths"]["scanned"]), "arquivo", "arquivos")
    if scan.tool == "zap":
        # sem o esquema, o endereço não vira link nem é quebrado pelo safe()
        sites = ", ".join(cell(re.sub(r"^https?://", "", str(site.get("@name"))), 60) for site in data["site"][:3])
        return f"API em execução ({sites}), rotas de security/dast/openapi.yaml"
    results = data.get("Results") or []
    if scan.image:
        system = (data.get("Metadata") or {}).get("OS") or {}
        packages = sum(len(item.get("Packages") or []) for item in results)
        base = " ".join(str(system[key]) for key in ("Family", "Name") if system.get(key))
        detail = f", base {cell(base)}" if base else ""
        return f"Imagem construída nesta execução{detail}" + (f", {packages} pacotes" if packages else "")
    if scan.report == "trivy-config.json":
        return plural(len(results), "arquivo", "arquivos")
    listed = [
        f"{cell(item.get('Target'))} ({plural(len(item['Packages']), 'pacote', 'pacotes')})"
        for item in results
        if item.get("Packages")
    ]
    return ", ".join(listed[:5]) or "nenhum arquivo de dependências"


def load(scan: Scan, folder: Path) -> Report:
    """Lança um dos erros de UNREADABLE se o relatório faltar ou for inválido."""
    raw = (folder / scan.report).read_bytes()
    findings, _ = gate.load_findings(folder, {scan.report: scan.tool})
    data = json.loads(raw)
    version = cell(tool_version(scan.tool, data))
    return Report(findings, places(scan, data), scope(scan, data), version, hashlib.sha256(raw).hexdigest())


# ---------- um check por ferramenta ----------


def table(rows: list[tuple[str, str]]) -> list[str]:
    return ["| Origem | Informação |", "|---|---|", *(f"| {name} | {value} |" for name, value in rows)]


def no_result(scan: Scan, title: str, explanation: str) -> Check:
    rows = [("Ferramenta", scan.label), ("O que procura", scan.purpose), ("Etapa do CI", scan.job)]
    steps = "Abra essa etapa na execução completa. Se for uma falha de rede, execute de novo os jobs com falha."
    lines = [*table(rows), "", "### O que aconteceu", "", explanation, "", "### O que fazer", "", steps]
    return Check(scan.name, scan.label, scan.purpose, "failure", title, "\n".join(lines))


def blocked_rows(items: list[tuple[dict[str, Any], str]], label: str = "") -> list[str]:
    head = "| Gravidade | Problema | Onde está | Regra que bloqueou | Versão corrigida |"
    lines = [f"| Encontrado por {head}" if label else head, "|---" * (6 if label else 5) + "|"]
    for item, where in items[:MAX_ROWS]:
        severity = SEVERITIES[item["severity"]][0].capitalize()
        subject = cell(item["id"])
        if item["category"] == "vulnerability":
            subject += f" em {cell(item['component'])}"
        if item["category"] == "dast":
            subject = f"{cell(item['title'], 80)} ({subject}) em {cell(item['component'])}"
        reason = rule(item)
        if item["reason"] != "sem exceção válida":
            reason += f" ({cell(item['reason'])})"
        prefix = f"| {cell(item['check'])} " if label else ""
        fixed = cell(item["fixed_version"]) or "Não se aplica"
        lines.append(f"{prefix}| {severity} | {subject} | {where} | {reason} | {fixed} |")
    if len(items) > MAX_ROWS:
        lines += ["", f"E mais {len(items) - MAX_ROWS}. A lista completa está no artefato."]
    return lines


def advice(items: list[dict[str, Any]]) -> list[str]:
    categories = {item["category"] for item in items}
    steps = []
    if "secret" in categories:
        steps.append("Troque o segredo antes de removê-lo: apagar do código não invalida uma cópia.")
    if "vulnerability" in categories:
        steps.append("Remova a biblioteca, se não for usada, ou use uma versão que corrija todas as falhas da lista.")
    if categories & {"sast", "misconfiguration"}:
        steps.append("Corrija o código ou a configuração no arquivo indicado.")
    if "dast" in categories:
        steps.append("Corrija a resposta da API na rota indicada e repita o ataque com security/scripts/dast.sh.")
    steps.append("Envie um novo commit. O CI roda de novo automaticamente.")
    return [f"{number}. {step}" for number, step in enumerate(steps, start=1)]


def check_scan(scan: Scan, artifacts: Path, jobs: dict[str, str | None], args: argparse.Namespace) -> Check:
    return evaluate(scan, latest(artifacts, scan.artifact), args, jobs.get(scan.job))


def evaluate(
    scan: Scan, folder: Path | None, args: argparse.Namespace, outcome: str | None, *, running: bool = False
) -> Check:
    """Explica uma decisão já tomada. Com ``running``, a etapa ainda não terminou e não tem resultado para comparar."""
    ended = "Em andamento" if running else RESULTS.get(str(outcome), "Sem resultado")
    if folder is None or not (folder / scan.report).is_file():
        text = f'A etapa "{scan.job}" terminou como "{ended}" e não gerou este relatório. Sem ele, o CI reprova.'
        return no_result(scan, "Sem resultado: relatório não gerado", text)
    try:
        report = load(scan, folder)
    except UNREADABLE as error:
        return no_result(scan, "Sem resultado: relatório inválido", safe(str(error)))
    stage = scan.stage
    decision = read_json(folder / f"gate-{stage}.json")
    if not isinstance(decision, dict) or decision.get("decision") not in ("approved", "blocked"):
        detail = decision.get("error") if isinstance(decision, dict) else None
        text = f"O gate não conseguiu decidir: {safe(str(detail or 'decisão ausente'))}. Na dúvida, o CI reprova."
        return no_result(scan, "Sem decisão do gate", text)
    if decision.get("reports_sha256", {}).get(scan.report) != report.digest:
        text = "O hash deste relatório é diferente do que o gate registrou ao decidir."
        return no_result(scan, "Sem resultado: o relatório mudou depois da decisão", text)
    if not running and outcome != ("success" if decision["decision"] == "approved" else "failure"):
        text = f'O gate decidiu "{decision["decision"]}", mas a etapa "{scan.job}" terminou como "{ended}".'
        return no_result(scan, "Sem resultado: a etapa e o gate não concordam", text)

    keys = {finding.key for finding in report.findings}

    def mine(group: str) -> list[dict[str, Any]]:
        return [item for item in decision[group] if (item["tool"], item["id"], item["component"]) in keys]

    blocked, warnings = mine("blocked"), mine("warnings")
    check = Check(scan.name, scan.label, scan.purpose, "failure" if blocked else "success", "")
    check.version, check.analyzed = report.version, report.analyzed
    check.warnings = by_severity([item["severity"] for item in warnings])
    check.unfixed = any(item["severity"] == "high" for item in warnings)
    if blocked:
        check.title = "Bloqueado: " + by_severity([item["severity"] for item in blocked], " e ")
    elif warnings:
        check.title = f"Aprovado: {plural(len(warnings), 'aviso', 'avisos')}, nenhum bloqueio"
    else:
        check.title = "Aprovado: nenhum problema encontrado"
    for item in blocked:
        add_block(check, item, place_of(item, report.places), args)

    rows = [
        ("Ferramenta", f"{scan.label} {report.version}"),
        ("O que procura", scan.purpose),
        ("O que analisou", report.analyzed),
        ("Etapa do CI", scan.job),
        ("Quem decidiu", f"[gate.py]({link(args, 'security/gate/gate.py')}), "
                         f"com as regras de [gate.toml]({link(args, 'security/policies/gate.toml')})"),
        ("Artefato", f"{folder.name}, arquivo {scan.report} (SHA-256 {report.digest[:12]})"),
    ]  # fmt: skip
    lines = table(rows)
    if blocked:
        lines += ["", "### Por que bloqueou", "", *blocked_rows(check.blocked)]
        lines += ["", "### Como corrigir", "", *advice(blocked)]
    if warnings:
        lines += ["", "### Avisos que não bloqueiam", "", f"Por gravidade: {check.warnings}."]
        if check.unfixed:
            lines.append(UNFIXED)
    exempted = len(mine("exempted"))
    if exempted:
        lines += ["", f"Com exceção válida, aprovada e com prazo: {exempted}."]
    check.summary = "\n".join(lines)
    return check


def add_block(check: Check, item: dict[str, Any], spot: Place, args: argparse.Namespace) -> None:
    """Guarda o bloqueio e, se o arquivo existir no repositório, marca a linha."""
    where = spot.text
    if spot.path:
        where = f"[{spot.text}]({link(args, spot.path)}#L{spot.start}-L{spot.end})"
    check.blocked.append((item | {"check": check.name, "place": spot.text}, where))
    if spot.path and len(check.annotations) < 50:
        fix = f" Versão corrigida: {safe(item['fixed_version'])}." if item["fixed_version"] else ""
        check.annotations.append({
            "path": spot.path, "start_line": spot.start, "end_line": spot.end, "annotation_level": "failure",
            "title": f"{check.tool}: {safe(item['id'])} ({SEVERITIES[item['severity']][0]})",
            "message": f"{safe(item['component'])}. Regra: {rule(item)}.{fix}",
        })  # fmt: skip


def link(args: argparse.Namespace, path: str) -> str:
    return f"{args.repository}/blob/{args.sha}/{path}"


def check_tests(artifacts: Path, jobs: dict[str, str | None]) -> Check:
    details: dict[str, str] = {}
    # em ordem, para a tentativa mais recente ficar por último
    paths = sorted(artifacts.glob("resumo-*/*.json"), key=lambda path: (len(path.parent.name), path.parent.name))
    for path in paths:
        data = read_json(path)
        if isinstance(data, dict) and isinstance(data.get("details"), list):
            details[str(data.get("title"))] = "; ".join(map(str, data["details"]))
    passed = sum(jobs.get(title) == "success" for title in TESTS)
    conclusion = "success" if passed == len(TESTS) else "failure"
    status = "Aprovado" if passed == len(TESTS) else "Reprovado"
    lines = ["| Verificação | Ferramenta | O que confere | Resultado | Detalhes |", "|---|---|---|---|---|"]
    for title, (tool, purpose) in sorted(TESTS.items(), key=lambda item: jobs.get(item[0]) == "success"):
        result = RESULTS.get(str(jobs.get(title)), "Sem resultado")
        lines.append(f"| {title} | {tool} | {purpose} | {result} | {cell(details.get(title, 'Sem detalhes'))} |")
    title = f"{status}: {passed} de {len(TESTS)} verificações passaram"
    return Check(TESTS_CHECK, "Várias", "Testes e formato dos arquivos", conclusion, title, "\n".join(lines))


# ---------- comentário no PR ----------


def comment(checks: list[Check], args: argparse.Namespace) -> str:
    approved = all(check.conclusion == "success" for check in checks)
    lines = [MARKER, f"## {'CI aprovado' if approved else 'CI reprovado'}", ""]
    if approved:
        lines.append("Nenhum bloqueio foi encontrado.")
    else:
        lines.append("Este PR não pode ser integrado. Abra o check de mesmo número para ver a origem do resultado.")
    lines += ["", "| Check | Ferramenta | O que procura | Resultado |", "|---|---|---|---|"]
    ordered = sorted(checks, key=lambda check: check.conclusion == "success")
    lines += [f"| {check.name} | {check.tool} | {check.purpose} | {check.title} |" for check in ordered]
    blocked = [entry for check in checks for entry in check.blocked]
    if blocked:
        lines += ["", "### Por que foi bloqueado", "", *blocked_rows(blocked, label="check")]
        lines += ["", "### Como corrigir", "", *advice([item for item, _ in blocked])]
    lines += [
        "", "### Quem decide", "",
        "As ferramentas só encontram os problemas. Quem aprova ou bloqueia é o "
        f"[gate.py]({link(args, 'security/gate/gate.py')}), com as regras fixas de "
        f"[gate.toml]({link(args, 'security/policies/gate.toml')}). A IA só comenta e não participa da decisão. "
        'A proteção da `main` exige o check "Resultado final".',
        "", f"[Ver a execução completa]({args.url})", "",
    ]  # fmt: skip
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=Path, required=True, help="jobs da execução, em JSON")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--repository", required=True, help="endereço do repositório")
    parser.add_argument("--sha", required=True, help="commit analisado")
    parser.add_argument("--url", required=True, help="endereço da execução")
    parser.add_argument("--checks", type=Path, required=True, help="saída com os checks")
    parser.add_argument("--results", type=Path, required=True, help="saída com uma linha por check")
    parser.add_argument("--output", type=Path, required=True, help="saída com o comentário")
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()

    listed = read_json(args.jobs)
    jobs = {}
    for item in listed if isinstance(listed, list) else []:
        if isinstance(item, dict):
            # em workflow reutilizável, o nome vem como "quem chamou / job"
            jobs[str(item.get("name", "")).rsplit(" / ", maxsplit=1)[-1]] = item.get("conclusion")

    checks = [check_scan(scan, args.artifacts, jobs, args) for scan in SCANS]
    checks.append(check_tests(args.artifacts, jobs))
    for check in checks:
        check.summary += f"\n\n[Ver a execução completa]({args.url})\n"
    fields = ("name", "conclusion", "title", "summary", "annotations")
    payload = [{key: getattr(check, key) for key in fields} for check in checks]
    args.checks.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    # só textos fixos e números: nada aqui vem dos relatórios
    args.results.write_text("".join(f"{check.name}: {check.title}\n" for check in checks), encoding="utf-8")
    text = comment(checks, args)
    args.output.write_text(text, encoding="utf-8")
    with args.summary.open("a", encoding="utf-8") as file:
        file.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
