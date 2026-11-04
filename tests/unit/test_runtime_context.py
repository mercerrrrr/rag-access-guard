from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Event
from uuid import uuid4

import anyio
import pytest
from anyio.to_thread import run_sync

from rag_access_guard_api.adapters import inference_runtime
from rag_access_guard_api.adapters.fast_protocol import WarmupResponse, Work
from rag_access_guard_api.adapters.inference_runtime import (
    InferenceRuntime,
    bind_runtime,
    current_runtime,
)


@pytest.mark.anyio
async def test_executor_work_uses_its_application_owner() -> None:
    runtime = InferenceRuntime()
    try:
        with bind_runtime(runtime):
            observed = await runtime.run_embedding(current_runtime)
        assert observed is runtime
    finally:
        await runtime.aclose()


@dataclass
class CancellationOwner:
    cancelled: Event = field(default_factory=Event)
    ready: bool = True

    def cancel(self) -> None:
        self.cancelled.set()

    def prepare_work(self) -> None:
        self.cancelled.clear()

    def close(self) -> None:
        pass

    def warmup(self) -> None:
        pass

    def perform(self, request: Work) -> WarmupResponse:
        return WarmupResponse(nonce=request.nonce)


def test_idle_reclaim_closes_generation_admission_before_native_cleanup() -> None:
    runtime = InferenceRuntime()
    owner = CancellationOwner()
    runtime.own_model_worker(owner)
    try:
        assert runtime.begin_idle_reclaim(owner)
        assert not runtime.model_available
        with pytest.raises(inference_runtime.InferenceUnavailableError):
            _ = runtime.try_acquire_generation(uuid4())
    finally:
        runtime.close()


def test_model_preparation_prevents_idle_reclamation() -> None:
    runtime = InferenceRuntime()
    owner = CancellationOwner()
    runtime.own_model_worker(owner)
    try:
        with runtime.preparing_models():
            assert not runtime.begin_idle_reclaim(owner)
        assert runtime.begin_idle_reclaim(owner)
    finally:
        runtime.close()


@pytest.mark.anyio
async def test_late_waiter_cancellation_cannot_cancel_the_next_physical_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = InferenceRuntime()
    owner = CancellationOwner()
    runtime.own_model_worker(owner)
    physical_a_done, waiter_a_done = anyio.Event(), anyio.Event()
    hold_observer = anyio.Event()
    entered_b, release_b = Event(), Event()
    calls = 0

    async def gated_observer[T](call: Callable[[], T], *, abandon_on_cancel: bool) -> T:
        nonlocal calls
        calls += 1
        first = calls == 1
        result = await run_sync(call, abandon_on_cancel=abandon_on_cancel)
        if first:
            physical_a_done.set()
            await hold_observer.wait()
        return result

    monkeypatch.setattr(inference_runtime, "run_sync", gated_observer)
    scope_a = anyio.CancelScope()
    results: list[int] = []

    async def request_a() -> None:
        with scope_a:
            _ = await runtime.run_embedding(lambda: 1)
        waiter_a_done.set()

    def work_b() -> int:
        entered_b.set()
        if not release_b.wait(10):
            raise TimeoutError
        return 2

    async def request_b() -> None:
        results.append(await runtime.run_embedding(work_b))

    try:
        async with anyio.create_task_group() as tasks:
            _ = tasks.start_soon(request_a)
            await physical_a_done.wait()
            _ = tasks.start_soon(request_b)
            _ = await run_sync(entered_b.wait)
            scope_a.cancel()
            await waiter_a_done.wait()
            try:
                assert not owner.cancelled.is_set()
            finally:
                release_b.set()
        assert results == [2]
    finally:
        release_b.set()
        await runtime.aclose()
