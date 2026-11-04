import pytest
from tokenizers import Tokenizer

from rag_access_guard_api.adapters import model_tokens
from rag_access_guard_api.adapters.model_tokens import ModelTokenCounter, get_model_counter
from rag_access_guard_api.adapters.ollama import OllamaAdapter
from rag_access_guard_api.services.model_manifest import ModelManifest
from rag_access_guard_api.services.model_profiles import get_model_profile


def test_selected_adapter_reuses_the_prepared_profile_counter() -> None:
    # Given an already prepared profile, when creating its adapter, then retain its counter.
    profile = get_model_profile("qwen25-extractive-small-demo-v3")
    existing = get_model_counter(profile.profile_id)
    adapter = OllamaAdapter(manifest=profile.manifest)
    assert adapter.counter is existing


def test_same_verified_tokenizer_is_shared_without_merging_profile_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given two prompt profiles using the same pinned tokenizer.
    calls: list[bool] = []

    class CountedTokenizer:
        @staticmethod
        def from_str(raw: str) -> Tokenizer:
            calls.append(True)
            return Tokenizer.from_str(raw)

    monkeypatch.setattr(model_tokens, "Tokenizer", CountedTokenizer)
    first = ModelTokenCounter(get_model_profile("qwen25-extractive-small-demo-v2").manifest)
    second = ModelTokenCounter(get_model_profile("qwen25-extractive-small-demo-v3").manifest)
    # When counting, then share native state while retaining distinct profile identities.
    assert len(calls) <= 1
    assert first.identity != second.identity
    assert first.count("Проверка 123 👋") == second.count("Проверка 123 👋")


def test_adapter_preserves_legacy_manifest_budget_override() -> None:
    # Given a supported legacy override, when reusing its tokenizer, then preserve its budget.
    manifest = ModelManifest(context_window=2048)
    adapter = OllamaAdapter(manifest=manifest)
    assert adapter.manifest == manifest
