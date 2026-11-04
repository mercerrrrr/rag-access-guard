from pathlib import Path

import httpx2
import pytest
from pydantic import SecretStr
from tests.unit.test_runtime_context import CancellationOwner

from rag_access_guard_api.adapters import fast_runtime, llm
from rag_access_guard_api.adapters.inference_runtime import InferenceRuntime, bind_runtime
from rag_access_guard_api.adapters.ollama_supervisor import OllamaSupervisor
from rag_access_guard_api.config import Settings
from rag_access_guard_api.schemas.generation import GenerationUnavailable, InferenceUnavailableError
from rag_access_guard_api.schemas.relevance_config import RelevanceConfig
from rag_access_guard_api.services.model_profiles import GenerationManifest, ProfileId


@pytest.fixture
def verified_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    path = tmp_path / "relevance.json"
    _ = path.write_text(RelevanceConfig(model_path=tmp_path).model_dump_json(), encoding="utf-8")
    settings = Settings(
        auth_limit_secret=SecretStr("11" * 32),
        auth_origin="http://127.0.0.1:4173",
        loopback_development=True,
        llm_adapter="ollama",
        model_profile="qwen25-extractive-small-demo-v3",
        relevance_config_path=path,
        runtime_profile="local-fast-v1",
    )

    def no_counter(_profile: ProfileId) -> None:
        return None

    def artifacts(_config: RelevanceConfig) -> None:
        return None

    async def identity(_client: httpx2.AsyncClient, _manifest: GenerationManifest) -> None:
        return None

    monkeypatch.setattr(llm, "get_model_counter", no_counter)
    monkeypatch.setattr(llm, "verify_relevance_artifacts", artifacts)
    monkeypatch.setattr(llm, "verify_model", identity)
    return settings


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure", [TimeoutError, InferenceUnavailableError, GenerationUnavailable]
)
async def test_failed_fast_warmup_keeps_api_alive_and_model_unavailable(
    verified_settings: Settings, monkeypatch: pytest.MonkeyPatch, failure: type[Exception]
) -> None:
    # Given verified metadata but a failed neutral warmup.
    async def warm(_settings: Settings, _supervisor: OllamaSupervisor | None) -> None:
        raise failure

    monkeypatch.setattr(fast_runtime, "warm_fast", warm)
    runtime = InferenceRuntime()
    try:
        # When preparing a real-model bundle, then the API can expose its unavailable status.
        with bind_runtime(runtime):
            await llm.initialize_llm(verified_settings)
        assert not runtime.model_available
        assert runtime.snapshot().generation == "unavailable"
    finally:
        await runtime.aclose()


@pytest.mark.anyio
async def test_reclaim_after_preparation_cannot_be_overwritten_by_late_ready_publication(
    verified_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given the cache watcher wins just after successful neutral preparation.
    runtime = InferenceRuntime()
    owner = CancellationOwner()
    runtime.own_model_worker(owner)

    async def warm(_settings: Settings, _supervisor: OllamaSupervisor | None) -> None:
        with runtime.preparing_models():
            runtime.set_model_available(available=True)
        assert runtime.begin_idle_reclaim(owner)

    monkeypatch.setattr(fast_runtime, "warm_fast", warm)
    try:
        # When initialization returns, then it must not republish the removed cache as ready.
        with bind_runtime(runtime):
            await llm.initialize_llm(verified_settings)
        assert not runtime.model_available
        assert runtime.snapshot().generation == "unavailable"
    finally:
        await runtime.aclose()
