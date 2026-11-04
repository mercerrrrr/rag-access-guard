from pathlib import Path

import httpx2
import pytest
from pydantic import JsonValue, TypeAdapter
from tests.unit.test_extractive_model_profile import PASSAGE, context_for

from rag_access_guard_api.adapters.inference_runtime import InferenceRuntime
from rag_access_guard_api.adapters.ollama import OllamaAdapter
from rag_access_guard_api.services.model_profiles import get_model_profile


@pytest.mark.anyio
async def test_fast_transport_keeps_the_same_prompt_and_canonical_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = get_model_profile("qwen25-extractive-small-demo-v3")
    monkeypatch.setenv("RAG_ACCESS_GUARD_MODEL_PROFILE", profile.profile_id)
    monkeypatch.setenv("RAG_ACCESS_GUARD_LLM_ADAPTER", "ollama")
    monkeypatch.setenv("RAG_ACCESS_GUARD_LOOPBACK_DEVELOPMENT", "true")
    monkeypatch.setenv("RAG_ACCESS_GUARD_AUTH_ORIGIN", "http://127.0.0.1:4173")
    monkeypatch.setenv("RAG_ACCESS_GUARD_RELEVANCE_CONFIG_PATH", str(tmp_path / "relevance.json"))
    monkeypatch.setenv(
        "RAG_ACCESS_GUARD_MODEL_TOKENIZER_PATH",
        str(Path(".cache/qwen3") / profile.manifest.tokenizer_revision / "tokenizer.json"),
    )
    payloads: list[dict[str, JsonValue]] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        payloads.append(
            TypeAdapter[dict[str, JsonValue]](dict[str, JsonValue]).validate_json(request.content)
        )
        return httpx2.Response(
            200,
            json={
                "done": True,
                "message": {"role": "assistant", "content": '{"supported":[true]}'},
            },
        )

    answers: list[str] = []
    runtime = InferenceRuntime()
    try:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            adapter = OllamaAdapter(client, manifest=profile.manifest, runtime=runtime)
            for mode in ("standard", "local-fast-v1"):
                monkeypatch.setenv("RAG_ACCESS_GUARD_RUNTIME_PROFILE", mode)
                answers.append(
                    await adapter.generate(
                        user_input="QUESTION", system_supplied_context=context_for(PASSAGE)
                    )
                )
        assert answers[0] == answers[1]
        assert payloads[0]["messages"] == payloads[1]["messages"]
        assert payloads[0]["format"] == payloads[1]["format"]
        assert "keep_alive" not in payloads[0]
        assert payloads[1]["keep_alive"] == 300
        assert payloads[1]["options"] == {**profile.options(), "num_thread": 2}
    finally:
        await runtime.aclose()
