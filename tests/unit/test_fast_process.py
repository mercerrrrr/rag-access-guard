import sys
from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import uuid4

import anyio
import psutil
import pytest
from anyio.to_thread import run_sync
from pydantic import TypeAdapter

from rag_access_guard_api.adapters import fast_process
from rag_access_guard_api.adapters.e5_process import (
    EmbeddingProcessUncertainError,
    confirm_worker_exit,
)
from rag_access_guard_api.adapters.embedding_child import EmbeddingChild
from rag_access_guard_api.adapters.fast_process import PersistentModelWorker
from rag_access_guard_api.adapters.fast_protocol import Work
from rag_access_guard_api.adapters.inference_runtime import InferenceRuntime
from rag_access_guard_api.adapters.ollama_job import WindowsJob
from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkRequest, EmbeddingWorkResponse
from rag_access_guard_api.schemas.generation import InferenceUnavailableError

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Native Windows containment")


def process_id(directory: Path) -> int:
    return TypeAdapter[dict[str, int]](dict[str, int]).validate_json(
        (directory / "root.json").read_bytes()
    )["pid"]


def configure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str = "normal"
) -> tuple[InferenceRuntime, PersistentModelWorker]:
    helper = Path(__file__).parents[1] / "helpers/controlled_fast_worker.py"
    monkeypatch.setattr(fast_process, "under_idle_pressure", lambda: False, raising=False)
    monkeypatch.setattr(
        fast_process, "worker_command", lambda: (sys.executable, str(helper), str(tmp_path), mode)
    )
    runtime = InferenceRuntime()
    worker = PersistentModelWorker(runtime, tmp_path, tmp_path / "relevance.json")
    runtime.own_model_worker(worker)
    return runtime, worker


def test_idle_memory_pressure_reclaims_only_the_owned_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given an idle ready worker with a five-minute TTL.
    runtime, worker = configure(tmp_path, monkeypatch)
    try:
        worker.warmup()
        pid = process_id(tmp_path)
        # When memory pressure arrives, then exit is confirmed without waiting for the TTL.
        monkeypatch.setattr(fast_process, "under_idle_pressure", lambda: True, raising=False)
        wait_until(lambda: not psutil.pid_exists(pid))
        assert not worker.ready
    finally:
        runtime.close()


def test_idle_pressure_does_not_interrupt_an_admitted_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Given a ready worker belonging to an admitted generation.
    runtime, worker = configure(tmp_path, monkeypatch)
    observed = Event()
    observations: list[bool] = []

    def pressure() -> bool:
        observations.append(True)
        if len(observations) >= 2:
            observed.set()
        return True

    try:
        worker.warmup()
        pid = process_id(tmp_path)
        _ = runtime.try_acquire_generation(uuid4())
        monkeypatch.setattr(fast_process, "under_idle_pressure", pressure)
        # When pressure is observed during generation, then retain the worker until release.
        assert observed.wait(10)
        assert psutil.pid_exists(pid)
        assert worker.ready
        runtime.release_generation()
        wait_until(lambda: not psutil.pid_exists(pid))
        assert not worker.ready
    finally:
        runtime.release_generation()
        runtime.close()


def wait_until(call: Callable[[], bool]) -> None:
    deadline = monotonic() + 10
    while not call():
        if monotonic() > deadline:
            raise TimeoutError
        _ = Event().wait(0.01)


def test_worker_reuses_process_and_exits_on_owner_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch)
    try:
        worker.warmup()
        pid = process_id(tmp_path)
        for _ in range(2):
            _ = worker.perform(
                EmbeddingWorkRequest(nonce=uuid4(), path=tmp_path, texts=("PRIVATE",), kind="query")
            )
            assert process_id(tmp_path) == pid
        assert worker.ready
    finally:
        runtime.close()
    assert not psutil.pid_exists(pid)


def test_bad_nonce_terminates_worker_before_next_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch, "wrong-nonce")
    try:
        with pytest.raises(InferenceUnavailableError):
            worker.warmup()
        pid = process_id(tmp_path)
        assert not psutil.pid_exists(pid)
        assert not worker.ready
    finally:
        runtime.close()


def test_idle_reclaims_process_and_next_warmup_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch)
    try:
        worker.warmup()
        pid = process_id(tmp_path)
        monkeypatch.setattr(fast_process, "IDLE_SECONDS", 0)
        wait_until(lambda: not psutil.pid_exists(pid))
        assert not worker.ready
        monkeypatch.setattr(fast_process, "IDLE_SECONDS", 300)
        worker.warmup()
        assert worker.ready
    finally:
        runtime.close()


@pytest.mark.anyio
async def test_cancelled_work_exits_before_capacity_is_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch, "hold")
    try:
        await run_sync(worker.warmup)
        pid = process_id(tmp_path)
        request = EmbeddingWorkRequest(
            nonce=uuid4(), path=tmp_path, texts=("PRIVATE",), kind="query"
        )

        async def compute() -> None:
            _ = await runtime.run_embedding(lambda: worker.perform(request))

        async with anyio.create_task_group() as tasks:
            _ = tasks.start_soon(compute)
            await run_sync(wait_until, (tmp_path / "entered").exists)
            tasks.cancel_scope.cancel()
        await run_sync(wait_until, lambda: runtime.snapshot().embeddings != "busy")
        assert not psutil.pid_exists(pid)
        assert not worker.ready
    finally:
        await runtime.aclose()


@pytest.mark.anyio
async def test_cancellation_before_perform_cannot_start_new_native_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch, "hold")
    entered, release = Event(), Event()
    try:
        await run_sync(worker.warmup)
        request = EmbeddingWorkRequest(
            nonce=uuid4(), path=tmp_path, texts=("PRIVATE",), kind="query"
        )

        def delayed() -> None:
            entered.set()
            if not release.wait(10):
                raise TimeoutError
            _ = worker.perform(request)

        async def compute() -> None:
            await runtime.run_embedding(delayed)

        async with anyio.create_task_group() as tasks:
            _ = tasks.start_soon(compute)
            _ = await run_sync(entered.wait)
            tasks.cancel_scope.cancel()
        release.set()
        await run_sync(wait_until, lambda: runtime.snapshot().embeddings != "busy")
        assert not (tmp_path / "entered").exists()
    finally:
        release.set()
        await runtime.aclose()


def test_uncertain_exit_permanently_quarantines_owner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch)
    worker.warmup()
    pid = process_id(tmp_path)
    original = confirm_worker_exit

    def broken_wire(request: Work) -> EmbeddingWorkResponse:
        del request
        raise InferenceUnavailableError

    def uncertain(job: WindowsJob, child: EmbeddingChild) -> None:
        del job, child
        raise EmbeddingProcessUncertainError

    monkeypatch.setattr(worker, "_exchange", broken_wire)
    monkeypatch.setattr(fast_process, "confirm_worker_exit", uncertain)
    request = EmbeddingWorkRequest(nonce=uuid4(), path=tmp_path, texts=("PRIVATE",), kind="query")
    try:
        with pytest.raises(EmbeddingProcessUncertainError):
            _ = worker.perform(request)
        with pytest.raises(InferenceUnavailableError):
            _ = worker.perform(request)
        assert not worker.ready
    finally:
        monkeypatch.setattr(fast_process, "confirm_worker_exit", original)
        with pytest.raises(InferenceUnavailableError):
            runtime.close()
    assert not psutil.pid_exists(pid)


def test_valid_response_after_deadline_is_not_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, worker = configure(tmp_path, monkeypatch)
    worker.warmup()
    pid = process_id(tmp_path)
    request = EmbeddingWorkRequest(nonce=uuid4(), path=tmp_path, texts=("PRIVATE",), kind="query")
    response = EmbeddingWorkResponse(
        nonce=request.nonce, vectors=((1.0, *(0.0 for _ in range(383))),)
    )

    def late_reply(work: Work) -> EmbeddingWorkResponse:
        del work
        return response

    monkeypatch.setattr(worker, "_exchange", late_reply)
    monkeypatch.setattr(fast_process, "WORK_SECONDS", -1)
    try:
        with pytest.raises(InferenceUnavailableError):
            _ = worker.perform(request)
        assert not psutil.pid_exists(pid)
    finally:
        runtime.close()
