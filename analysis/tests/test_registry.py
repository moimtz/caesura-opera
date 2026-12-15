"""Phase 0: the package imports and the task registry works."""

import pytest

from caesura_analysis import CONTRACTS_DIR, tasks


def test_shared_contracts_folder_exists():
    assert CONTRACTS_DIR.is_dir()


def test_register_and_get_a_task():
    @tasks.register("_echo_test")
    def echo(inputs):
        return {"echo": inputs}

    assert "_echo_test" in tasks.names()
    assert tasks.get("_echo_test")({"a": 1}) == {"echo": {"a": 1}}
    with pytest.raises(ValueError):
        tasks.register("_echo_test")(echo)


def test_unknown_task():
    with pytest.raises(KeyError):
        tasks.get("_missing")
