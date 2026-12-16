"""Cuts copied from another recording of the same work that is already cut: its sections are found in the new one."""

from __future__ import annotations

from typing import Any

from caesura_analysis.tasks import register


@register("template_cuts")
def run(inputs: dict[str, Any]) -> dict[str, Any]:
    """{"template": {"files": [...], "sections": [{"title", "start", "end"}]}, "files": [{path, duration}]} ->
    {"sections": [{"title", "start", "end", "confidence", "found"}], "extra": [{"start", "end"}], "shift": 0}"""
    from caesura_analysis.tasks.template_cuts.transfer import transfer

    return transfer(inputs["template"], inputs["files"])
