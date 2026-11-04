"""Reuse only model artifacts in a sequential, privately contained worker."""

import sys
from typing import assert_never

from pydantic import ValidationError

from rag_access_guard_api.adapters.e5_runtime import E5Runtime
from rag_access_guard_api.adapters.fast_protocol import (
    REQUEST_LIMIT,
    RESPONSE_LIMIT,
    WORK,
    WarmupRequest,
    WarmupResponse,
    read_frame,
    write_frame,
)
from rag_access_guard_api.adapters.relevance_runtime import RelevanceRuntime
from rag_access_guard_api.schemas.embedding_vectors import EmbeddingError
from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkRequest, EmbeddingWorkResponse
from rag_access_guard_api.schemas.generation import GenerationUnavailable, InferenceUnavailableError
from rag_access_guard_api.schemas.relevance_work import RelevanceWorkRequest, RelevanceWorkResponse


def serve() -> None:
    """Require artifact binding first and never carry documents into the next iteration."""
    raw = read_frame(sys.stdin.buffer, REQUEST_LIMIT)
    if raw is None:
        return
    bound = WORK.validate_json(raw)
    if (
        not isinstance(bound, WarmupRequest)
        or not bound.path.is_absolute()
        or not bound.config_path.is_absolute()
    ):
        raise InferenceUnavailableError
    embedder = E5Runtime(bound.path, share_tokenizer_model=True)
    scorer = RelevanceRuntime(bound.config_path, share_tokenizer_model=True)
    _ = embedder.encode(("Подготовка поиска",), "query")
    _ = scorer.score("Подготовка", ("Техническая подготовка поиска.",))
    write_frame(
        sys.stdout.buffer,
        WarmupResponse(nonce=bound.nonce).model_dump_json().encode(),
        RESPONSE_LIMIT,
    )
    while (raw := read_frame(sys.stdin.buffer, REQUEST_LIMIT)) is not None:
        request = WORK.validate_json(raw)
        match request:
            case EmbeddingWorkRequest():
                if request.path != bound.path:
                    raise InferenceUnavailableError
                vectors = embedder.encode(request.texts, request.kind)
                response = EmbeddingWorkResponse(nonce=request.nonce, vectors=vectors)
            case RelevanceWorkRequest():
                if request.config_path != bound.config_path:
                    raise InferenceUnavailableError
                scores = scorer.score(request.question, request.texts)
                response = RelevanceWorkResponse(nonce=request.nonce, scores=scores)
            case WarmupRequest():
                raise InferenceUnavailableError
            case _:
                assert_never(request)
        write_frame(sys.stdout.buffer, response.model_dump_json().encode(), RESPONSE_LIMIT)
        del request, response, raw


def main() -> int:
    """Close the process on protocol faults without emitting data or tracebacks."""
    try:
        serve()
    except (
        EmbeddingError,
        GenerationUnavailable,
        InferenceUnavailableError,
        OSError,
        RuntimeError,
        ValueError,
        ImportError,
        ValidationError,
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
