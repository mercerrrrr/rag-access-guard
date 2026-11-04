from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from rag_access_guard_api.config import Settings


def test_local_fast_profile_is_an_explicit_operator_selection(tmp_path: Path) -> None:
    settings = Settings(
        auth_limit_secret=SecretStr("11" * 32),
        auth_origin="http://127.0.0.1:4173",
        loopback_development=True,
        llm_adapter="ollama",
        model_profile="qwen25-extractive-small-demo-v3",
        relevance_config_path=tmp_path / "relevance.json",
        runtime_profile="local-fast-v1",
    )
    assert settings.model_dump()["runtime_profile"] == "local-fast-v1"


def test_local_fast_profile_rejects_a_fake_model() -> None:
    with pytest.raises(ValidationError):
        _ = Settings(runtime_profile="local-fast-v1", llm_adapter="fake")


def test_cpu_threads_are_read_from_the_operator_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_ACCESS_GUARD_LOCAL_FAST_THREADS", "4")
    assert Settings().local_fast_threads == 4


def test_local_fast_threads_cannot_exceed_the_two_measured_candidates(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        _ = Settings.model_validate(
            {
                "auth_limit_secret": SecretStr("11" * 32),
                "auth_origin": "http://127.0.0.1:4173",
                "loopback_development": True,
                "llm_adapter": "ollama",
                "model_profile": "qwen25-extractive-small-demo-v3",
                "relevance_config_path": tmp_path / "relevance.json",
                "runtime_profile": "local-fast-v1",
                "local_fast_threads": 8,
            }
        )
