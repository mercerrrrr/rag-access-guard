"""Bind opt-in model reuse and neutral warmup to the existing application runtime."""

from functools import partial
from pathlib import Path
from typing import ClassVar, Literal

import anyio
import httpx2
from anyio.to_thread import run_sync
from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter

from rag_access_guard_api.adapters.fast_process import PersistentModelWorker
from rag_access_guard_api.adapters.inference_runtime import current_runtime
from rag_access_guard_api.adapters.ollama_http import (
    RequestDispatch,
    bounded_request,
    create_client,
)
from rag_access_guard_api.adapters.ollama_supervisor import OllamaSupervisor
from rag_access_guard_api.adapters.tokenizer import release_cached_tokenizer
from rag_access_guard_api.adapters.worker_owner import ModelWorkerOwner
from rag_access_guard_api.config import Settings
from rag_access_guard_api.schemas.generation import GenerationUnavailable, InferenceUnavailableError
from rag_access_guard_api.services.model_profiles import get_model_profile


class WarmModelReply(BaseModel):
    """Only completion of neutral warmup is relevant; no output is released."""

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, strict=True)
    done: Literal[True]


def get_worker(settings: Settings) -> ModelWorkerOwner:
    """Resolve one runtime-owned worker using only validated operator paths."""
    runtime = current_runtime()
    worker = runtime.model_worker
    if worker is None:
        if settings.relevance_config_path is None:
            raise InferenceUnavailableError
        import os  # noqa: PLC0415 -- operator environment, never client routing.

        from rag_access_guard_api.adapters.tokenizer import MODEL_REVISION  # noqa: PLC0415

        path = Path(os.environ.get("RAG_ACCESS_GUARD_MODEL_PATH", f".cache/e5/{MODEL_REVISION}"))
        worker = PersistentModelWorker(runtime, path, settings.relevance_config_path)
        try:
            runtime.own_model_worker(worker)
        except InferenceUnavailableError:
            worker.close()
            raise
    return worker


async def warm_fast(settings: Settings, supervisor: OllamaSupervisor | None) -> None:
    """Exercise neutral input before marking the fast model bundle ready."""
    if supervisor is None:
        raise InferenceUnavailableError
    runtime = current_runtime()
    with runtime.preparing_models():
        await _warm_bundle(settings, supervisor)
        runtime.set_model_available(available=True)


async def _warm_bundle(settings: Settings, supervisor: OllamaSupervisor) -> None:
    runtime = current_runtime()
    worker = get_worker(settings)
    await runtime.run_embedding(worker.warmup)
    await run_sync(release_cached_tokenizer)
    profile = get_model_profile(settings.model_profile)
    options = dict(profile.options())
    options.update(num_predict=1, num_thread=settings.local_fast_threads)
    with supervisor.hold_containment():
        claim = await run_sync(supervisor.begin_inference)
        try:
            async with create_client(settings.ollama_base_url) as client:
                raw = await bounded_request(
                    client,
                    "/api/chat",
                    dispatch=RequestDispatch(),
                    payload=TypeAdapter[JsonValue](JsonValue).validate_python(
                        {
                            "model": profile.manifest.model_name,
                            "stream": False,
                            "keep_alive": 300,
                            "options": options,
                            "messages": [{"role": "user", "content": "Подготовка. Ответьте OK."}],
                        }
                    ),
                )
            _ = WarmModelReply.model_validate_json(raw)
            await run_sync(partial(supervisor.complete_inference, claim))
        except (
            OSError,
            ValueError,
            InferenceUnavailableError,
            GenerationUnavailable,
            httpx2.HTTPError,
        ):
            await run_sync(supervisor.stop)
            raise InferenceUnavailableError from None
        except anyio.get_cancelled_exc_class():
            with anyio.CancelScope(shield=True):
                await run_sync(supervisor.stop)
            raise
