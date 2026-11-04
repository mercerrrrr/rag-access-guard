"""Own one persistent worker with bounded work, cancellation and verified physical exit."""

import sys
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import TYPE_CHECKING, ClassVar, Final
from uuid import uuid4

import psutil
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rag_access_guard_api.adapters.e5_process import (
    EmbeddingProcessUncertainError,
    confirm_worker_exit,
)
from rag_access_guard_api.adapters.embedding_child import EmbeddingChild, spawn_contained
from rag_access_guard_api.adapters.fast_protocol import (
    REQUEST_LIMIT,
    RESPONSE_LIMIT,
    WarmupRequest,
    WarmupResponse,
    Work,
    read_frame,
    response_for,
    write_frame,
)
from rag_access_guard_api.adapters.ollama_job import WindowsJob
from rag_access_guard_api.schemas.embedding_work import EmbeddingWorkResponse
from rag_access_guard_api.schemas.generation import InferenceUnavailableError
from rag_access_guard_api.schemas.relevance_work import RelevanceWorkResponse

if TYPE_CHECKING:
    from rag_access_guard_api.adapters.inference_runtime import InferenceRuntime

IDLE_SECONDS: Final = 300
WORK_SECONDS: Final = 60
IDLE_HEADROOM_BYTES: Final = 1792 * 1024**2


class IdleMemoryReading(BaseModel):
    """Parse only numeric availability before deciding whether to retain an optional cache."""

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, strict=True)
    available: int = Field(ge=0)


def under_idle_pressure() -> bool:
    """Reclaim an optional cache before the operator's unchanged live memory floor."""
    try:
        reading = IdleMemoryReading.model_validate(psutil.virtual_memory(), from_attributes=True)
    except (OSError, ValidationError):
        return True
    return reading.available < IDLE_HEADROOM_BYTES


@dataclass(frozen=True, slots=True)
class WorkerOwner:
    """Retain native process and containment handles until exit is verified."""

    job: WindowsJob
    child: EmbeddingChild


def worker_command() -> tuple[str, ...]:
    """Use only the installed model worker, with no operator-supplied commands."""
    return (sys.executable, "-m", "rag_access_guard_api.adapters.fast_worker")


class PersistentModelWorker:
    """Serialize native work; the watcher can stop it without acquiring the work lock."""

    def __init__(self, runtime: "InferenceRuntime", path: Path, relevance: Path) -> None:
        """Bind immutable operator paths without spawning or loading a model yet."""
        self.runtime: InferenceRuntime = runtime
        self.path: Path = path.resolve()
        self.relevance: Path = relevance.resolve()
        self._work_lock: Lock = Lock()
        self._state_lock: Lock = Lock()
        self._owner: WorkerOwner | None = None
        self._ready: Event = Event()
        self._cancel: Event = Event()
        self._finished: Event = Event()
        self._active: bool = False
        self._deadline: float = 0
        self._last_used: float = monotonic()
        self._failed: bool = False
        self._closed: bool = False
        self._watcher: Thread = Thread(target=self._watch, daemon=True, name="rag-fast-owner")
        self._watcher.start()

    @property
    def ready(self) -> bool:
        """Report completed neutral warmup, never simply the existence of a process."""
        return self._ready.is_set()

    def cancel(self) -> None:
        """Ask the watcher to terminate this owner's active native operation."""
        self._cancel.set()
        self._ready.clear()

    def prepare_work(self) -> None:
        """Reset only before submission while the application admission lock is held."""
        if self._closed or self._failed:
            raise InferenceUnavailableError
        self._cancel.clear()

    def warmup(self) -> None:
        """Load and exercise neutral input before publishing readiness."""
        request = WarmupRequest(nonce=uuid4(), path=self.path, config_path=self.relevance)
        _ = self.perform(request)

    def _start(self) -> None:
        job = WindowsJob(f"Local\\rag-fast-{uuid4()}", create=True, kill_on_close=True)
        try:
            child = spawn_contained(worker_command(), job.creation_handle())
        except OSError:
            job.close()
            raise
        with self._state_lock:
            self._owner = WorkerOwner(job, child)
        if (
            not job.contains(child.pid)
            or Path(psutil.Process(child.pid).exe()).resolve() != Path(sys.executable).resolve()
        ):
            raise InferenceUnavailableError
        psutil.Process(child.pid).resume()

    def _exchange(
        self, request: Work
    ) -> EmbeddingWorkResponse | RelevanceWorkResponse | WarmupResponse:
        owner = self._owner
        if owner is None:
            raise InferenceUnavailableError
        write_frame(owner.child.stdin, request.model_dump_json().encode(), REQUEST_LIMIT)
        raw = read_frame(owner.child.stdout, RESPONSE_LIMIT)
        if raw is None:
            raise InferenceUnavailableError
        return response_for(request, raw)

    def perform(
        self, request: Work
    ) -> EmbeddingWorkResponse | RelevanceWorkResponse | WarmupResponse:
        """Keep admission held through physical recovery after any transport/protocol failure."""
        with self._work_lock:
            if self._closed or self._failed or self.runtime.closed:
                raise InferenceUnavailableError
            if self._owner is not None and self._owner.child.poll() is not None:
                self._stop_locked()
            if self._cancel.is_set():
                self._stop_locked()
                raise InferenceUnavailableError
            with self._state_lock:
                self._active = True
                self._deadline = monotonic() + WORK_SECONDS
            try:
                if self._owner is None:
                    self._start()
                    warm = WarmupRequest(nonce=uuid4(), path=self.path, config_path=self.relevance)
                    result = self._exchange(warm)
                    self._ready.set()
                if isinstance(request, WarmupRequest):
                    self._require_binding(request)
                    result = WarmupResponse(nonce=request.nonce)
                else:
                    result = self._exchange(request)
                self._require_completed()
            except (OSError, psutil.Error, ValueError, ValidationError, InferenceUnavailableError):
                self._ready.clear()
                self._stop_locked()
                raise InferenceUnavailableError from None
            else:
                return result
            finally:
                with self._state_lock:
                    self._active = False
                    self._last_used = monotonic()

    def _require_binding(self, request: WarmupRequest) -> None:
        if request.path.resolve() != self.path or request.config_path.resolve() != self.relevance:
            raise InferenceUnavailableError

    def _require_completed(self) -> None:
        if self._cancel.is_set() or self.runtime.closed or monotonic() >= self._deadline:
            raise InferenceUnavailableError

    def _stop_locked(self) -> None:
        with self._state_lock:
            owner = self._owner
            if owner is None:
                return
            self._ready.clear()
            try:
                confirm_worker_exit(owner.job, owner.child)
            except (OSError, RuntimeError, EmbeddingProcessUncertainError):
                self._failed = True
                raise
            owner.child.close()
            self._owner = None

    def _watch(self) -> None:
        """Enforce work deadlines and reclaim idle resources without touching other processes."""
        while not self._finished.wait(0.05):
            with self._state_lock:
                owner, active = self._owner, self._active
                expired = monotonic() >= self._deadline
                idle = monotonic() - self._last_used >= IDLE_SECONDS
                dead = owner is not None and owner.child.poll() is not None
                if dead:
                    self._ready.clear()
                if (
                    owner is not None
                    and not dead
                    and active
                    and (self._cancel.is_set() or expired or self.runtime.closed)
                ):
                    self._ready.clear()
                    try:
                        owner.job.terminate()
                    except OSError:
                        self._failed = True
            reclaim_idle = owner is not None and not active and (idle or under_idle_pressure())
            if (
                not active
                and (reclaim_idle or self._cancel.is_set())
                and self._work_lock.acquire(blocking=False)
            ):
                try:
                    if self._cancel.is_set() or self.runtime.begin_idle_reclaim(self):
                        self._stop_locked()
                finally:
                    self._work_lock.release()

    def close(self) -> None:
        """Stop the owned child and watcher; failure never proves successful cleanup."""
        self._closed = True
        self.cancel()
        try:
            with self._work_lock:
                self._stop_locked()
        finally:
            self._finished.set()
            self._watcher.join(timeout=5)
        if self._watcher.is_alive() or self._failed:
            raise InferenceUnavailableError
