import os
import sys
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path
from uuid import uuid4

import httpx2
import pytest

from rag_access_guard_api.adapters import fast_runtime
from rag_access_guard_api.adapters.inference_runtime import InferenceRuntime, bind_runtime
from rag_access_guard_api.adapters.ollama_supervisor import (
    OllamaSupervisor,
    Ownership,
    ProcessIdentity,
    SupervisorConfig,
)
from rag_access_guard_api.config import Settings
from rag_access_guard_api.schemas.generation import InferenceUnavailableError


class WarmupOnly:
    def warmup(self) -> None:
        pass


def failure_response(fault: str, released: list[bool], request: httpx2.Request) -> httpx2.Response:
    assert released == [True]
    message = "CONTROLLED"
    match fault:
        case "connect":
            raise httpx2.ConnectError(message, request=request)
        case "timeout":
            raise httpx2.ReadTimeout(message, request=request)
        case "protocol":
            return httpx2.Response(200, json={"done": False})
        case _:
            raise AssertionError


@pytest.mark.anyio
@pytest.mark.parametrize("fault", ["connect", "timeout", "protocol"])
async def test_real_warmup_normalizes_transport_failure_after_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    # Given a prepared native worker and a failing local model transport.
    supervisor = OllamaSupervisor(
        SupervisorConfig(
            instance_id=uuid4(),
            executable=Path(sys.executable),
            host="http://127.0.0.1:11435",
            state_path=tmp_path / "owner.json",
            model_store_path=tmp_path / "models",
        )
    )
    claim = Ownership(
        instance_id=supervisor.config.instance_id,
        host=supervisor.config.host,
        root=ProcessIdentity.read(os.getpid()),
        job_name="CONTROLLED",
        quarantined=True,
    )
    stopped: list[bool] = []
    released: list[bool] = []

    def release_counter() -> None:
        released.append(True)

    def contain() -> AbstractContextManager[None]:
        return nullcontext()

    def begin() -> Ownership:
        return claim

    def stop() -> None:
        stopped.append(True)

    def worker(_settings: Settings) -> WarmupOnly:
        return WarmupOnly()

    def respond(request: httpx2.Request) -> httpx2.Response:
        return failure_response(fault, released, request)

    def client(_url: str) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=httpx2.MockTransport(respond), base_url=supervisor.config.host
        )

    monkeypatch.setattr(supervisor, "hold_containment", contain)
    monkeypatch.setattr(supervisor, "begin_inference", begin)
    monkeypatch.setattr(supervisor, "stop", stop)
    monkeypatch.setattr(fast_runtime, "get_worker", worker)
    monkeypatch.setattr(fast_runtime, "create_client", client)
    monkeypatch.setattr(fast_runtime, "release_cached_tokenizer", release_counter, raising=False)
    runtime = InferenceRuntime()
    settings = Settings(
        model_profile="qwen25-extractive-small-demo-v3",
        llm_adapter="ollama",
        loopback_development=True,
        auth_origin="http://127.0.0.1:4173",
        relevance_config_path=tmp_path / "relevance.json",
    )
    try:
        # When warmup fails, then cleanup precedes the stable unavailable error.
        with bind_runtime(runtime), pytest.raises(InferenceUnavailableError):
            await fast_runtime.warm_fast(settings, supervisor)
        assert stopped == [True]
    finally:
        await runtime.aclose()
