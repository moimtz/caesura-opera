"""Automatic cuts: the recording followed on its full score, and the places to cut chosen with both."""

from __future__ import annotations

from typing import Any

from caesura_analysis.tasks import register


@register("score_cuts")
def run(inputs: dict[str, Any], report=None) -> dict[str, Any]:
    """{"files": [{path, duration}], "score": {"path"} or null, "language": "it"} -> {"acts": [...], "cast": [...],
    "used_score": true, "bars": [...]}; with "follow": true, only {"bars"}. `report(share, message)` tells how far it is."""
    from caesura_analysis.tasks.score_cuts.auto import auto, show

    return (show if inputs.get("follow") else auto)(inputs, report or (lambda share, message: None))
