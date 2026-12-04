"""Envia ao cluster real as mesmas violações testadas com a CLI do Kyverno.

Uso: admission.py ligado <namespace dev> <namespace prd> <namespace sem políticas> <imagem assinada>
     admission.py desligado <namespace dev> <namespace prd>

Com o Kyverno ligado, cada violação vai em um Deployment, que só o Kyverno confere, e em um Pod, que as regras nativas
conferem antes dele. Desligado, vai só em um Pod. Sem as políticas, o Kubernetes precisa aceitar a mesma configuração:
assim fica provado quem recusou. Tudo usa --dry-run=server. Escreve uma linha por verificação: título, esperado
(expressão regular) e obtido, separados por tabulação.
"""

import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from test_policies import APP, LAB, POSTGRES, VIOLATIONS, Spec, manifest, put, valid_spec

KINDS = ("Pod", "Deployment", "StatefulSet", "DaemonSet", "Job", "CronJob")
OWNER = "ghcr.io/xsysyphus/"
APP_NAME = APP.partition("@")[0]
POSTGRES_NAME = POSTGRES.partition("@")[0]
PRIVILEGED = {"privileged", "init-privileged"}
# O cluster trata estes casos antes do Kyverno, por isso a violação precisa de um ajuste para chegar até ele.
ADJUSTMENTS = {
    # a API recusa privileged junto com allowPrivilegeEscalation=false
    "privileged": put("containers/0/securityContext/allowPrivilegeEscalation", True),
    "init-privileged": put("initContainers/0/securityContext/allowPrivilegeEscalation", True),
    # sem o pedido, a API copia o valor do limite
    "no-cpu-request": put("initContainers/0/resources/limits/cpu", None),
}


def containers(spec: Spec) -> list[Spec]:
    return [*spec["containers"], *spec["initContainers"]]


def with_image(spec: Spec, image: str) -> Spec:
    for container in containers(spec):
        container["image"] = image
    return spec


def unsigned_base(spec: Spec) -> Spec:
    """Troca a imagem da PayNorte pela do PostgreSQL, que é permitida em dev e fica fora das políticas de assinatura.

    Sem isso, a política de assinatura também recusaria os digests inventados e poderia esconder a regra testada. O
    defeito de cada violação (falta de digest, digest longo ou curto, nome desconhecido) continua na imagem.
    """
    for container in containers(spec):
        image: str = container["image"]
        if image == APP_NAME or image.startswith(f"{APP_NAME}:"):
            # sem digest; a versão sem tag também fica sem tag aqui
            container["image"] = POSTGRES_NAME if ":" in image else POSTGRES_NAME.partition(":")[0]
        elif image.startswith(f"{APP_NAME}@"):
            container["image"] = POSTGRES_NAME + image.removeprefix(APP_NAME)
        elif image.startswith(OWNER):
            container["image"] = "docker.io/library/" + image.removeprefix(OWNER)
    return spec


def send(resource: Spec) -> str:
    """Devolve "aceito", "kyverno:política", "nativa:política" ou "erro:mensagem"."""
    result = subprocess.run(
        ["kubectl", "create", "--dry-run=server", "--filename", "-"],  # noqa: S607
        input=json.dumps(resource), capture_output=True, text=True, check=False, timeout=60,
    )  # fmt: skip
    if result.returncode == 0:
        return "aceito"
    native = sorted(set(re.findall(r"ValidatingAdmissionPolicy 'paynorte-(\S+)' with binding", result.stderr)))
    if native:
        return f"nativa:{','.join(native)}"
    kyverno = sorted(set(re.findall(r"Policy (\S+) (?:failed|error)", result.stderr)))
    return f"kyverno:{','.join(kyverno)}" if kyverno else "erro:" + " ".join(result.stderr.split())[:160]


def violations() -> Iterator[tuple[str, str, Spec]]:
    """Nome, política esperada (expressão regular) e configuração de cada violação."""
    for name, policy, change in VIOLATIONS:
        spec = valid_spec()
        change(spec)
        ADJUSTMENTS.get(name, lambda _: None)(spec)
        # o ajuste também liga a escalada de privilégio, que é outra violação
        expected = f"({policy}|{policy},require-hardening|require-hardening)" if name in PRIVILEGED else policy
        yield name, expected, unsigned_base(spec)


def resource(name: str, spec: Spec, kind: str, namespace: str) -> Spec:
    built = manifest(name, spec, kind, namespace)
    if kind == "Job":
        # o Kubernetes cria o seletor do Job e recusa um seletor definido à mão
        del built["spec"]["selector"]
    return built


def with_kind(kind: str, image: str = POSTGRES) -> Spec:
    """Job e CronJob exigem uma política de reinício própria."""
    spec = with_image(valid_spec(), image)
    return spec | {"restartPolicy": "Never"} if kind in {"Job", "CronJob"} else spec


def report(title: str, expected: str, actual: str) -> None:
    sys.stdout.write(f"{title}\t{expected}\t{actual}\n")


def kyverno_on(dev: str, prd: str, free: str, signed: str) -> None:
    for kind in KINDS:
        safe = resource("seguro", with_kind(kind, signed), kind, dev)
        report(f"configuração segura e imagem assinada aceitas: {kind}", "aceito", send(safe))

    for name, policy, spec in violations():
        free_result = send(resource(name, spec, "Deployment", free))
        actual = f"{free_result} > {send(resource(name, spec, 'Deployment', dev))}"
        report(f"Kyverno, violação {name}", f"aceito > kyverno:{policy}", actual)
        actual = f"{send(resource(name, spec, 'Pod', free))} > {send(resource(name, spec, 'Pod', dev))}"
        report(f"regra nativa, violação {name}", f"aceito > nativa:{policy}", actual)

    for kind in KINDS[1:]:
        spec = with_kind(kind) | {"hostNetwork": True}
        actual = send(resource("inseguro", spec, kind, dev))
        report(f"recusado antes de criar pods: {kind}", "kyverno:disallow-privileged", actual)

    local = resource("local", with_image(valid_spec(), LAB), "Pod", prd)
    report("imagem do laboratório recusada em produção", "nativa:restrict-images", send(local))
    # o digest é inventado: sem conseguir conferir a assinatura, o Kyverno recusa
    unknown = resource("inacessivel", with_image(valid_spec(), LAB), "Pod", dev)
    report("imagem cuja assinatura não pode ser conferida é recusada", "kyverno:verify-signatures-lab", send(unknown))


def kyverno_off(dev: str, prd: str) -> None:
    # nome próprio: o pod "seguro" já foi criado de verdade neste namespace
    safe = resource("seguro-sem-kyverno", with_kind("Pod"), "Pod", dev)
    report("sem o Kyverno, pod seguro aceito", "aceito", send(safe))
    for name, policy, spec in violations():
        report(f"sem o Kyverno, violação {name}", f"nativa:{policy}", send(resource(name, spec, "Pod", dev)))
    local = resource("local", with_image(valid_spec(), LAB), "Pod", prd)
    report("sem o Kyverno, imagem do laboratório recusada em produção", "nativa:restrict-images", send(local))
    # limite conhecido: só o Kyverno confere assinaturas. Se isto mudar, a documentação precisa mudar também
    unsigned = resource("inacessivel", with_image(valid_spec(), LAB), "Pod", dev)
    report("LIMITE CONHECIDO: com 0 réplicas, a assinatura não é conferida", "aceito", send(unsigned))


def main() -> int:
    if sys.argv[1] == "ligado":
        kyverno_on(*sys.argv[2:6])
    else:
        kyverno_off(*sys.argv[2:4])
    return 0


if __name__ == "__main__":
    sys.exit(main())
