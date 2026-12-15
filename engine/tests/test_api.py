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
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CAESURA_CACHE_DIR", str(tmp_path / "cache"))
    return TestClient(create_app())


@pytest.fixture
def opened(client, wavs, tmp_path):
    r = client.post("/projects", json={"path": str(tmp_path / "W.csra"), "audio": [str(wavs / "a.wav"), str(wavs / "b.wav")],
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
    r = other.post("/projects/open", json={"path": str(tmp / "W.csra")})
    assert r.status_code == 200 and r.json()["id"] == pid
    assert other.post("/projects/open", json={"path": str(tmp / "missing.csra")}).status_code == 404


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
    assert list((tmp / "cache" / "tiles").rglob("*.png"))  # cached in the user's cache, not in the project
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


@pytest.fixture(scope="module")
def tagged(tmp_path_factory):
    """An MP3 with library-style tags and an embedded cover."""
    from mutagen.id3 import APIC, ID3, TALB, TCOM, TPE1

    d = tmp_path_factory.mktemp("tagged")
    mp3 = d / "01.mp3"
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=duration=3", str(mp3)], check=True)
    jpg = d / "c.jpg"
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=8x8", "-frames:v", "1", str(jpg)], check=True)
    tags = ID3()
    tags.add(TALB(encoding=3, text="Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)"))
    tags.add(TCOM(encoding=3, text="Wolfgang Amadeus Mozart"))
    tags.add(TPE1(encoding=3, text="Herbert von Karajan"))
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=jpg.read_bytes()))
    tags.save(mp3)
    return mp3


def test_inspect_reads_tags_cover_and_suggests_library_forms(client, tagged, tmp_path):
    (tmp_path / "MOZART, Wolfgang Amadeus").mkdir()
    r = client.post("/inspect", json={"audio": [str(tagged)], "library": str(tmp_path)}).json()
    assert r["values"] == {"title": "Don Giovanni", "composer": "Wolfgang Amadeus Mozart", "artist": "Herbert von Karajan",
                           "orchestra": "Berliner Philharmoniker",
                           "album": "Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)"}
    assert r["suggestions"] == {"composer": "MOZART, Wolfgang Amadeus", "artist": "KARAJAN, Herbert von"}
    assert r["duration"] == pytest.approx(3.0, abs=0.1)
    assert r["cover"] and open(r["cover"], "rb").read()[:2] == b"\xff\xd8"  # a JPEG


def test_create_copies_the_cover_and_keeps_artist(client, tagged, tmp_path):
    cover = client.post("/inspect", json={"audio": [str(tagged)]}).json()["cover"]
    path = tmp_path / "DG.csra"
    r = client.post("/projects", json={"path": str(path), "audio": [str(tagged)], "cover": cover,
                                       "artist": "KARAJAN, Herbert von", "orchestra": "Berliner Philharmoniker"})
    p = r.json()["project"]
    assert p["inputs"]["cover"] == {"path": "cover.jpg", "sha256": p["inputs"]["cover"]["sha256"], "embedded": True}
    pid = r.json()["id"]
    got = client.get(f"/projects/{pid}/cover")
    assert got.status_code == 200 and got.content[:2] == b"\xff\xd8"
    assert p["tags"]["artist"]["value"] == "KARAJAN, Herbert von"


def test_singers_by_name_join_the_cast(client, opened):
    pid, _ = opened
    edit(client, pid, op="start_manual")
    p = edit(client, pid, op="set_singers", section="s1", names=["Rigoletto", " Gilda ", ""]).json()
    assert [c["id"] for c in p["cast"]] == ["rigoletto", "gilda"]
    assert p["acts"][0]["numbers"][0]["sections"][0]["characters"]["value"] == ["rigoletto", "gilda"]
    p = edit(client, pid, op="set_singers", section="s1", names=["rigoletto"]).json()
    assert len(p["cast"]) == 2  # the same character, not a new one


def test_far_zoom_tile(client, opened):
    pid, _ = opened
    r = client.get(f"/projects/{pid}/audio/tiles/spectrogram/600/0.png")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"


def test_change_and_remove_cover(client, opened, tagged):
    pid, tmp = opened
    cover = client.post("/inspect", json={"audio": [str(tagged)]}).json()["cover"]
    p = client.post(f"/projects/{pid}/cover", json={"path": cover}).json()
    assert p["inputs"]["cover"]["embedded"] and client.get(f"/projects/{pid}/cover").status_code == 200
    p = client.post(f"/projects/{pid}/cover", json={"path": None}).json()
    assert "cover" not in p["inputs"]
    assert client.get(f"/projects/{pid}/cover").status_code == 404


def test_complete_from_the_library_and_fixed_lists(client, tmp_path):
    lib = tmp_path / "lib"
    (lib / "MOZART, Wolfgang Amadeus" / "Operas" / "Don Giovanni").mkdir(parents=True)
    (lib / "KARAJAN, Herbert von").mkdir()
    def matches(kind, q):
        return client.get("/complete", params={"kind": kind, "q": q, "library": str(lib)}).json()["matches"]
    assert matches("people", "kara") == ["KARAJAN, Herbert von"]
    assert matches("people", "herb") == ["KARAJAN, Herbert von"]  # a word inside the name
    assert matches("people", "Claudio Abbado") == ["ABBADO, Claudio"]  # not in the library: its library form
    assert matches("works", "don") == ["Don Giovanni"]
    assert matches("tempos", "allegro a")[0] == "Allegro assai"
    assert matches("genres", "cl") == ["Classical"]
    assert client.get("/complete", params={"kind": "fruit", "q": "a"}).status_code == 400


def test_tools_never_open_a_window():
    import os

    from caesura_engine.audio import _NO_WINDOW

    if os.name == "nt":
        assert _NO_WINDOW == {"creationflags": subprocess.CREATE_NO_WINDOW}
