"""Revisão de PR pelos agentes, em três passos chamados pelo workflow agentes-ia.yml.

select   lista os arquivos alterados que o agente de arquitetura deve ler
prepare  monta a entrada dos agentes a partir dos relatórios do CI
comment  escreve o comentário do PR com as respostas gravadas por scripts/demo.py

Nada aqui decide: o comentário só recomenda, e quem aprova ou bloqueia é o gate.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from paynorte_ai.review.comment import Meta, agent_status, annotation, headline, input_line, render
from paynorte_ai.review.inputs import prepare, select_files
from paynorte_ai.schemas.common import AgentId


def _lines(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _analyses(folder: Path | None) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for path in sorted(folder.glob("*.json")) if folder and folder.is_dir() else []:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("agent"), str):
            found[data["agent"]] = data
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    select = commands.add_parser("select")
    select.add_argument("--files", type=Path, required=True, help="um caminho alterado por linha")
    build = commands.add_parser("prepare")
    build.add_argument("--reports", type=Path, required=True, help="artefatos security-* baixados do CI")
    build.add_argument("--changed", type=Path, required=True, help="arquivos alterados, nos caminhos do repositório")
    build.add_argument("--files", type=Path, required=True)
    build.add_argument("--input", type=Path, required=True, help="saída: entrada de scripts/demo.py")
    build.add_argument("--context", type=Path, required=True, help="saída: contexto do comentário")
    write = commands.add_parser("comment")
    write.add_argument("--context", type=Path, required=True)
    write.add_argument("--results", type=Path, help="respostas gravadas por scripts/demo.py")
    write.add_argument("--pr", type=int, required=True)
    write.add_argument("--sha", required=True)
    write.add_argument("--repository", required=True, help="endereço do repositório")
    write.add_argument("--ci-url", required=True)
    write.add_argument("--agents-url", required=True)
    write.add_argument("--unavailable", help="motivo para os agentes não terem sido chamados")
    write.add_argument("--login", help="resultado do login no Azure: success, failure ou skipped")
    write.add_argument("--outputs", type=Path, help="arquivo de saídas do GitHub Actions")
    write.add_argument("--output", type=Path, required=True)
    write.add_argument("--summary", type=Path)
    args = parser.parse_args()

    if args.command == "select":
        sys.stdout.write("".join(f"{path}\n" for path in select_files(_lines(args.files))))
        return 0
    if args.command == "prepare":
        context = prepare(args.reports, args.changed, _lines(args.files), args.input)
        args.context.write_text(json.dumps(context, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write(f"agents={len(context['agents'])}\n")
        return 0

    context = json.loads(args.context.read_text(encoding="utf-8"))
    analyses = _analyses(args.results)
    meta = Meta(args.pr, args.sha, args.repository, args.ci_url, args.agents_url, args.unavailable, args.login)
    text = render(context, analyses, meta)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as file:
            file.write(text)
    statuses = [
        agent_status(agent.value, context, analyses, meta) for agent in (AgentId.VULNERABILITY, AgentId.ARCHITECTURE)
    ]
    outputs = {
        "result": headline(context, analyses, meta),
        "input": input_line(context),
        **{status.agent.split("-")[0]: status.short for status in statuses},
    }
    lines = [f"{key}={value}" for key, value in outputs.items()]
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    for status in statuses:
        sys.stdout.write(f"{status.full}\n{annotation(status)}\n")
    if args.outputs:
        with args.outputs.open("a", encoding="utf-8") as file:
            file.write("".join(f"{line}\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
