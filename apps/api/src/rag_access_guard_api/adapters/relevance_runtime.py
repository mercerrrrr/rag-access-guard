"""Local-only relevance execution, imported by the contained worker on Windows."""

import gc
from pathlib import Path
from typing import TYPE_CHECKING

from tokenizers import Tokenizer

from rag_access_guard_api.adapters.tokenizer_models import (
    TokenizerArtifactError,
    load_shared_tokenizer,
)
from rag_access_guard_api.schemas.generation import GenerationUnavailable
from rag_access_guard_api.schemas.relevance_config import (
    PAIR_LIMIT,
    SESSION_INTER_THREADS,
    SESSION_THREADS,
    TOKENIZER_SHA256,
    load_relevance_config,
    verify_relevance_artifacts,
)

if TYPE_CHECKING:
    import onnxruntime as ort


def _pair_score(session: "ort.InferenceSession", ids: tuple[int, ...]) -> float:
    """Accept only the graph's one finite scalar output for a complete input pair."""
    import numpy as np  # noqa: PLC0415 -- no NumPy allocation in disabled API modes.

    output = session.run(
        ["logits"],
        {
            "input_ids": np.asarray([ids], dtype=np.int64),
            "attention_mask": np.ones((1, len(ids)), dtype=np.int64),
        },
    )
    if len(output) != 1 or output[0].shape != (1, 1) or output[0].dtype != np.float32:
        raise GenerationUnavailable
    return float(output[0][0, 0])


def _native_errors() -> tuple[type[Exception], ...]:
    """Resolve only the known ONNX execution errors after the runtime was loaded."""
    from onnxruntime.capi.onnxruntime_pybind11_state import (  # noqa: PLC0415
        EPFail,
        Fail,
        InvalidArgument,
        InvalidGraph,
        InvalidProtobuf,
        NoSuchFile,
        RuntimeException,
    )
    from onnxruntime.capi.onnxruntime_pybind11_state import (  # noqa: PLC0415
        NotImplemented as RuntimeNotImplemented,
    )

    return (
        EPFail,
        Fail,
        InvalidArgument,
        InvalidGraph,
        InvalidProtobuf,
        NoSuchFile,
        RuntimeException,
        RuntimeNotImplemented,
    )


class RelevanceRuntime:
    """Retain verified artifacts and one CPU session, never questions or passage results."""

    def __init__(self, path: Path, *, share_tokenizer_model: bool = False) -> None:
        """Verify the pinned graph before constructing a reusable native session."""
        import onnxruntime as ort  # noqa: PLC0415 -- only the owned model worker loads ONNX.

        config = load_relevance_config(path)
        verify_relevance_artifacts(config)
        tokenizer_path = config.model_path / "tokenizer.json"
        try:
            self.tokenizer: Tokenizer = (
                load_shared_tokenizer(tokenizer_path, TOKENIZER_SHA256)
                if share_tokenizer_model
                else Tokenizer.from_file(str(tokenizer_path))
            )
        except TokenizerArtifactError:
            raise GenerationUnavailable from None
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        options = ort.SessionOptions()
        options.intra_op_num_threads = SESSION_THREADS
        options.inter_op_num_threads = SESSION_INTER_THREADS
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        try:
            self.session: ort.InferenceSession = ort.InferenceSession(
                str(config.model_path / "onnx/model_quint8_avx2.onnx"),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except _native_errors():
            raise GenerationUnavailable from None
        if {node.name for node in self.session.get_inputs()} != {"input_ids", "attention_mask"}:
            raise GenerationUnavailable

    def score(self, question: str, texts: tuple[str, ...]) -> tuple[float, ...]:
        """Compute the same bounded scores without retaining data between requests."""
        pairs = tuple(tuple(self.tokenizer.encode(question, text).ids) for text in texts)
        if any(len(ids) > PAIR_LIMIT for ids in pairs):
            raise GenerationUnavailable
        try:
            return tuple(_pair_score(self.session, ids) for ids in pairs)
        except _native_errors():
            raise GenerationUnavailable from None


def score_local(path: Path, question: str, texts: tuple[str, ...]) -> tuple[float, ...]:
    """Keep the original isolated execution transient outside the opt-in fast worker."""
    runtime = RelevanceRuntime(path)
    try:
        return runtime.score(question, texts)
    finally:
        del runtime
        _ = gc.collect()
