"""Share verified model storage while keeping each tokenizer's complete processing pipeline."""

import json
from hashlib import sha256
from pathlib import Path
from threading import Lock
from typing import ClassVar, Final

from pydantic import BaseModel, ConfigDict, JsonValue
from tokenizers import Tokenizer
from tokenizers.models import Model

ARTIFACT_BYTES: Final = 32 * 1024**2
MODEL_LIMIT: Final = 4
_MODELS: Final[dict[str, Model]] = {}
_LOCK: Final = Lock()


class TokenizerArtifactError(ValueError):
    """The bounded local tokenizer did not match its expected artifact identity."""


class ModelRecipe(BaseModel):
    """Only the complete model definition participates in storage sharing."""

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, strict=True)
    model: dict[str, JsonValue]


def load_shared_tokenizer(path: Path, expected_sha256: str) -> Tokenizer:
    """Verify first; share only identical models, never normalizers or added-token state."""
    with path.open("rb") as stream:
        raw = stream.read(ARTIFACT_BYTES + 1)
    if len(raw) > ARTIFACT_BYTES or sha256(raw).hexdigest() != expected_sha256:
        raise TokenizerArtifactError
    recipe = ModelRecipe.model_validate_json(raw)
    fingerprint = sha256(
        json.dumps(recipe.model, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    del recipe
    native = Tokenizer.from_str(raw.decode("utf-8"))
    with _LOCK:
        shared = _MODELS.get(fingerprint)
        if shared is not None:
            native.model = shared
        elif len(_MODELS) < MODEL_LIMIT:
            _MODELS[fingerprint] = native.model
    native.no_padding()
    native.no_truncation()
    return native
