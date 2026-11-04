"""Model-free framed worker used to exercise native ownership and fault recovery."""

import json
import os
import sys
from pathlib import Path
from threading import Event
from uuid import uuid4

from rag_access_guard_api.adapters.fast_protocol import (
    REQUEST_LIMIT,
    RESPONSE_LIMIT,
    WORK,
    WarmupRequest,
    WarmupResponse,
    read_frame,
    write_frame,
)
from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkResponse

directory = Path(sys.argv[1])
mode = sys.argv[2]
_ = (directory / "root.json").write_text(json.dumps({"pid": os.getpid()}))
while (raw := read_frame(sys.stdin.buffer, REQUEST_LIMIT)) is not None:
    request = WORK.validate_json(raw)
    if isinstance(request, WarmupRequest):
        response = WarmupResponse(nonce=uuid4() if mode == "wrong-nonce" else request.nonce)
    else:
        if mode == "hold":
            (directory / "entered").touch()
            _ = Event().wait(60)
        response = EmbeddingWorkResponse(
            nonce=request.nonce, vectors=((1.0, *(0.0 for _ in range(383))),)
        )
    write_frame(sys.stdout.buffer, response.model_dump_json().encode(), RESPONSE_LIMIT)
