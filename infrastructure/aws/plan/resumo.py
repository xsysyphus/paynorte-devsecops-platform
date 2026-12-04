"""Resume o plan de um ambiente para o resumo do job e o nome da etapa.

Conta o que seria criado, alterado e destruído, separa por módulo e anexa o plan completo. Um plan com exclusão reprova: na
proposta, qualquer exclusão exige aprovação por recurso.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

NOMES = {
    "identity_center": "perfis de acesso (Identity Center)",
    "network": "rede",
    "eks": "cluster EKS",
    "security_baseline": "evidências e detecção",
    "waf": "WAF",
    "ecr": "repositórios de imagem (ECR)",
    "github_oidc": "GitHub sem chave (OIDC)",
    "secrets": "segredos",
    "data_key": "chave KMS dos dados",
    "volume_key": "chave KMS dos volumes",
    "platform": "plataforma",
}


def modulo(endereco: str | None) -> str:
    partes = (endereco or "").split(".")
    # um módulo com count ou for_each vem com o índice, como github_oidc[0]
    return re.sub(r"\[.*\]$", "", partes[-1]) if len(partes) >= 2 else "raiz"


def contar(plano: dict) -> tuple[collections.Counter, collections.Counter]:
    acoes: collections.Counter = collections.Counter()
    modulos: collections.Counter = collections.Counter()
    for mudanca in plano.get("resource_changes", []):
        tipos = mudanca["change"]["actions"]
        if "create" in tipos:
            acoes["criar"] += 1
            modulos[modulo(mudanca.get("module_address"))] += 1
        if "update" in tipos:
            acoes["alterar"] += 1
        if "delete" in tipos:
            acoes["destruir"] += 1
    return acoes, modulos


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--ambiente", required=True)
    args.add_argument("--conta", required=True)
    args.add_argument("--json", type=Path, required=True, help="saída de terraform show -json")
    args.add_argument("--texto", type=Path, required=True, help="saída de terraform show")
    args.add_argument("--chamadas", type=Path, required=True, help="registro do STS simulado")
    args.add_argument("--summary", type=Path, help="arquivo de resumo do job (GITHUB_STEP_SUMMARY)")
    args.add_argument("--output", type=Path, help="saídas da etapa (GITHUB_OUTPUT)")
    opcoes = args.parse_args()

    acoes, modulos = contar(json.loads(opcoes.json.read_text(encoding="utf-8")))
    resultado = f"{acoes['criar']} a criar, {acoes['alterar']} a alterar, {acoes['destruir']} a destruir"
    chamadas = collections.Counter(linha.split(": ", 1)[-1] for linha in opcoes.chamadas.read_text().splitlines() if linha)
    lista_chamadas = ", ".join(f"{acao} ({vezes}x)" for acao, vezes in sorted(chamadas.items())) or "nenhuma"
    print(f"Plan de {opcoes.ambiente}: {resultado}. Chamadas ao STS simulado: {lista_chamadas}.")

    if opcoes.summary:
        por_modulo = "\n".join(
            f"- {NOMES.get(nome, nome)}: {total}" for nome, total in sorted(modulos.items(), key=lambda item: -item[1])
        )
        texto = opcoes.texto.read_text(encoding="utf-8")
        with opcoes.summary.open("a", encoding="utf-8") as resumo:
            resumo.write(
                f"## Terraform plan: {opcoes.ambiente}\n\n**{resultado}**\n\n"
                f"Comando real do Terraform, com o provider da AWS, na conta fictícia {opcoes.conta}. Só a identidade da conta "
                f"vem de um simulador local (chamadas: {lista_chamadas}). Nenhum recurso foi criado: este workflow não tem "
                f"apply.\n\nRecursos a criar, por parte da proposta:\n\n{por_modulo}\n\n"
                f"<details><summary>Plan completo</summary>\n\n```text\n{texto}\n```\n\n</details>\n\n"
            )
    if opcoes.output:
        with opcoes.output.open("a", encoding="utf-8") as saida:
            saida.write(f"resultado={resultado}\n")
    if acoes["destruir"]:
        print("O plan destrói recursos: cada exclusão precisa de aprovação por recurso.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
