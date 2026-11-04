import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from rag_access_guard_api.demo.contracts import DemoRuntime


def payload(directory: Path) -> dict[str, str | int]:
    return {
        "repository_root": str(directory),
        "state_directory": str(directory / "state"),
        "log_directory": str(directory / "logs"),
        "ollama_supervisor_config": str(directory / "supervisor.json"),
    }


def test_old_operator_configuration_retains_standard_runtime(tmp_path: Path) -> None:
    # Given a previously accepted config, when loading, then do not enable model reuse.
    runtime = DemoRuntime.model_validate_json(json.dumps(payload(tmp_path)))
    assert runtime.model_dump()["runtime_profile"] == "standard"


def test_private_operator_configuration_can_select_the_measured_fast_candidate(
    tmp_path: Path,
) -> None:
    # Given an explicit operator selection, when loading, then retain the measured four threads.
    values = payload(tmp_path) | {"runtime_profile": "local-fast-v1", "local_fast_threads": 4}
    runtime = DemoRuntime.model_validate_json(json.dumps(values))
    assert runtime.model_dump()["runtime_profile"] == "local-fast-v1"
    assert runtime.model_dump()["local_fast_threads"] == 4


@pytest.mark.parametrize("threads", [1, 3, 8])
def test_operator_cannot_select_an_unmeasured_thread_count(tmp_path: Path, threads: int) -> None:
    # Given an unsupported candidate, when loading, then reject it instead of silently coercing it.
    values = payload(tmp_path) | {"runtime_profile": "local-fast-v1", "local_fast_threads": threads}
    with pytest.raises(ValidationError):
        _ = DemoRuntime.model_validate_json(json.dumps(values))
