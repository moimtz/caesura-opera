"""Phase 0: the package imports, finds the shared folder and reads the genre list."""

from caesura_engine import CONTRACTS_DIR, DATA_DIR, __version__
from caesura_engine.cli import main
from caesura_engine.genres import load_genres


def test_version_is_semver():
    parts = __version__.split(".")
    assert len(parts) == 3 and all(p.isdigit() for p in parts)


def test_shared_folders_exist():
    assert CONTRACTS_DIR.is_dir()
    assert DATA_DIR.is_dir()


def test_opera_is_the_first_and_only_active_genre():
    genres = load_genres()
    assert genres[0].id == "opera"
    assert [g.id for g in genres if g.active] == ["opera"]
    assert len({g.id for g in genres}) == len(genres)


def test_cli_version(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.strip() == __version__
