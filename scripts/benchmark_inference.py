"""Compare installed models over streaming HTTP without executing any tools."""

import argparse
import json
import os
from dataclasses import dataclass
from time import monotonic
from typing import Any

import httpx
from dotenv import dotenv_values


@dataclass(frozen=True)
class Case:
    name: str
    prompt: str
    expected: dict[str, Any]
    tools: tuple[dict, ...] = ()


EXTRACT_LINKS = {
    "type": "function",
    "function": {
        "name": "extract_links",
        "description": "Extract links from a web page at the supplied URL.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}, "same_domain_only": {"type": "boolean"}},
            "required": ["url", "same_domain_only"],
            "additionalProperties": False,
        },
    },
}
SEARCH = {
    "type": "function",
    "function": {
        "name": "search_web",
        "description": "Search the web for a query.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}
CASES = (
    Case(
        "extraction",
        'Extract name and email as JSON: "Contact Sara at sara@example.com."',
        {"name": "Sara", "email": "sara@example.com"},
    ),
    Case(
        "classification",
        "Classify as billing or technical. Return JSON with category. "
        'Text: "My invoice was charged twice."',
        {"category": "billing"},
    ),
    Case(
        "tool_selection",
        "Extract links from https://example.com/docs and restrict them to the same domain.",
        {
            "name": "extract_links",
            "arguments": {
                "url": "https://example.com/docs",
                "same_domain_only": True,
            },
        },
        (EXTRACT_LINKS, SEARCH),
    ),
    Case(
        "no_tool_needed",
        'Return JSON with category set to billing for this supplied text: "Invoice overdue."',
        {"category": "billing"},
        (EXTRACT_LINKS, SEARCH),
    ),
)


@dataclass
class Measurement:
    first_answer_ms: float | None
    first_thinking_ms: float | None
    total_ms: float
    content: str
    calls: list[dict]
    final: dict


def measure(client: httpx.Client, payload: dict) -> Measurement:
    """Time first nonempty content/tool call, separately from reasoning and headers."""
    started = monotonic()
    first_answer = first_thinking = None
    content, calls = [], []
    with client.stream("POST", "/api/chat", json=payload) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line:
                continue
            chunk = json.loads(line)
            if "error" in chunk:
                raise ValueError("Inference returned an error record")
            message = chunk.get("message", {})
            elapsed = round((monotonic() - started) * 1000, 2)
            if first_thinking is None and message.get("thinking"):
                first_thinking = elapsed
            if first_answer is None and (message.get("content") or message.get("tool_calls")):
                first_answer = elapsed
            content.append(message.get("content", ""))
            calls.extend(message.get("tool_calls") or [])
            if chunk.get("done"):
                return Measurement(
                    first_answer, first_thinking, elapsed, "".join(content), calls, chunk
                )
    raise ValueError("Inference ended without terminal usage")


def passes(case: Case, result: Measurement) -> bool:
    if case.name == "tool_selection":
        return len(result.calls) == 1 and result.calls[0].get("function") == case.expected
    if result.calls:
        return False
    try:
        return json.loads(result.content) == case.expected
    except json.JSONDecodeError:
        return False


def report(case: Case, result: Measurement) -> dict:
    metrics = result.final
    duration = metrics.get("eval_duration", 0)
    return {
        "case": case.name,
        "passed": passes(case, result),
        "first_answer_ms": result.first_answer_ms,
        "first_thinking_ms": result.first_thinking_ms,
        "total_ms": result.total_ms,
        "tokens_per_second": round(metrics.get("eval_count", 0) * 1e9 / duration, 2)
        if duration
        else None,
        "load_ms": metrics.get("load_duration", 0) / 1e6,
        "prompt_eval_ms": metrics.get("prompt_eval_duration", 0) / 1e6,
        "input_tokens": metrics.get("prompt_eval_count"),
        "output_tokens": metrics.get("eval_count"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument(
        "--gateway", action="store_true", help="Use GATEWAY_API_KEY and model aliases"
    )
    parser.add_argument("--threads", type=int, choices=(1, 2), default=2)
    parser.add_argument(
        "--context", type=int, choices=(2048, 4096, 8192, 16384, 32768), default=8192
    )
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    headers = {}
    if args.gateway:
        key = os.environ.get("GATEWAY_API_KEY") or dotenv_values(".env").get("GATEWAY_API_KEY")
        if not key:
            parser.error("Set GATEWAY_API_KEY for gateway benchmarks")
        headers["Authorization"] = f"Bearer {key}"
    with httpx.Client(
        base_url=args.base_url, headers=headers, timeout=1800, trust_env=False
    ) as client:
        for model in args.model:
            for run in range(1, args.runs + 1):
                for case in CASES:
                    payload = {
                        "model": model,
                        "messages": [
                            {
                                "role": "system",
                                "content": "Complete the supplied task. "
                                "Use an available tool when external information is needed; "
                                "otherwise answer from the supplied text.",
                            },
                            {"role": "user", "content": case.prompt},
                        ],
                        "stream": True,
                        "think": False,
                        "options": {
                            "num_ctx": args.context,
                            "num_predict": 128,
                            "num_thread": args.threads,
                            "temperature": 0,
                        },
                    }
                    if not args.gateway:
                        payload["keep_alive"] = "1h"
                    if case.tools:
                        payload["tools"] = list(case.tools)
                    else:
                        payload["format"] = "json"
                    result = measure(client, payload)
                    print(
                        json.dumps({"model": model, "run": run, **report(case, result)}), flush=True
                    )


if __name__ == "__main__":
    main()
