"""Resume eventos em JSON Lines por ator. As contagens são feitas aqui, porque modelos de linguagem erram contas."""

import json
from collections import Counter
from dataclasses import dataclass
from typing import Any

MAX_ACTORS = 20
MAX_SAMPLE_LINES = 80
_ACTOR_FIELDS = ("customer.id", "source.ip", "client.ip", "httpRequest.clientIp")
_OUTCOME_FIELDS = ("event.outcome", "outcome", "action", "http.response.status_code", "status")
_TIME_FIELDS = ("@timestamp", "timestamp")
_SHOWN_FIELDS = (
    *_TIME_FIELDS,
    *_ACTOR_FIELDS,
    "event.action",
    *_OUTCOME_FIELDS,
    "event.reason",
    "customer.type",
    "pix.key_type",
    "http.request.method",
    "url.path",
    "user_agent.original",
    "terminatingRuleId",
)


@dataclass(frozen=True)
class ActorSummary:
    actor: str
    total: int
    text: str


def summarize_events(content: str) -> tuple[list[ActorSummary], list[tuple[int, str]]]:
    events: list[tuple[int, dict[str, Any]]] = []
    for number, line in enumerate(content.split("\n"), start=1):
        if not line.strip():
            continue
        parsed = json.loads(line)
        if not isinstance(parsed, dict):
            raise TypeError("cada linha precisa ser um objeto JSON")
        events.append((number, _flatten(parsed)))

    by_actor: dict[str, list[dict[str, Any]]] = {}
    for _, event in events:
        by_actor.setdefault(_first(event, _ACTOR_FIELDS) or "ator não identificado", []).append(event)
    ranked = sorted(by_actor.items(), key=lambda item: (-len(item[1]), item[0]))[:MAX_ACTORS]
    samples = [
        (number, json.dumps({key: event[key] for key in _SHOWN_FIELDS if key in event}, ensure_ascii=False))
        for number, event in events[:MAX_SAMPLE_LINES]
    ]
    return [_summarize(actor, items) for actor, items in ranked], samples


def _summarize(actor: str, events: list[dict[str, Any]]) -> ActorSummary:
    # ação e resultado juntos: um bloqueio gera dois eventos no log, e somar só o resultado contaria em dobro
    counts = Counter(_describe(event) for event in events)
    times = sorted(filter(None, (_first(event, _TIME_FIELDS) for event in events)))
    # os 16 primeiros caracteres do formato ISO 8601 vão até o minuto
    peak = max(Counter(time[:16] for time in times).values(), default=0)
    period = f"de {times[0]} a {times[-1]}" if times else "sem horário"
    text = (
        f"ator {actor}: {len(events)} linhas de log {period}, pico de {peak} linhas por minuto | "
        f"linhas por ação/resultado: {_format(counts)}"
    )
    return ActorSummary(actor, len(events), text)


def _describe(event: dict[str, Any]) -> str:
    outcome = _first(event, _OUTCOME_FIELDS) or "sem resultado"
    action = _first(event, ("event.action",))
    return f"{action}/{outcome}" if action else outcome


def _format(counter: Counter[str]) -> str:
    return ", ".join(f"{name}={count}" for name, count in counter.most_common(8))


def _first(event: dict[str, Any], fields: tuple[str, ...]) -> str | None:
    return next((str(event[name])[:100] for name in fields if event.get(name) not in (None, "")), None)


def _flatten(value: dict[str, Any], prefix: str = "", depth: int = 0) -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, item in value.items():
        name = f"{prefix}{key}"
        if isinstance(item, dict) and depth < 4:
            flat.update(_flatten(item, f"{name}.", depth + 1))
        elif isinstance(item, str | int | float | bool):
            flat[name] = item
    return flat
