"""Phase 3: project on disk, Audacity labels and export, with synthetic audio made by ffmpeg."""

import shutil
import subprocess

import pytest
from mutagen.flac import FLAC
from mutagen.id3 import ID3

from caesura_engine.audio import pieces, probe, tool
from caesura_engine.cli import main
from caesura_engine.export import ExportError, make_plan, run
from caesura_engine.project import (
    InvalidProject, RevisionConflict, acts_from_labels, cover_file, create, load, read_labels, save, value,
)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")

LABELS = (
    "0.000000\t0.000000\tAtto I\n"
    "0.000000\t2.000000\tOverture\n"
    "2.000000\t4.500000\tI. Notte e giorno faticar\n"
    "4.500000\t4.500000\tI. Leporello, ove sei? - Recitativo\n"  # point label: ends at the next label, in act2.wav
    "7.000000\t7.000000\tAtto II\n"
    "7.000000\t10.000000\tI. Eh via, buffone! - Duetto\n"
)


def _tone(path, seconds, freq):
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",
                    "-ar", "44100", str(path)], check=True)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    _tone(d / "act1.wav", 6, 440)
    _tone(d / "act2.wav", 4, 330)
    subprocess.run([tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=16x16", "-frames:v", "1",
                    str(d / "cover.jpg")], check=True)
    (d / "labels.txt").write_text(LABELS, encoding="utf-8")
    return d


@pytest.fixture
def project_dir(media, tmp_path):
    folder = tmp_path / "Don Giovanni.csra"
    p = create(folder, [media / "act1.wav", media / "act2.wav"], cover=media / "cover.jpg",
               title="Don Giovanni", composer="MOZART, Wolfgang Amadeus")
    p["acts"] = acts_from_labels(read_labels(media / "labels.txt"), 10.0)
    p["tags"].update(artist=value("KARAJAN, Herbert von", "manual", 1),
                     orchestra=value("Berliner Philharmoniker", "manual", 1))
    save(folder, p, expected_revision=0)
    return folder


def test_timeline_pieces():
    audio = [{"path": "a", "duration": 6.0, "offset": 0.0}, {"path": "b", "duration": 4.0, "offset": 6.0}]
    assert [(p.path, p.start, p.end) for p in pieces(audio, 4.5, 7.0)] == [("a", 4.5, 6.0), ("b", 0.0, 1.0)]
    assert [(p.path, p.start, p.end) for p in pieces(audio, 7.0, 10.0)] == [("b", 1.0, 4.0)]


def test_create_reads_durations_and_hashes(project_dir):
    p = load(project_dir)
    assert [round(f["duration"], 2) for f in p["inputs"]["audio"]] == [6.0, 4.0]
    assert p["inputs"]["audio"][1]["offset"] == pytest.approx(6.0, abs=0.01)
    assert len(p["inputs"]["audio"][0]["sha256"]) == 64
    assert project_dir.is_file()  # one file, no folder
    assert p["inputs"]["cover"]["embedded"] is True


def test_labels_make_acts_numbers_and_sections(project_dir):
    p = load(project_dir)
    assert [a["index"] for a in p["acts"]] == [1, 2]
    act1 = p["acts"][0]
    assert [n["label"]["value"] for n in act1["numbers"]] == [None, "I"]
    recit = act1["numbers"][1]["sections"][1]
    assert (recit["start"]["value"], recit["end"]["value"]) == (4.5, 7.0)
    assert recit["incipit"]["value"] == "Leporello, ove sei?"
    assert recit["title"] == {"value": "I. Leporello, ove sei? - Recitativo", "source": "manual", "confidence": 1}


def test_revision_conflict_and_validation(project_dir):
    p = load(project_dir)
    save(project_dir, p, expected_revision=p["revision"])
    with pytest.raises(RevisionConflict):
        save(project_dir, p, expected_revision=p["revision"])  # someone saved in between
    p["work"]["language"] = 5
    with pytest.raises(InvalidProject):
        save(project_dir, p, expected_revision=None)


def test_dry_run_plan(project_dir, tmp_path):
    plan = make_plan(load(project_dir), tmp_path / "lib")
    root = tmp_path / "lib" / "MOZART, Wolfgang Amadeus" / "Operas" / "Don Giovanni"
    assert [(i.track, i.path, i.action) for i in plan.items] == [
        (1, root / "Atto I" / "Overture.mp3", "write"),
        (2, root / "Atto I" / "I. Notte e giorno faticar.mp3", "write"),
        (3, root / "Atto I" / "I. Leporello, ove sei - Recitativo.mp3", "write"),
        (4, root / "Atto II" / "I. Eh via, buffone! - Duetto.mp3", "write"),
    ]
    assert plan.tags["album"] == "Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)"
    assert plan.cover_path == root / "cover.jpg"
    assert not (tmp_path / "lib").exists()  # a plan writes nothing


def test_export_mp3(project_dir, tmp_path):
    lib = tmp_path / "lib"
    p = load(project_dir)
    plan = make_plan(p, lib)
    assert len(run(p, plan, cover_image=cover_file(project_dir))) == 4
    root = lib / "MOZART, Wolfgang Amadeus" / "Operas" / "Don Giovanni"
    recit = root / "Atto I" / "I. Leporello, ove sei - Recitativo.mp3"
    assert probe(recit).duration == pytest.approx(2.5, abs=0.1)  # 1.5 s of act1.wav + 1.0 s of act2.wav
    tags = ID3(recit)
    assert str(tags["TIT2"]) == "I. Leporello, ove sei? - Recitativo"  # D19: the title keeps '?'
    assert str(tags["TRCK"]) == "3"
    assert str(tags["TALB"]) == "Don Giovanni - MOZART, Wolfgang Amadeus (Berliner Philharmoniker)"
    assert str(tags["TPE1"]) == "KARAJAN, Herbert von"
    assert str(tags["TCOM"]) == "MOZART, Wolfgang Amadeus"
    assert str(tags["TCON"]) == "Classical"
    assert "TSSE" not in tags and tags.getall("APIC")  # no encoder tag; cover embedded
    assert (root / "cover.jpg").exists()
    assert not list(lib.rglob("*.part.*"))

    again = make_plan(p, lib)
    assert {i.action for i in again.items} == {"ask"}
    with pytest.raises(ExportError):
        run(p, again)
    assert run(p, make_plan(p, lib, {"if_exists": "skip"})) == []


def test_export_flac(project_dir, tmp_path):
    p = load(project_dir)
    plan = make_plan(p, tmp_path / "lib", {"format": "flac", "cover": False})
    run(p, plan)
    f = FLAC(plan.items[3].path)
    assert f["title"] == ["I. Eh via, buffone! - Duetto"] and f["tracknumber"] == ["4"]
    assert "encoder" not in f and not f.pictures
    assert probe(plan.items[3].path).duration == pytest.approx(3.0, abs=0.05)


def test_lrc_next_to_the_file(project_dir, tmp_path):
    p = load(project_dir)
    p["cast"] = [{"id": "leporello", "name": "Leporello", "lrc_label": "LEPORELLO"}]
    sec = p["acts"][0]["numbers"][1]["sections"][1]
    sec["phrases"] = [{"id": "p1", "character": "leporello", "start": value(5.0, "manual", 1),
                       "end": value(6.5, "manual", 1), "text": {"it": value("Leporello, ove sei?", "manual", 1)}}]
    p["export"] = {"lrc_languages": ["it"]}
    plan = make_plan(p, tmp_path / "lib", {"audio": False})
    run(p, plan)
    lrc = plan.items[2].lrc_path
    assert lrc.read_text(encoding="utf-8") == "[0:00.500]LEPORELLO:\n[0:00.500]Leporello, ove sei?\n"
    assert not plan.items[2].path.exists()  # audio: False writes only the .lrc


def test_cli_end_to_end(media, tmp_path, capsys):
    folder = tmp_path / "DG.csra"
    assert main(["new", str(folder), str(media / "act1.wav"), str(media / "act2.wav"),
                 "--title", "Don Giovanni", "--composer", "MOZART, Wolfgang Amadeus"]) == 0
    assert main(["labels", str(folder), str(media / "labels.txt")]) == 0
    assert main(["tags", str(folder), "--artist", "KARAJAN, Herbert von", "--orchestra", "Berliner Philharmoniker"]) == 0
    assert main(["export", str(folder), str(tmp_path / "lib"), "--dry-run"]) == 0
    assert not (tmp_path / "lib").exists()
    assert main(["export", str(folder), str(tmp_path / "lib")]) == 0
    assert "4 files written" in capsys.readouterr().out
    assert main(["export", str(folder), str(tmp_path / "lib")]) == 2  # files exist: the user must choose
    assert load(folder)["revision"] == 2
