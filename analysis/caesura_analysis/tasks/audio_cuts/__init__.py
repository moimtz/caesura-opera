"""Automatic cuts from the audio alone: candidates (dips, applause ends, novelty) chosen by a trained ranker."""

from __future__ import annotations

from typing import Any

from caesura_analysis.tasks import register


@register("audio_cuts")
def run(inputs: dict[str, Any]) -> dict[str, Any]:
    """{"files": [{path, duration, offset}]} -> {"cuts": [{"time", "confidence"}], "model": [...]}"""
    from caesura_analysis.tasks.audio_cuts.ranker import Model
    from caesura_analysis.tasks.audio_cuts.train import model_path, predict

    path = model_path()
    if not path.exists():
        raise FileNotFoundError("no trained model yet: run  python -m caesura_analysis train")
    model = Model.load(path)
    cuts = predict(model, inputs["files"])
    return {"cuts": [{"time": round(t, 3), "confidence": round(s, 3)} for t, s in cuts], "model": model.trained_on}
