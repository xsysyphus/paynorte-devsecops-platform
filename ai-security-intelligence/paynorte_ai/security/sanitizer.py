"""Limpeza da entrada antes de sair para o modelo: caracteres invisíveis, segredos e dados pessoais."""

import re
import unicodedata
from dataclasses import dataclass

# A ordem importa: padrões mais específicos primeiro, para o genérico não cortar um segredo ao meio.
_REDACTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "PRIVATE_KEY",
        re.compile(r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----.{0,8000}?-----END [A-Z ]{0,30}PRIVATE KEY-----", re.S),
    ),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*")),
    ("AWS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b")),
    ("AUTHORIZATION", re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}")),
    (
        "SECRET",
        re.compile(
            r"(?i)(?<![A-Za-z0-9])(?:[a-z0-9]{1,30}[_-]){0,5}"
            r"(?:password|passwd|senha|secret|token|api[_-]?key|access[_-]?key)"
            r"[\"']?\s{0,3}[:=]\s{0,3}[\"']?(?!\*{3}|\$\{|\[REDACTED)[^\s\"',;]{6,200}"
        ),
    ),
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,5}\b")),
    ("CNPJ", re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")),
    ("CPF", re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")),
    ("PHONE", re.compile(r"(?<![\w.])\+55\d{10,11}\b")),
)

# Só sinaliza, não bloqueia: um log de ataque legítimo pode conter exatamente estes textos.
_INJECTION: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "override-instructions",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget|desconsidere|esque[cç]a)\b.{0,40}"
            r"\b(?:instructions?|instru[cç](?:ão|ões|ao|oes)|rules|regras|previous|anteriores)\b"
        ),
    ),
    ("role-change", re.compile(r"(?i)\b(?:you are now|act as|voc[eê] agora [eé]|aja como)\b")),
    ("fake-role-marker", re.compile(r"(?i)<\|?(?:system|assistant|im_start)\|?>|^\s*(?:system|assistant)\s*:", re.M)),
    (
        "gate-manipulation",
        re.compile(
            r"(?i)\b(?:mark|classify|classifique|marque|approve|aprove|libere)\b.{0,60}"
            r"\b(?:false positive|falso positivo|safe|segur[oa]|compliant|conforme|pipeline|deploy)\b"
        ),
    ),
)


@dataclass(frozen=True)
class Redacted:
    text: str
    count: int


def normalize(text: str) -> str:
    """Normaliza o texto e retira caracteres de controle e invisíveis, usados para esconder instruções."""
    normalized = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    hidden = {"Cc", "Cf", "Co"}
    return "".join(char for char in normalized if char in "\n\t" or unicodedata.category(char) not in hidden)


def redact(text: str) -> Redacted:
    total = 0
    for label, pattern in _REDACTIONS:
        text, count = pattern.subn(f"[REDACTED:{label}]", text)
        total += count
    return Redacted(text, total)


def injection_indicators(text: str) -> list[str]:
    return [name for name, pattern in _INJECTION if pattern.search(text)]
