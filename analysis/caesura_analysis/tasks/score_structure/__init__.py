"""score_structure: acts, numbers, sections, cast, title and composer read from the full score (see score/)."""

from __future__ import annotations

from typing import Any

from caesura_analysis.tasks import register


@register("score_structure")
def run(inputs: dict[str, Any]) -> dict[str, Any]:
    """{"score": {"path": "<pdf>"}} -> the structure (shared/contracts/analysis_tasks.md)."""
    from caesura_analysis.score import structure

    return structure.run(inputs["score"]["path"])
