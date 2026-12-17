"""Automatic cuts through the API, with a small program in the place of the analysis."""

import shutil
import sys
import textwrap
import time

import pytest
from fastapi.testclient import TestClient

from caesura_engine import analysis, catalogue
from caesura_engine.api import create_app
from tests.test_api import client, edit, opened, sections, wavs  # noqa: F401 (fixtures)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

GOOD = """
    import json, sys
    source, target = sys.argv[1], sys.argv[2]
    asked = json.load(open(source, encoding="utf-8"))
    print(json.dumps({"progress": 0.5, "message": "score page 1 of 2"}), flush=True)
    section = {"kind": "aria", "incipit": "Madamina", "tempo_marking": "Allegro", "singers": ["Leporello"],
               "start": 4.0, "end": 10.0, "confidence": 0.8, "page": 84, "system": 1,
               "why": [{"rule": "double_meter", "share": 0.66}]}
    first = {"kind": "overture", "incipit": "", "tempo_marking": None, "singers": [], "start": 0.0, "end": 4.0,
             "confidence": 1.0, "page": 1, "system": 1}
    json.dump({"used_score": True, "bars": [[0.0, 1, 0.1, 0.1, 0.5, 0.4], [4.0, 2, 0.1, 0.1, 0.5, 0.4]], "cast": ["Leporello", "Don Giovanni"], "acts": [{"index": 1, "numbers": [
        {"label": None, "heading": None, "sections": [first]},
        {"label": "IV", "heading": "N. 4 Aria", "sections": [section]}]}]}, open(target, "w", encoding="utf-8"))
"""

PAGES = """
import json, pathlib, sys
folder, asked = pathlib.Path(sys.argv[1]), [int(p) for p in sys.argv[2].split(",") if p]
files = {p: str(folder / f"{p}.png") for p in asked if p <= 3}
for p, f in files.items():
    pathlib.Path(f).write_bytes(f"page {p}".encode())
print(json.dumps({"count": 3, "files": files}))
"""


def _program(monkeypatch, tmp_path, code):
    file = tmp_path / "fake_analysis.py"
    file.write_text(textwrap.dedent(code), encoding="utf-8")
    monkeypatch.setattr(analysis, "command", lambda source, target: [sys.executable, str(file), str(source), str(target)])
    monkeypatch.setattr(analysis, "folder", lambda: tmp_path)


def _wait(client: TestClient, job: str, until=("done", "error", "cancelled")):
    for _ in range(200):
        found = client.get(f"/jobs/{job}").json()
        if found["status"] in until:
            return found
        time.sleep(0.05)
    raise AssertionError(found)


def test_automatic_cuts_fill_the_project(client, opened, monkeypatch, tmp_path):
    pid, tmp = opened
    _program(monkeypatch, tmp_path, GOOD)
    pdf = tmp / "score.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    job = client.post(f"/projects/{pid}/auto", json={"score": str(pdf)})
    assert job.status_code == 202
    end = _wait(client, job.json()["job"])
    assert end["status"] == "done" and end["result"] == {"sections": 2, "used_score": True}
    p = client.get(f"/projects/{pid}").json()
    assert p["inputs"]["score"]["path"].endswith("score.pdf")
    assert [c["name"] for c in p["cast"]] == ["Leporello", "Don Giovanni"]
    assert [n["label"]["value"] for n in p["acts"][0]["numbers"]] == [None, "IV"]
    s = p["acts"][0]["numbers"][1]["sections"][0]
    assert s["start"] == {"value": 4.0, "source": "chroma_align", "confidence": 0.8, "why": [{"rule": "double_meter", "share": 0.66}]}
    assert s["score_ref"]["page"] == 84
    titles = [n["title"] for n in client.get(f"/projects/{pid}/naming").json()]
    assert titles == ["Overture", "IV. Madamina - Aria di Leporello"]
    with open(pdf.with_name("pages.py"), "w", encoding="utf-8") as f:
        f.write(PAGES)
    monkeypatch.setattr(analysis, "pages_command", lambda path, pages: [
        sys.executable, str(pdf.with_name("pages.py")), str(tmp), ",".join(map(str, pages))])
    score = client.get(f"/projects/{pid}/score").json()
    assert score["pages"] == 3 and [b[:2] for b in score["bars"]] == [[0.0, 1], [4.0, 2]] and score["edits"] == 0
    # a bar corrected on the page
    fixed = client.post(f"/projects/{pid}/score/bars", json={"op": "time", "page": 2, "x": 0.3, "y": 0.2, "time": 5.0}).json()
    assert fixed["bars"][1] == [5.0, 2, 0.1, 0.1, 0.5, 0.4, 1] and fixed["edits"] == 1
    assert client.post(f"/projects/{pid}/score/bars", json={"op": "join", "page": 2, "x": 0.3, "y": 0.2}).json()["error"] == "bad_edit"
    assert client.get(f"/projects/{pid}/score/pages/2.png").content == b"page 2"
    assert client.get(f"/projects/{pid}/score/pages/9.png").status_code == 404
    edit(client, pid, op="split", section="s2", time=7.0)  # the map stays through the edits
    assert len(client.get(f"/projects/{pid}/score").json()["bars"]) == 2
    other = tmp / "other.pdf"
    other.write_bytes(b"%PDF-1.5")  # another score: what was followed is not of this one
    assert client.post(f"/projects/{pid}/score", json={"path": str(other)}).status_code == 200
    assert client.get(f"/projects/{pid}/score").json()["bars"] == []
    cuts = sections(client.get(f"/projects/{pid}").json())
    job = client.post(f"/projects/{pid}/follow").json()["job"]
    assert _wait(client, job)["result"] == {"bars": 2}
    assert sections(client.get(f"/projects/{pid}").json()) == cuts  # following touches no cut
    edit(client, pid, op="merge_next", section="s2")


def test_the_catalogue_is_asked_once_and_given_to_the_analysis(client, opened, monkeypatch, tmp_path):
    pid, _ = opened
    _program(monkeypatch, tmp_path, GOOD.replace('"cast": ["Leporello"', '"cast": [asked["catalogue"][0]["title"], "Leporello"'))
    asked = []
    monkeypatch.setattr(catalogue, "look_up", lambda title, composer: asked.append((title, composer)) or [{"id": "1", "title": "Known", "parts": []}])
    for _ in range(2):
        assert _wait(client, client.post(f"/projects/{pid}/auto", json={"replace": True}).json()["job"])["status"] == "done"
    assert asked == [("Don Giovanni", "MOZART, Wolfgang Amadeus")]
    assert client.get(f"/projects/{pid}").json()["cast"][0]["name"] == "Known"
    edit(client, pid, op="set_work", fields={"title": "Tosca", "language": "fr"})
    assert client.get(f"/projects/{pid}").json()["work"]["language"] == "fr"
    _wait(client, client.post(f"/projects/{pid}/auto", json={"replace": True}).json()["job"])
    assert asked[-1][0] == "Tosca"


def test_a_project_without_a_score(client, opened):
    pid, _ = opened
    assert client.get(f"/projects/{pid}/score").json()["error"] == "no_score"
    assert client.post(f"/projects/{pid}/follow").status_code == 404


def test_cuts_of_the_analysis_can_be_made_again(client, opened, monkeypatch, tmp_path):
    pid, _ = opened
    _program(monkeypatch, tmp_path, GOOD)
    assert _wait(client, client.post(f"/projects/{pid}/auto", json={}).json()["job"])["status"] == "done"
    # cuts of the analysis can be made again; cuts made by hand are not lost without asking
    assert client.post(f"/projects/{pid}/auto", json={}).status_code == 202


def test_cuts_made_by_hand_are_not_replaced_without_asking(client, opened, monkeypatch, tmp_path):
    pid, _ = opened
    _program(monkeypatch, tmp_path, GOOD)
    rev = client.get(f"/projects/{pid}").json()["revision"]
    rev = client.post(f"/projects/{pid}/edit", json={"revision": rev, "op": "start_manual"}).json()["revision"]
    client.post(f"/projects/{pid}/edit", json={"revision": rev, "op": "split", "section": "s1", "time": 3.0})
    refused = client.post(f"/projects/{pid}/auto", json={})
    assert refused.status_code == 400 and refused.json()["error"] == "has_cuts"
    job = client.post(f"/projects/{pid}/auto", json={"replace": True})
    assert _wait(client, job.json()["job"])["status"] == "done"


def test_a_failure_is_told_and_a_job_can_be_stopped(client, opened, monkeypatch, tmp_path):
    pid, _ = opened
    _program(monkeypatch, tmp_path, 'import json; print(json.dumps({"error": "no model yet"})); raise SystemExit(1)')
    end = _wait(client, client.post(f"/projects/{pid}/auto", json={}).json()["job"])
    assert end["status"] == "error" and end["error"] == "no model yet"
    _program(monkeypatch, tmp_path, "import time; time.sleep(60)")
    job = client.post(f"/projects/{pid}/auto", json={}).json()["job"]
    time.sleep(0.5)
    assert client.post(f"/projects/{pid}/auto", json={}).status_code == 409  # one at a time
    client.delete(f"/jobs/{job}")
    assert _wait(client, job)["status"] == "cancelled"


def test_create_app_without_the_analysis(monkeypatch, tmp_path):
    monkeypatch.setenv("CAESURA_ANALYSIS_DIR", str(tmp_path))
    assert TestClient(create_app()).get("/health").json()["analysis"] == {"installed": False}
