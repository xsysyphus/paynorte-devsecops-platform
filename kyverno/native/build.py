"""Gera as regras nativas do Kubernetes a partir das políticas do Kyverno.

Com 0 réplicas, o Kyverno remove os próprios webhooks, e failurePolicy: Fail deixa de valer. As regras nativas rodam
dentro do servidor da API e continuam recusando pods inseguros. O Kyverno não as gera sozinho quando a política também
confere Deployments e Jobs (autogen). A assinatura das imagens fica de fora: ela precisa consultar o registro.

Uso: build.py          grava policies.yaml
     build.py --check  falha se policies.yaml estiver desatualizado
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "policies"
OUTPUT = HERE / "policies.yaml"
HEADER = "# Gerado por kyverno/native/build.py a partir de kyverno/policies. Não edite este arquivo.\n"
BINDING = """apiVersion: admissionregistration.k8s.io/v1
kind: ValidatingAdmissionPolicyBinding
metadata:
  name: {name}
spec:
  policyName: {name}
  validationActions: [Deny]
"""


def replace_once(pattern: str, replacement: str, text: str) -> str:
    """Falha se o trecho não aparecer exatamente uma vez: nenhuma regra pode ser convertida pela metade."""
    result, count = re.subn(pattern, replacement, text, flags=re.M)
    if count != 1:
        raise ValueError(f"esperava 1 trecho e encontrei {count}: {pattern}")
    return result


def convert(text: str) -> str:
    names = re.findall(r"^  name: (\S+)$", text, flags=re.M)
    if len(names) != 1:
        raise ValueError(f"esperava 1 nome e encontrei {len(names)}")
    name = f"paynorte-{names[0]}"
    text = replace_once(
        r"\AapiVersion: policies\.kyverno\.io/v1\nkind: ValidatingPolicy\n",
        "apiVersion: admissionregistration.k8s.io/v1\nkind: ValidatingAdmissionPolicy\n",
        text,
    )
    text = replace_once(r"^  name: \S+$", f"  name: {name}", text)
    text = replace_once(r"^  annotations:\n(?:    .*\n)+", "", text)
    text = replace_once(r"^  validationActions: \[Deny\]\n", "", text)
    text = replace_once(r"^  # se o Kyverno não responder.*\n  failurePolicy: Fail$", "  failurePolicy: Fail", text)
    if "\n  autogen:\n" in text:
        text = replace_once(r"^(?:  # .*\n)?  autogen:\n(?:    .*\n)+", "", text)
    if "kyverno" in text.lower():
        raise ValueError(f"sobrou uma opção exclusiva do Kyverno em {name}")
    return f"{text.rstrip()}\n---\n{BINDING.format(name=name)}"


def build() -> str:
    sources = [path.read_text(encoding="utf-8") for path in sorted(SOURCE.glob("*.yaml"))]
    policies = [text for text in sources if "\nkind: ValidatingPolicy\n" in text]
    if not policies:
        raise ValueError("nenhuma política encontrada")
    return HEADER + "---\n".join(convert(text) for text in policies)


def main() -> int:
    expected = build()
    if "--check" not in sys.argv[1:]:
        OUTPUT.write_text(expected, encoding="utf-8")
        return 0
    if OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == expected:
        return 0
    sys.stderr.write("regras nativas desatualizadas: rode python3 kyverno/native/build.py\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
