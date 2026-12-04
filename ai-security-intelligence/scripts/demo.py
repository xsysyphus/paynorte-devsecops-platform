"""Executa os quatro agentes reais pela API HTTP e grava as respostas como evidência.

Sobe o serviço em uma porta local com tokens criados só para esta execução. Se o Foundry falhar, o resultado fica
registrado como falha: não existe resposta simulada.

Uso: python scripts/demo.py --endpoint URL --input DIR --output DIR
DIR de entrada: <agente>/<tipo-de-documento>__<nome-do-arquivo>
"""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

BASE = "http://127.0.0.1:8090"
PROJECT = Path(__file__).resolve().parent.parent
ORDER = ("vulnerability-intelligence", "architecture-advisor", "incident-analyst", "audit-compliance")


def start_service(endpoint: str, database: Path, tokens: dict[str, str]) -> subprocess.Popen[bytes]:
    roles = {"demo-analyst": "analyst", "demo-reviewer": "reviewer"}
    principals = [
        {
            "name": name,
            "role": role,
            "kind": "human",
            "token_sha256": hashlib.sha256(tokens[name].encode()).hexdigest(),
        }
        for name, role in roles.items()
    ]
    environment = os.environ | {
        "PAYNORTE_AI_FOUNDRY_ENDPOINT": endpoint,
        "PAYNORTE_AI_PRINCIPALS": json.dumps(principals),
        "PAYNORTE_AI_DATABASE": str(database),
    }
    return subprocess.Popen([sys.executable, "-m", "paynorte_ai"], cwd=PROJECT, env=environment)


def wait_ready(client: httpx.Client, service: subprocess.Popen[bytes]) -> None:
    for _ in range(60):
        if service.poll() is not None:
            raise SystemExit("o serviço não iniciou")
        try:
            if client.get("/health/ready").status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.5)
    raise SystemExit("o serviço não ficou pronto")


def load_steps(folder: Path) -> list[dict[str, Any]]:
    steps = []
    for agent in ORDER:
        documents = [
            {
                "kind": path.name.split("__", 1)[0],
                "name": path.name.split("__", 1)[1],
                "content": path.read_text(encoding="utf-8"),
            }
            for path in sorted((folder / agent).glob("*__*"))
        ]
        if documents:
            steps.append({"agent": agent, "documents": documents})
    return steps


def wait_analysis(client: httpx.Client, analysis_id: str, headers: dict[str, str]) -> dict[str, Any]:
    deadline = time.monotonic() + 1_200
    while time.monotonic() < deadline:
        analysis: dict[str, Any] = client.get(f"/v1/analyses/{analysis_id}", headers=headers).json()
        if analysis["status"] not in {"queued", "running"}:
            return analysis
        time.sleep(2)
    raise SystemExit("a análise não terminou no prazo")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    tokens = {name: secrets.token_urlsafe(32) for name in ("demo-analyst", "demo-reviewer")}
    analyst = {"Authorization": f"Bearer {tokens['demo-analyst']}"}
    reviewer = {"Authorization": f"Bearer {tokens['demo-reviewer']}"}

    failures = 0
    with tempfile.TemporaryDirectory() as folder, httpx.Client(base_url=BASE, timeout=30) as client:
        service = start_service(args.endpoint, Path(folder) / "demo.db", tokens)
        try:
            wait_ready(client, service)
            response = client.post("/v1/workflows", json={"steps": load_steps(args.input)}, headers=analyst)
            response.raise_for_status()
            for analysis_id in response.json()["analysis_ids"]:
                analysis = wait_analysis(client, analysis_id, analyst)
                failures += analysis["status"] != "succeeded"
                target = args.output / f"{analysis['agent']}.json"
                target.write_text(json.dumps(analysis, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                sys.stdout.write(
                    f"{analysis['agent']:28} {analysis['status']:10} modelo={analysis['model']} "
                    f"tokens={analysis['input_tokens']}/{analysis['output_tokens']} "
                    f"tentativas={analysis['attempts']} erro={analysis['error_code']} "
                    f"detalhe={analysis.get('error_detail')}\n"
                )
            trail = {
                "verification": client.get("/v1/audit/verification", headers=reviewer).json(),
                "events": client.get("/v1/audit/events", headers=reviewer).json(),
            }
            trail_text = json.dumps(trail, ensure_ascii=False, indent=2) + "\n"
            (args.output / "audit-trail.json").write_text(trail_text, encoding="utf-8")
            sys.stdout.write(f"trilha de auditoria: {trail['verification']}\n")
        finally:
            service.terminate()
            service.wait(timeout=60)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
