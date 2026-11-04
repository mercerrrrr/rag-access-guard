from pathlib import Path

import pytest
from pydantic import ValidationError
from tests.unit.test_demo_ownership import config_for

from rag_access_guard_api.demo.contracts import DemoRuntime
from rag_access_guard_api.demo.ownership import DemoOwnershipError, validate_target_locator


def test_separate_demo_database_requires_an_explicit_operator_name(tmp_path: Path) -> None:
    # Given a new local target without explicit purpose selection, reject it.
    database = "rag_access_guard_demo_line"
    config = config_for(tmp_path, f"postgresql+psycopg://demo_role:PRIVATE@127.0.0.1/{database}")
    with pytest.raises(DemoOwnershipError):
        _ = validate_target_locator(config)
    # When the operator explicitly selects that name, then accept only that target.
    runtime = DemoRuntime.model_validate(config.runtime.model_dump() | {"database_name": database})
    selected = config.model_copy(update={"runtime": runtime})
    assert validate_target_locator(selected).database == database
    assert config.runtime.model_dump().get("database_name", "rag_access_guard_demo") != database


@pytest.mark.parametrize(
    "name", ["postgres", "production", "rag_access_guard_demo_", "rag_access_guard_demo_a/b"]
)
def test_operator_database_name_rejects_system_or_ambiguous_targets(
    tmp_path: Path, name: str
) -> None:
    # Given an unsafe namespace, when loading operator config, then reject it before SQL.
    original = config_for(tmp_path).runtime
    with pytest.raises(ValidationError):
        _ = DemoRuntime.model_validate(original.model_dump() | {"database_name": name})
