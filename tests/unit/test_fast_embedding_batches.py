from dataclasses import dataclass, field
from pathlib import Path

import pytest

from rag_access_guard_api.adapters.embeddings import IsolatedE5EmbeddingAdapter
from rag_access_guard_api.adapters.fast_protocol import WarmupRequest, WarmupResponse, Work
from rag_access_guard_api.adapters.inference_runtime import InferenceRuntime, bind_runtime
from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkRequest, EmbeddingWorkResponse
from rag_access_guard_api.schemas.generation import InferenceUnavailableError


@dataclass
class BatchWorker:
    ready: bool = True
    counts: list[int] = field(default_factory=list)

    def prepare_work(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def warmup(self) -> None:
        pass

    def close(self) -> None:
        pass

    def perform(self, request: Work) -> EmbeddingWorkResponse | WarmupResponse:
        match request:
            case EmbeddingWorkRequest():
                self.counts.append(len(request.texts))
                return EmbeddingWorkResponse(
                    nonce=request.nonce,
                    vectors=tuple((1.0, *(0.0 for _ in range(383))) for _ in request.texts),
                )
            case WarmupRequest():
                return WarmupResponse(nonce=request.nonce)
            case _:
                raise InferenceUnavailableError


@pytest.mark.anyio
async def test_fast_indexing_preserves_batches_above_sixteen_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in {
        "RUNTIME_PROFILE": "local-fast-v1",
        "MODEL_PROFILE": "qwen25-extractive-small-demo-v3",
        "LLM_ADAPTER": "ollama",
        "LOOPBACK_DEVELOPMENT": "true",
        "AUTH_ORIGIN": "http://127.0.0.1:4173",
        "RELEVANCE_CONFIG_PATH": str(tmp_path / "relevance.json"),
    }.items():
        monkeypatch.setenv("RAG_ACCESS_GUARD_" + key, value)
    runtime = InferenceRuntime()
    worker = BatchWorker()
    runtime.own_model_worker(worker)
    try:
        adapter = IsolatedE5EmbeddingAdapter(tmp_path, runtime=runtime)
        with bind_runtime(runtime):
            vectors = await adapter.embed_passages(tuple(f"Passage {i}" for i in range(17)))
        assert len(vectors) == 17
        assert worker.counts == [16, 1]
    finally:
        await runtime.aclose()
