"""The project file with everything inside, and the corrections of the bars."""

import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from caesura_engine.audio import probe, tool
from caesura_engine.pauses import settle
from caesura_engine.project import bars, container, create, load, read_cover, read_score_map, save, save_score_map
from caesura_engine.project.edit import EditError
from tests.test_api import client, edit, opened, wavs  # noqa: F401 (fixtures)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


@needs_ffmpeg
def test_the_recording_and_the_score_travel_inside(wavs, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CAESURA_CACHE_DIR", str(tmp_path / "cache"))
    place = tmp_path / "given"
    place.mkdir()
    for name in ("a.wav", "b.wav"):
        shutil.copy(wavs / name, place)
    pdf = place / "score.pdf"
    pdf.write_bytes(b"%PDF-1.4 " + bytes(range(256)) * 9000)
    p = create(tmp_path / "W.csra", [place / "a.wav", place / "b.wav"], score=pdf)
    sound = (place / "a.wav").read_bytes()
    assert load(tmp_path / "W.csra")["inputs"]["audio"][0]["path"] == p["inputs"]["audio"][0]["path"]  # the original, while it is there
    shutil.rmtree(place)
    (tmp_path / "other").mkdir()
    moved = shutil.move(tmp_path / "W.csra", tmp_path / "other" / "W.csra")  # alone, as in another computer
    found = load(moved)
    assert open(found["inputs"]["audio"][0]["path"], "rb").read() == sound
    assert open(found["inputs"]["score"]["path"], "rb").read().startswith(b"%PDF-1.4")
    size = moved.stat().st_size
    save(moved, found, found["revision"])  # an edit does not write the recording again
    assert abs(moved.stat().st_size - size) < 100_000 and load(moved)["revision"] == found["revision"] + 1
    without = load(moved)
    del without["inputs"]["score"]
    save(moved, without, without["revision"])
    assert moved.stat().st_size < size - 2_000_000  # a file no longer used leaves its room


@needs_ffmpeg
def test_a_zip_project_becomes_one_with_everything(client, opened, wavs, tmp_path):  # noqa: F811
    _, tmp = opened
    p = load(tmp / "W.csra")
    old = tmp / "old.csra"
    with zipfile.ZipFile(old, "w") as z:
        z.writestr("project.json", json.dumps(p))
        z.writestr("cover.jpg", b"\xff\xd8picture")
        z.writestr("score_map.json", json.dumps({"score": "x", "bars": []}))
    assert load(old) == p and read_cover(old) == ("cover.jpg", b"\xff\xd8picture")  # still read as it is
    r = client.post("/projects/open", json={"path": str(old)})
    assert r.status_code == 200 and r.json()["project"] == p
    assert not container.is_zip(old) and len(container.sizes(old)) == 2
    assert read_cover(old) == ("cover.jpg", b"\xff\xd8picture") and read_score_map(old) == {"score": "x", "bars": []}
    (tmp / "bad.csra").write_bytes(b"PK nothing")
    assert client.post("/projects/open", json={"path": str(tmp / "bad.csra")}).status_code == 400
    (tmp / "bad2.csra").write_bytes(b"not a project at all")
    assert client.post("/projects/open", json={"path": str(tmp / "bad2.csra")}).status_code == 400


@needs_ffmpeg
def test_the_map_is_kept_without_a_new_revision(opened):  # noqa: F811
    _, tmp = opened
    before = load(tmp / "W.csra")["revision"]
    save_score_map(tmp / "W.csra", {"score": "x", "bars": [[0.0, 1, 0, 0, 1, 1]]})
    assert load(tmp / "W.csra")["revision"] == before and read_score_map(tmp / "W.csra")["bars"]


@needs_ffmpeg
def test_a_video_gives_only_its_sound(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESURA_CACHE_DIR", str(tmp_path / "cache"))
    video = tmp_path / "opera.mkv"
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:duration=5", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=5", "-c:a", "flac", "-shortest", str(video)], check=True)
    p = create(tmp_path / "V.csra", [video])
    assert p["inputs"]["audio"][0]["path"].endswith("opera.flac") and abs(p["inputs"]["audio"][0]["duration"] - 5) < 0.2


@needs_ffmpeg
def test_a_cut_made_on_the_score_falls_in_the_pause(tmp_path, client):  # noqa: F811
    sound = tmp_path / "pause.wav"
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=20", "-af",
                    "volume=0:enable='between(t,10,10.6)'", str(sound)], check=True)
    audio = [{"path": str(sound), "duration": 20.0, "offset": 0.0}]
    assert 10.0 <= settle(audio, 11.2) <= 10.6
    assert settle(audio, 5.0) == 5.0  # no pause there: it stays
    pid = client.post("/projects", json={"path": str(tmp_path / "P.csra"), "audio": [str(sound)]}).json()["id"]
    edit(client, pid, op="start_manual")
    p = edit(client, pid, op="split", section="s1", time=9.4, snap=True).json()
    assert 10.0 <= p["acts"][0]["numbers"][0]["sections"][0]["end"]["value"] <= 10.6


def _raw(count=40, heard=lambda k: True):
    """Two seconds each, four on a page."""
    return [[2.0 * k if heard(k) else None, 1 + k // 4, 0.1 + 0.2 * (k % 4), 0.1, 0.3 + 0.2 * (k % 4), 0.4] for k in range(count)]


def _at(k, **more):
    return {"page": 1 + k // 4, "x": 0.2 + 0.2 * (k % 4), "y": 0.2, **more}


def test_a_corrected_bar_takes_its_neighbours_along():
    kept = bars.corrected({"score": "x", "bars": _raw()}, _at(20, op="time", time=43.0))
    row = bars.shown(kept)["bars"]
    times = [b[0] for b in row]
    assert times[20] == 43.0 and row[20][6] == 1 and times == sorted(times)
    assert times[5] == 10.0 and times[35] == 70.0 and 38.0 < times[19] < 43.0  # far ones stay
    kept = bars.corrected(kept, _at(22, op="time", time=44.0))
    assert bars.shown(kept)["bars"][20][0] == 43.0  # a corrected bar does not move again
    with pytest.raises(EditError):
        bars.corrected(kept, _at(21, op="time", time=50.0))  # after the next corrected one
    kept = bars.corrected(bars.corrected(kept, {"op": "undo"}), {"op": "undo"})
    assert [b[0] for b in bars.shown(kept)["bars"]] == [2.0 * k for k in range(40)]


def test_bars_that_were_not_heard_get_a_time_between_two_corrected():
    kept = {"score": "x", "bars": _raw(heard=lambda k: not 10 <= k < 14)}
    kept = bars.corrected(bars.corrected(kept, _at(9, op="time", time=18.5)), _at(14, op="time", time=28.5))
    assert [b[0] for b in bars.shown(kept)["bars"]][9:15] == [18.5, 20.5, 22.5, 24.5, 26.5, 28.5]


def test_barlines_are_added_and_taken_away():
    kept = {"score": "x", "bars": _raw(8)}
    kept = bars.corrected(kept, {"op": "split", "page": 1, "x": 0.4, "y": 0.2})
    rows = bars.shown(kept)["bars"]
    assert len(rows) == 9 and rows[2][0] == 3.0 and (rows[1][4], rows[2][2]) == (0.4, 0.4)
    kept = bars.corrected(kept, {"op": "join", "page": 1, "x": 0.35, "y": 0.2})
    assert len(bars.shown(kept)["bars"]) == 8
    with pytest.raises(EditError):
        bars.corrected(kept, _at(3, op="join"))  # the next one is on another page
    # a new analysis of the same score: what no longer finds its bar is passed over
    assert bars.shown({**kept, "bars": _raw(2)})["bars"][0][0] == 0.0


@needs_ffmpeg
def test_what_the_player_does_not_open_is_converted(client, tmp_path):  # noqa: F811
    for name, codec in (("a.opus", "libopus"), ("b.mp3", "libmp3lame")):
        subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-c:a", codec, str(tmp_path / name)],
                       check=True)
    r = client.post("/projects", json={"path": str(tmp_path / "S.csra"), "audio": [str(tmp_path / "a.opus"), str(tmp_path / "b.mp3")]}).json()
    files = client.get(f"/projects/{r['id']}/audio/playable").json()["files"]
    assert files[0].endswith("playable.flac") and files[1].endswith("b.mp3")
    assert abs(probe(Path(files[0])).duration - r["project"]["inputs"]["audio"][0]["duration"]) < 0.05
