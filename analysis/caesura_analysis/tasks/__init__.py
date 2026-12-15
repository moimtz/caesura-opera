"""Task registry: one sub-package per analysis task.

A task declares its name and a `run(inputs) -> outputs` function; inputs and outputs are the JSON documents
described in `shared/contracts/analysis_tasks.md`. Tasks planned: score_structure, score_text, omr,
chroma_align, lyrics_align, boundary_snap, translate.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

TaskFn = Callable[[dict[str, Any]], dict[str, Any]]

_REGISTRY: dict[str, TaskFn] = {}


def register(name: str) -> Callable[[TaskFn], TaskFn]:
    """Decorator that registers a task under `name`."""

    def wrap(fn: TaskFn) -> TaskFn:
        if name in _REGISTRY:
            raise ValueError(f"task already registered: {name}")
        _REGISTRY[name] = fn
        return fn

    return wrap


def get(name: str) -> TaskFn:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise KeyError(f"unknown task: {name}") from None


def names() -> list[str]:
    return sorted(_REGISTRY)
