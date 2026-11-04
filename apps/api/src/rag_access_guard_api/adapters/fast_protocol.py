"""Length-bounded private frames for a sequential, nonce-bound model worker."""

from pathlib import Path
from typing import Annotated, BinaryIO, ClassVar, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkRequest, EmbeddingWorkResponse
from rag_access_guard_api.schemas.generation import InferenceUnavailableError
from rag_access_guard_api.schemas.relevance_work import RelevanceWorkRequest, RelevanceWorkResponse

REQUEST_LIMIT: Final = 32 * 1024**2
RESPONSE_LIMIT: Final = 1024**2
HEADER_SIZE: Final = 4


class WarmupRequest(BaseModel):
    """Bind the worker's immutable artifacts before any document-bearing operation."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True, strict=True)
    kind: Literal["warmup"] = "warmup"
    nonce: UUID
    path: Path = Field(repr=False)
    config_path: Path = Field(repr=False)


class WarmupResponse(BaseModel):
    """Acknowledge completed neutral inference, without model or document contents."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True, strict=True)
    kind: Literal["warmup"] = "warmup"
    nonce: UUID
    ready: Literal[True] = True


type Work = Annotated[
    EmbeddingWorkRequest | RelevanceWorkRequest | WarmupRequest, Field(discriminator="kind")
]
WORK: Final = TypeAdapter[Work](Work)


def read_frame(stream: BinaryIO, limit: int) -> bytes | None:
    """Reject oversized or truncated frames before parsing or allocating their bodies."""
    header = stream.read(HEADER_SIZE)
    if not header:
        return None
    size = int.from_bytes(header, "big")
    if len(header) != HEADER_SIZE or not 0 < size <= limit:
        raise InferenceUnavailableError
    data = stream.read(size)
    if len(data) != size:
        raise InferenceUnavailableError
    return data


def write_frame(stream: BinaryIO, raw: bytes, limit: int) -> None:
    """Write one bounded payload without terminating the persistent transport."""
    if not 0 < len(raw) <= limit:
        raise InferenceUnavailableError
    _ = stream.write(len(raw).to_bytes(HEADER_SIZE, "big") + raw)
    stream.flush()


def response_for(
    request: Work, raw: bytes
) -> EmbeddingWorkResponse | RelevanceWorkResponse | WarmupResponse:
    """Accept only the expected response shape and the exact outstanding nonce."""
    match request:
        case EmbeddingWorkRequest():
            result = EmbeddingWorkResponse.model_validate_json(raw)
            if len(result.vectors) != len(request.texts):
                raise InferenceUnavailableError
        case RelevanceWorkRequest():
            result = RelevanceWorkResponse.model_validate_json(raw)
            if len(result.scores) != len(request.texts):
                raise InferenceUnavailableError
        case WarmupRequest():
            result = WarmupResponse.model_validate_json(raw)
    if result.nonce != request.nonce:
        raise InferenceUnavailableError
    return result
