"""Model process lifecycle contract independent of the platform controller."""

from typing import Protocol

from rag_access_guard_api.adapters.fast_protocol import WarmupResponse, Work
from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkResponse
from rag_access_guard_api.schemas.relevance_work import RelevanceWorkResponse


class ModelWorkerOwner(Protocol):
    """Retain physical ownership while exposing only bounded model operations."""

    @property
    def ready(self) -> bool:
        """Return true only after completed neutral warmup."""
        ...

    def cancel(self) -> None:
        """Request cancellation without claiming native exit."""
        ...

    def prepare_work(self) -> None:
        """Register a fresh cancellation signal before physical submission."""
        ...

    def warmup(self) -> None:
        """Prepare pinned local model artifacts."""
        ...

    def close(self) -> None:
        """Stop and confirm the owned process lifetime."""
        ...

    def perform(
        self, request: Work
    ) -> EmbeddingWorkResponse | RelevanceWorkResponse | WarmupResponse:
        """Return only the matched response of one sequential operation."""
        ...
