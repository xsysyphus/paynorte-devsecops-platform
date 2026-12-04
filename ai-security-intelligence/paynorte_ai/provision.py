"""Publica as definições dos agentes no Foundry e grava as versões em agents.lock.json.

Só cria versão nova quando a definição muda. É um passo de publicação, com papel próprio (Foundry User): o serviço
em execução só invoca os agentes. Uso: python -m paynorte_ai.provision --endpoint URL [--check]
"""

import argparse
import json
import sys
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (
    PromptAgentDefinition,
    PromptAgentDefinitionTextOptions,
    TextResponseFormatJsonSchema,
)
from azure.identity import AzureCliCredential

from paynorte_ai.agents.definitions import SPECS, AgentSpec
from paynorte_ai.integrations.foundry import load_lock

LOCK = Path(__file__).parent / "agents" / "agents.lock.json"


def publish(client: AIProjectClient, spec: AgentSpec) -> str:
    version = client.agents.create_version(
        agent_name=spec.foundry_name,
        description=f"PayNorte {spec.title}. Consultivo, sem ferramentas.",
        metadata={"fingerprint": spec.fingerprint(), "managed_by": "paynorte-ai-security-intelligence"},
        definition=PromptAgentDefinition(
            model=spec.model,
            instructions=spec.instructions,
            text=PromptAgentDefinitionTextOptions(
                format=TextResponseFormatJsonSchema(name=spec.schema_name, schema=spec.schema(), strict=True)
            ),
        ),
    )
    return str(version.version)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint")
    parser.add_argument("--check", action="store_true", help="só confere se o arquivo está em dia com o código")
    args = parser.parse_args()
    if args.check:
        load_lock(LOCK)
        sys.stdout.write("agents.lock.json está em dia\n")
        return 0
    if not args.endpoint:
        parser.error("--endpoint é obrigatório para publicar")

    current = json.loads(LOCK.read_text(encoding="utf-8"))["agents"] if LOCK.exists() else {}
    client = AIProjectClient(endpoint=args.endpoint, credential=AzureCliCredential())
    entries = {}
    for spec in SPECS.values():
        entry = current.get(spec.id.value)
        if entry and entry["fingerprint"] == spec.fingerprint():
            entries[spec.id.value] = entry
            sys.stdout.write(f"sem mudança  {spec.foundry_name} versão {entry['version']}\n")
            continue
        version = publish(client, spec)
        entries[spec.id.value] = {
            "name": spec.foundry_name,
            "version": version,
            "fingerprint": spec.fingerprint(),
        }
        sys.stdout.write(f"publicado    {spec.foundry_name} versão {version} ({spec.model})\n")
    LOCK.write_text(json.dumps({"agents": entries}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
