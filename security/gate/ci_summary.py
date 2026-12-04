#!/usr/bin/env python3
"""Explica o resultado no registro de cada job. Só informa: quem aprova ou reprova são os jobs e o gate.

Uso: ci_summary.py scan    mostra o que uma ferramenta analisou e encontrou
     ci_summary.py titles  gera o resultado de cada ferramenta, usado no nome das etapas
     ci_summary.py gate    explica o resultado de uma ferramenta, com a regra e a correção
     ci_summary.py job     resume os testes a partir do registro deles

Registros e relatórios são dados não confiáveis: podem conter texto escrito por quem abriu o PR.
"""

import argparse
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

from ci_checks import (
    RESULTS,
    SCANS,
    SEVERITIES,
    TESTS,
    UNFIXED,
    UNREADABLE,
    Check,
    by_severity,
    evaluate,
    load,
    place_of,
    plural,
    rule,
)

from gate import safe

MAX_LISTED = 20
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# o total do Maven não traz o tempo; as linhas de cada classe trazem e não podem ser somadas de novo
MAVEN = re.compile(r"Tests run: (\d+), Failures: (\d+), Errors: (\d+), Skipped: (\d+)\s*$", re.M)
TERRAFORM = re.compile(r"^(?:Success|Failure)! (\d+) passed, (\d+) failed", re.M)
PYTEST = re.compile(r"^(?:(\d+) failed, )?(\d+) passed\b.* in [\d.]+s", re.M)
KUBECONFORM = re.compile(r"Valid: (\d+), Invalid: (\d+), Errors: (\d+)")


def annotation(level: str, title: str, message: str) -> str:
    """Comando que mostra um aviso na página da verificação. O texto não pode criar outro comando."""

    def escape(text: str) -> str:
        return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")

    heading = escape(title).replace(":", "%3A").replace(",", "%2C")
    return f"::{level} title={heading}::{escape(message)}"


def field(name: str, value: str) -> str:
    """Uma linha do registro. O texto fixo no começo impede que um valor vire um comando do GitHub."""
    return f"{name + ':':<16}{value}"


# ---------- resumo de um job ----------


def facts(log: str) -> list[str]:
    """Números que aparecem no registro. Nada é estimado."""
    passed = failed = 0
    for run, failures, errors, skipped in (map(int, found) for found in MAVEN.findall(log)):
        passed += run - failures - errors - skipped
        failed += failures + errors
    for ok, bad in TERRAFORM.findall(log):
        passed, failed = passed + int(ok), failed + int(bad)
    for bad, ok in PYTEST.findall(log):
        passed, failed = passed + int(ok), failed + int(bad or 0)
    details = []
    if passed or failed:
        text = plural(passed, "teste aprovado", "testes aprovados")
        details.append(f"{text}, {plural(failed, 'reprovado', 'reprovados')}" if failed else text)
    valid, problems = 0, 0
    for ok, invalid, errors in (map(int, found) for found in KUBECONFORM.findall(log)):
        valid, problems = valid + ok, problems + invalid + errors
    if valid or problems:
        text = plural(valid, "recurso válido", "recursos válidos")
        details.append(f"{text}, {plural(problems, 'com problema', 'com problemas')}" if problems else text)
    return details


def job(args: argparse.Namespace) -> int:
    try:
        log = ANSI.sub("", args.log.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        log = ""
    success = args.outcome == "success"
    details = facts(log)
    if not details:
        if not log:
            details = ["Sem detalhes: o registro não foi encontrado"]
        else:
            details = ["Concluído sem erros" if success else "Falhou: veja as últimas linhas no resumo"]
    result = RESULTS.get(args.outcome, "Sem resultado")
    tool, purpose = TESTS.get(args.title, ("", ""))
    origin = [("Ferramenta", tool), ("O que confere", purpose)] if tool else []
    lines = [f"## {safe(args.title)}: {result}", "", *(f"- {name}: {value}" for name, value in origin)]
    lines += [f"- {safe(item)}" for item in details]
    if not success and log:
        # sem crase, o texto do registro não consegue fechar o bloco de código
        tail = "\n".join(line[:300] for line in log.replace("`", "'").splitlines()[-20:])
        lines += ["", "### Últimas linhas", "", "```text", tail, "```"]
    append(args.summary, "\n".join([*lines, ""]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data = {"title": args.title, "details": details}
    args.output.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    shown = [field("Verificação", safe(args.title)), *(field(name, value) for name, value in origin)]
    shown.append(field("Comando", f"scripts/verify.sh {safe(args.output.stem)}"))
    shown += [field("Resultado", result), *(field("Detalhes", safe(item)) for item in details)]
    message = "; ".join(details) + (f". Ferramenta: {tool}. Confere: {purpose}." if tool else "")
    show([*shown, annotation("notice" if success else "error", args.title, message)])
    append(args.result, f"result={result.lower()} ({safe('; '.join(details))})\n")
    return 0


# ---------- varreduras e decisão do gate ----------


def show(lines: list[str]) -> None:
    sys.stdout.writelines(f"{line}\n" for line in lines)


def subject(item: dict[str, str]) -> str:
    name = safe(item["id"])
    if item["category"] == "dast":
        return f"{safe(item['title'])} ({name}) em {safe(item['component'])}"
    return f"{name} em {safe(item['component'])}" if item["category"] == "vulnerability" else name


def scan(args: argparse.Namespace) -> int:
    """O que a ferramenta analisou e encontrou, antes da decisão do gate."""
    chosen = SCANS[args.check - 1]
    lines = [field("Ferramenta", chosen.label), field("O que procura", chosen.purpose)]
    try:
        report = load(chosen, args.reports)
    except UNREADABLE as error:
        show([*lines, field("Sem resultado", safe(str(error))), "Sem um relatório válido, o CI reprova."])
        return 0
    lines[0] = field("Ferramenta", f"{chosen.label} {report.version}")
    found = by_severity([finding.severity for finding in report.findings])
    lines += [field("O que analisou", report.analyzed), field("Relatório", chosen.report)]
    lines.append(field("Encontrou", found or "Nenhum problema"))
    listed = [asdict(finding) for finding in report.findings if finding.severity in ("critical", "high")]
    for item in listed[:MAX_LISTED]:
        lines.append(f"- {SEVERITIES[item['severity']][0]}: {subject(item)}")
        lines.append(f"    onde:     {place_of(item, report.places).text}")
        if item["category"] == "vulnerability":
            lines.append(f"    correção: {safe(item['fixed_version']) or 'ainda não disponível'}")
    if len(listed) > MAX_LISTED:
        lines.append(f"- e mais {len(listed) - MAX_LISTED}, na lista completa do relatório")
    show([*lines, "", "Esta etapa só procura problemas. Quem aprova ou bloqueia é o gate.py, na etapa da decisão."])
    return 0


def decided(number: int, reports: Path) -> Check:
    """Lê a decisão depois de tomada: o gate não lê o ambiente e não depende deste programa."""
    links = argparse.Namespace(repository="", sha="")
    return evaluate(SCANS[number - 1], reports, links, None, running=True)


def titles(args: argparse.Namespace) -> int:
    """Uma saída por check, usada no nome das etapas. Os títulos só têm textos fixos e números."""
    show([f"check{number}={decided(number, args.reports).title}" for number in args.checks])
    return 0


def gate(args: argparse.Namespace) -> int:
    """Explica o resultado de uma ferramenta. Reprova se ela não foi aprovada, mas nunca desfaz a decisão do gate."""
    check = decided(args.check, args.reports)
    success = check.conclusion == "success"
    tool = f"{check.tool} {check.version}".strip()
    lines = [field("Resultado", check.title), field("Check", check.name), field("Ferramenta", tool)]
    lines.append(field("O que procura", check.purpose))
    if check.analyzed:
        lines.append(field("O que analisou", check.analyzed))
    lines += [field("Quem decide", "security/gate/gate.py"), field("Regras", "security/policies/gate.toml")]
    if check.blocked:
        lines += ["", "Por que bloqueou:"]
    for item, _ in check.blocked[:MAX_LISTED]:
        lines += [
            f"- {SEVERITIES[item['severity']][0]}: {subject(item)}",
            f"    onde:     {item['place']}",
            f"    regra:    {rule(item)}",
            f"    correção: {safe(item['fixed_version']) or 'corrija o arquivo indicado'}",
        ]
    if len(check.blocked) > MAX_LISTED:
        lines.append(f"- e mais {plural(len(check.blocked) - MAX_LISTED, 'bloqueio', 'bloqueios')}")
    reason = ""
    if check.warnings:
        reason = f"Avisos que não bloqueiam: {check.warnings}." + (f" {UNFIXED}" if check.unfixed else "")
        lines += ["", reason]
    if check.blocked:
        first = check.blocked[0][0]
        reason = f"Exemplo: {subject(first)}, em {first['place']}. Regra: {rule(first)}."
    origin = f"{tool} analisou: {check.analyzed}." if check.analyzed else f"Ferramenta: {tool}."
    message = f"{check.title}. {origin} {reason}".rstrip()
    show([*lines, "", annotation("notice" if success else "error", check.name, message)])
    return 0 if success else 1


def append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as file:
        file.write(text)


def main() -> int:
    numbers = range(1, len(SCANS) + 1)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    tests = commands.add_parser("job")
    tests.add_argument("--title", required=True)
    tests.add_argument("--log", type=Path, required=True)
    tests.add_argument("--outcome", required=True)
    tests.add_argument("--output", type=Path, required=True)
    tests.add_argument("--summary", type=Path, required=True)
    tests.add_argument("--result", type=Path, required=True, help="saída da etapa, usada no nome da próxima")
    tests.set_defaults(run=job)
    for name, run in (("scan", scan), ("gate", gate)):
        single = commands.add_parser(name)
        single.add_argument("--check", type=int, choices=numbers, required=True)
        single.add_argument("--reports", type=Path, required=True)
        single.set_defaults(run=run)
    several = commands.add_parser("titles")
    several.add_argument("--checks", type=int, choices=numbers, nargs="+", required=True)
    several.add_argument("--reports", type=Path, required=True)
    several.set_defaults(run=titles)
    args = parser.parse_args()
    return int(args.run(args))


if __name__ == "__main__":
    sys.exit(main())
