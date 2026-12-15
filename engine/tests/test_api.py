"""Phase 4: the local API (api.md) and the cut edits, with synthetic audio made by ffmpeg."""

import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from caesura_engine.api import create_app
from caesura_engine.audio import tool

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


@pytest.fixture(scope="module")
def wavs(tmp_path_factory):
    d = tmp_path_factory.mktemp("audio")
    for name, secs, freq in (("a.wav", 6, 440), ("b.wav", 4, 220)):
        subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={secs}",
                        str(d / name)], check=True)
    return d


@pytest.fixture
def client():
    return TestClient(create_app())


@pytest.fixture
def opened(client, wavs, tmp_path):
    r = client.post("/projects", json={"folder": str(tmp_path / "W.caesura"), "audio": [str(wavs / "a.wav"), str(wavs / "b.wav")],
                                       "title": "Don Giovanni", "composer": "MOZART, Wolfgang Amadeus"})
    assert r.status_code == 201
    return r.json()["id"], tmp_path


def edit(client, pid, **op):
    rev = client.get(f"/projects/{pid}").json()["revision"]
    return client.post(f"/projects/{pid}/edit", json={"revision": rev, **op})


def sections(project):
    return [(a["index"], n["label"]["value"], s["id"], s["start"]["value"], s["end"]["value"])
            for a in project["acts"] for n in a["numbers"] for s in n["sections"]]


def test_health(client):
    body = client.get("/health").json()
    assert body["ffmpeg"] is True and body["version"]


def test_open_and_unknown(client, opened):
    pid, tmp = opened
    other = TestClient(create_app())  # a new engine process: the project must be opened again
    assert other.get(f"/projects/{pid}").status_code == 404
    r = other.post("/projects/open", json={"folder": str(tmp / "W.caesura")})
    assert r.status_code == 200 and r.json()["id"] == pid
    assert other.post("/projects/open", json={"folder": str(tmp)}).status_code == 404


def test_manual_cutting(client, opened):
    pid, _ = opened
    p = edit(client, pid, op="start_manual").json()
    assert sections(p) == [(1, None, "s1", 0.0, 10.0)]
    p = edit(client, pid, op="split", section="s1", time=2.0).json()
    p = edit(client, pid, op="split", section="s2", time=7.0).json()
    assert sections(p) == [(1, None, "s1", 0.0, 2.0), (1, None, "s2", 2.0, 7.0), (1, None, "s3", 7.0, 10.0)]
    p = edit(client, pid, op="move_cut", section="s2", edge="start", time=2.5).json()
    assert sections(p)[0][4] == 2.5 and sections(p)[1][3] == 2.5  # the neighbour moved too
    p = edit(client, pid, op="set_number", section="s2", label="I").json()
    p = edit(client, pid, op="set_number", section="s3", label="I").json()
    assert [n["label"]["value"] for n in p["acts"][0]["numbers"]] == [None, "I"]  # s2 and s3 share number I
    p = edit(client, pid, op="new_act", section="s3").json()
    assert sections(p) == [(1, None, "s1", 0.0, 2.5), (1, "I", "s2", 2.5, 7.0), (2, "I", "s3", 7.0, 10.0)]
    p = edit(client, pid, op="set_section", section="s1", fields={"kind": "overture"}).json()
    p = edit(client, pid, op="set_section", section="s2",
             fields={"kind": "aria", "incipit": "Notte e giorno faticar", "characters": []}).json()
    p = edit(client, pid, op="set_work", fields={"artist": "KARAJAN, Herbert von", "orchestra": "Berliner Philharmoniker"}).json()
    names = client.get(f"/projects/{pid}/naming").json()
    assert [n["title"] for n in names] == ["Overture", "I. Notte e giorno faticar - Aria", "I."]
    assert names[2]["path"].endswith("/Atto II/I..mp3") and names[2]["warnings"] == ["the section has no incipit yet"]
    assert client.get(f"/projects/{pid}/tags/suggestions").json()["album"] == \
        "Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)"
    p = edit(client, pid, op="merge_next", section="s1").json()
    assert sections(p)[0] == (1, None, "s1", 0.0, 7.0)


def test_bad_edits_and_conflicts(client, opened):
    pid, _ = opened
    edit(client, pid, op="start_manual")
    assert edit(client, pid, op="split", section="s1", time=0.2).status_code == 400  # too close to the start
    assert edit(client, pid, op="split", section="nope", time=3).status_code == 400
    assert edit(client, pid, op="merge_next", section="s1").status_code == 400  # no next section
    assert edit(client, pid, op="fly").json()["error"] == "bad_edit"
    stale = client.post(f"/projects/{pid}/edit", json={"revision": 0, "op": "start_manual"})
    assert stale.status_code == 409


def test_overview_and_tiles(client, opened):
    pid, tmp = opened
    ov = client.get(f"/projects/{pid}/audio/overview").json()
    assert ov["duration"] == pytest.approx(10.0, abs=0.05) and len(ov["rms"]) == 20 and max(ov["rms"]) == 1.0
    for layer in ("spectrogram", "waveform"):
        r = client.get(f"/projects/{pid}/audio/tiles/{layer}/8/0.png")
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert list((tmp / "W.caesura" / "cache" / "tiles").rglob("*.png"))  # cached
    assert client.get(f"/projects/{pid}/audio/tiles/spectrogram/7/0.png").status_code == 400


def test_spectrogram_puts_the_tone_at_its_pitch():
    import numpy as np

    from caesura_engine.views import C1, SPECTRO_ROWS, spectrogram

    rate = 22050
    t = np.arange(rate * 2) / rate
    levels = spectrogram(np.sin(2 * np.pi * 440 * t).astype(np.float32), rate, 16)
    row = int(np.argmax(levels[:, 8]))
    expected = SPECTRO_ROWS - 1 - round(24 * np.log2(440 / C1))  # A4, counted from the top
    assert abs(row - expected) <= 1


def test_export_job(client, opened):
    pid, tmp = opened
    edit(client, pid, op="start_manual")
    edit(client, pid, op="split", section="s1", time=6.0)
    edit(client, pid, op="set_section", section="s1", fields={"kind": "overture"})
    edit(client, pid, op="set_section", section="s2", fields={"incipit": "Notte e giorno"})
    dest = tmp / "lib"
    plan = client.post(f"/projects/{pid}/export", json={"destination": str(dest), "dry_run": True}).json()
    assert [f["action"] for f in plan["files"]] == ["write", "write"] and not dest.exists()
    r = client.post(f"/projects/{pid}/export", json={"destination": str(dest), "dry_run": False})
    assert r.status_code == 202
    job = r.json()["job"]
    for _ in range(100):
        state = client.get(f"/jobs/{job}").json()
        if state["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert state["status"] == "done", state
    assert len(list(dest.rglob("*.mp3"))) == 2
    again = client.post(f"/projects/{pid}/export", json={"destination": str(dest), "dry_run": False})
    assert again.status_code == 400 and again.json()["error"] == "files_exist"


def test_people(client, tmp_path):
    (tmp_path / "CHOPIN, Fryderyk").mkdir()
    r = client.get("/people", params={"q": "Frédéric Chopin", "library": str(tmp_path)}).json()
    assert r["proposal"] == "CHOPIN, Fryderyk"
    assert client.get("/people", params={"q": "chopin", "library": str(tmp_path)}).json()["people"] == ["CHOPIN, Fryderyk"]


def test_cast_and_singer_in_title(client, opened):
    pid, _ = opened
    edit(client, pid, op="start_manual")
    p = edit(client, pid, op="set_cast", cast=[{"name": "Leporello"}, {"name": "Duca", "possessive": "del Duca"}]).json()
    assert p["cast"] == [{"id": "leporello", "name": "Leporello", "lrc_label": "LEPORELLO"},
                         {"id": "duca", "name": "Duca", "lrc_label": "DUCA", "possessive": "del Duca"}]
    edit(client, pid, op="set_number", section="s1", label="IV")
    edit(client, pid, op="set_section", section="s1",
         fields={"kind": "aria", "incipit": "Madamina, il catalogo è questo", "characters": ["leporello"]})
    assert client.get(f"/projects/{pid}/naming").json()[0]["title"] == "IV. Madamina, il catalogo è questo - Aria di Leporello"
    r = edit(client, pid, op="set_cast", cast=[{"name": "Duca"}])
    assert r.status_code == 400  # Leporello is still named by s1


def test_parent_watch_helper():
    import os

    from caesura_engine.api import _alive

    assert _alive(os.getpid())
    assert not _alive(4_000_000)  # no such process
