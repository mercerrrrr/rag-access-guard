from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from rag_access_guard_api.adapters.fast_protocol import (
    WarmupRequest,
    WarmupResponse,
    read_frame,
    response_for,
    write_frame,
)
from rag_access_guard_api.schemas.generation import InferenceUnavailableError


def test_frames_preserve_separate_messages_without_eof() -> None:
    stream = BytesIO()
    write_frame(stream, b"one", 8)
    write_frame(stream, b"two", 8)
    _ = stream.seek(0)
    assert read_frame(stream, 8) == b"one"
    assert read_frame(stream, 8) == b"two"
    assert read_frame(stream, 8) is None


@pytest.mark.parametrize(
    "raw", [b"\x00", b"\x00\x00\x00\x00", b"\x00\x00\x00\x09", b"\x00\x00\x00\x03x"]
)
def test_invalid_frames_are_rejected_before_parsing(raw: bytes) -> None:
    with pytest.raises(InferenceUnavailableError):
        _ = read_frame(BytesIO(raw), 8)


def test_foreign_nonce_cannot_satisfy_current_work(tmp_path: Path) -> None:
    request = WarmupRequest(nonce=uuid4(), path=tmp_path, config_path=tmp_path / "config.json")
    wrong = WarmupResponse(nonce=uuid4())
    with pytest.raises(InferenceUnavailableError):
        _ = response_for(request, wrong.model_dump_json().encode())
    with pytest.raises(ValidationError):
        _ = response_for(
            request, b'{"kind":"warmup","ready":true,"nonce":"bad","answer":"private"}'
        )
