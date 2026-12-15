"""The reference (tracks cut by hand -> true cuts) and the metrics."""

import shutil
import subprocess

import pytest

from caesura_analysis.audio import tool
from caesura_analysis.evaluation import metrics, reference


def test_metrics_perfect_and_shifted():
    true = [10.0, 20.0, 30.0]
    assert metrics.evaluate(true, true)["median_error"] == 0
    assert metrics.evaluate(true, true)["f@0.5"] == 1.0
    shifted = metrics.evaluate(true, [10.4, 21.0, 35.0])
    assert shifted["median_error"] == pytest.approx(1.0)
    assert shifted["within_1s"] == pytest.approx(2 / 3)
    assert shifted["recall@0.5"] == pytest.approx(1 / 3) and shifted["recall@3.0"] == pytest.approx(2 / 3)


def test_metrics_extra_and_missing_cuts():
    m = metrics.evaluate([10.0, 20.0], [10.0, 15.0, 20.0, 25.0])
    assert m["recall@0.5"] == 1.0 and m["precision@0.5"] == 0.5
    assert metrics.evaluate([10.0], [])["within_3s"] == 0.0


def test_one_proposed_cut_counts_once():
    assert metrics.hits([10.0, 10.4], [10.2], 0.5) == 1


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_reference_from_a_work_folder(tmp_path):
    from mutagen.id3 import ID3, TIT2, TRCK

    work = tmp_path / "Don Giovanni"
    for act, name, track, secs in (("Atto I", "a.mp3", 1, 2), ("Atto I", "b.mp3", 2, 3), ("Atto II", "c.mp3", 3, 1)):
        (work / act).mkdir(parents=True, exist_ok=True)
        path = work / act / name
        subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", f"sine=duration={secs}", str(path)], check=True)
        tags = ID3()
        tags.add(TIT2(encoding=3, text=f"T{track}"))
        tags.add(TRCK(encoding=3, text=str(track)))
        tags.save(path)
    r = reference.build(work)
    assert [s["act"] for s in r["sections"]] == ["Atto I", "Atto I", "Atto II"]
    assert reference.cuts(r) == pytest.approx([2.0, 5.0], abs=0.1)
    assert r["duration"] == pytest.approx(6.0, abs=0.15)
