import httpx
import pytest

from scripts.benchmark_inference import CASES, Measurement, measure, passes


def test_benchmark_excludes_thinking_and_empty_chunks_from_first_answer():
    chunks = (
        '{"message":{"content":""}}\n'
        '{"message":{"thinking":"Reasoning"}}\n'
        '{"message":{"content":"answer"}}\n'
        '{"message":{"content":""},"done":true,"eval_count":1}\n'
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=chunks))
    with httpx.Client(base_url="http://localhost", transport=transport) as client:
        result = measure(client, {})
    assert result.content == "answer"
    assert result.first_thinking_ms is not None
    assert result.first_answer_ms is not None
    assert result.first_thinking_ms <= result.first_answer_ms <= result.total_ms


def test_benchmark_rejects_truncated_success_response():
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, text='{"message":{"content":"partial"}}\n')
    )
    with httpx.Client(base_url="http://localhost", transport=transport) as client:
        with pytest.raises(ValueError, match="terminal"):
            measure(client, {})


def test_tool_score_requires_correct_arguments_not_only_function_name():
    case = CASES[2]
    result = Measurement(
        1,
        None,
        2,
        "",
        [
            {
                "function": {
                    "name": "extract_links",
                    "arguments": {"url": "https://wrong.example"},
                }
            }
        ],
        {},
    )
    assert not passes(case, result)
    result.calls = [{"function": case.expected}]
    assert passes(case, result)
