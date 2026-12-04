#!/usr/bin/env python3
"""Confere se o relatório do Trivy tem todas as dependências Java que o Maven resolveu.

Sem acesso ao repositório de bibliotecas, o Trivy pode terminar sem erro e com uma lista incompleta. O gate leria esse
relatório como válido e poderia aprovar uma dependência que nem foi analisada.

Uso: dependencies.py <saída do dependency:list> <relatório do Trivy>
Códigos de saída: 0 completo, 1 falta alguma dependência, 2 entrada ausente ou inválida.
"""

import json
import re
import sys
from pathlib import Path

# grupo:artefato:tipo[:classificador]:versão:escopo
DEPENDENCY = re.compile(
    r"^\s+(?P<name>[^\s:]+:[^\s:]+):[^\s:]+:(?:[^\s:]+:)?(?P<version>[^\s:]+):(?:compile|runtime)\b"
)
COORDINATES = re.compile(r"^\s+[^\s:]+:[^\s:]+:")


def resolved(text: str) -> set[str]:
    """Dependências que vão para a aplicação, segundo o Maven."""
    found = set()
    for line in text.splitlines():
        match = DEPENDENCY.match(line)
        if match:
            found.add(f"{match['name']}@{match['version']}")
        elif COORDINATES.match(line):
            raise ValueError(f"linha inesperada na lista do Maven: {line.strip()[:120]}")
    if not found:
        raise ValueError("a lista do Maven está vazia")
    return found


def analyzed(text: str) -> set[str]:
    """Pacotes Java que o Trivy analisou. Sem a versão, ele não consegue procurar vulnerabilidades."""
    report = json.loads(text)
    if not isinstance(report, dict):
        raise ValueError("o relatório do Trivy não é um objeto JSON")
    return {
        f"{package['Name']}@{package['Version']}"
        for result in report.get("Results") or []
        if result.get("Type") == "pom"
        for package in result.get("Packages") or []
        if package.get("Version")
    }


def main() -> int:
    if len(sys.argv) != 3:
        sys.stderr.write(f"uso: {sys.argv[0]} <lista do Maven> <relatório do Trivy>\n")
        return 2
    try:
        expected = resolved(Path(sys.argv[1]).read_text(encoding="utf-8"))
        found = analyzed(Path(sys.argv[2]).read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        sys.stderr.write(f"não foi possível conferir as dependências: {error}\n")
        return 2
    missing = sorted(expected - found)
    if missing:
        sys.stderr.write(f"relatório incompleto: faltam {len(missing)} de {len(expected)} dependências\n")
        sys.stderr.writelines(f"- {item}\n" for item in missing[:20])
        return 1
    sys.stdout.write(f"relatório completo: {len(expected)} dependências do Maven analisadas\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
