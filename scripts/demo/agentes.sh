#!/usr/bin/env bash
# Executa os quatro agentes reais no Microsoft Foundry e grava as respostas em evidence/ai.
# As entradas são dados reais desta plataforma: relatório do Trivy, fixture insegura, logs gerados pela API durante os
# testes de ataque e resultados dos testes. Exige "az login" e a variável FOUNDRY_ENDPOINT.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=scripts/env.sh
source "$ROOT/scripts/env.sh"
cd "$ROOT"
: "${FOUNDRY_ENDPOINT:?defina FOUNDRY_ENDPOINT=https://<recurso>.services.ai.azure.com/api/projects/<projeto>}"
export TRIVY_CACHE_DIR="${TRIVY_CACHE_DIR:-$ROOT/.tools/trivy-cache}"
IN="$(mktemp -d)"
trap 'rm -rf "$IN"' EXIT
mkdir -p "$IN"/{vulnerability-intelligence,architecture-advisor,incident-analyst,audit-compliance}

SCAN="$(mktemp -d)"
trap 'rm -rf "$IN" "$SCAN"' EXIT
security/scripts/scan.sh dependencies "$SCAN" security/fixtures/vulnerable-dependency
cp "$SCAN/trivy-dependencies.json" "$IN/vulnerability-intelligence/trivy-report__trivy-fixture.json"
cp security/fixtures/insecure-workload/Dockerfile "$IN/architecture-advisor/dockerfile__Dockerfile"
cp security/fixtures/insecure-workload/deployment.yaml "$IN/architecture-advisor/kubernetes-manifest__deployment.yaml"

(cd application && mvn -q -B -ntp verify -Djacoco.skip=true -Dmaven.test.redirectTestOutputToFile=true)
grep -h '"logger":"security-events"' application/target/failsafe-reports/*PixLookupIT-output.txt \
  > "$IN/incident-analyst/application-log__payments-api.jsonl"

trivy rootfs --quiet --scanners vuln --format json --output "$IN/app.json" application/target/payments-api.jar
python3 - "$IN" <<'PY'
import glob
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

folder = Path(sys.argv[1])
lines = []
for path in sorted(glob.glob("application/target/*-reports/TEST-*.xml")):
    suite = ET.parse(path).getroot()
    counts = " ".join(f"{key}={suite.get(key)}" for key in ("tests", "failures", "errors", "skipped"))
    lines.append(f"suite={suite.get('name')} {counts}")
results = json.loads((folder / "app.json").read_text()).get("Results") or []
found = sum(len(item.get("Vulnerabilities") or []) for item in results)
lines.append(f"trivy alvo=payments-api.jar vulnerabilidades={found}")
(folder / "audit-compliance" / "pipeline-evidence__resultados.txt").write_text("\n".join(lines) + "\n")

selected = {"SUP-01", "SUP-03", "APP-01", "APP-03"}
controls = json.loads(Path("ai-security-intelligence/scripts/controls.json").read_text())["controls"]
matrix = [
    {
        "id": item["id"],
        "title": item["title"],
        "objective": item["objective"],
        "evidence": item["evidence"],
        "acceptance": item["acceptance"],
        "reference": "; ".join(item["references"]),
    }
    for item in controls
    if item["id"] in selected
]
assert len(matrix) == len(selected), "controle da demonstração ausente em controls.json"
text = json.dumps({"controls": matrix}, ensure_ascii=False)
(folder / "audit-compliance" / "control-matrix__controles.json").write_text(text)
PY

cd ai-security-intelligence
uv run --quiet --frozen python scripts/demo.py --endpoint "$FOUNDRY_ENDPOINT" --input "$IN" --output ../evidence/ai
