"""The file of a project, <name>.csra: an SQLite database with everything inside, as Audacity does with its own.

- `entries`: the small parts, each one whole: `project.json`, `score_map.json` and the cover.
- `media` and `chunks`: the recording and the score, as they were given, cut in pieces of a megabyte.

An edit writes only the small part that changed, though the file holds hours of audio, and a power cut leaves it as it was
before the edit. The first projects were ZIP files without the recording: they are still read, and become a database the first
time they are saved."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import zipfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

APPLICATION = 0x43535241  # "CSRA"
PIECE = 1 << 20
TABLES = """
CREATE TABLE entries (name TEXT PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE media (id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, name TEXT NOT NULL, size INTEGER NOT NULL);
CREATE TABLE chunks (media INTEGER NOT NULL REFERENCES media (id), n INTEGER NOT NULL, data BLOB NOT NULL, UNIQUE (media, n));
"""


class InvalidProject(ValueError):
    pass


def is_zip(path: Path) -> bool:
    """A project of the first kind."""
    with open(path, "rb") as f:
        return f.read(2) == b"PK"


@contextmanager
def opened(path: Path, write: bool = False) -> Iterator[sqlite3.Connection]:
    """The database of a project. With `write`, all that is done is kept together, or none of it."""
    with closing(sqlite3.connect(path, timeout=30, isolation_level=None)) as db:
        try:
            known = db.execute("PRAGMA application_id").fetchone()[0] == APPLICATION
        except sqlite3.DatabaseError:
            known = False
        if not known:
            raise InvalidProject(f"{path.name} is not a caesura-opera project")
        if write:
            db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        if db.in_transaction:
            db.execute("COMMIT")


def new(path: Path) -> None:
    """An empty project file."""
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA page_size = 16384")
        db.execute("PRAGMA auto_vacuum = INCREMENTAL")
        db.execute(f"PRAGMA application_id = {APPLICATION}")
        db.executescript(TABLES)


def entries(path: Path, *names: str) -> dict[str, bytes]:
    """The small parts of a project: those named (with * at the end, those that begin so), or all."""
    if not is_zip(path):
        with opened(path) as db:
            wanted = " OR ".join("name GLOB ?" for _ in names) or "1"
            return dict(db.execute(f"SELECT name, data FROM entries WHERE {wanted}", names).fetchall())
    try:
        with zipfile.ZipFile(path) as z:
            return {n: z.read(n) for n in z.namelist()
                    if not names or any(n == x or x.endswith("*") and n.startswith(x[:-1]) for x in names)}
    except zipfile.BadZipFile as e:
        raise InvalidProject(f"{path.name} is not a caesura-opera project") from e


def put(db: sqlite3.Connection, name: str, data: bytes | None) -> None:
    """Keeps a small part, or takes it away."""
    if data is None:
        db.execute("DELETE FROM entries WHERE name = ?", (name,))
    else:
        db.execute("INSERT INTO entries VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET data = excluded.data", (name, data))


def holds(db: sqlite3.Connection, sha: str) -> bool:
    return db.execute("SELECT 1 FROM media WHERE sha256 = ?", (sha,)).fetchone() is not None


def embed(db: sqlite3.Connection, source: Path, sha: str) -> bool:
    """Puts a file inside the project. False when it is not the file that was asked for: it changed since."""
    row = db.execute("INSERT INTO media (sha256, name, size) VALUES (?, ?, ?)", (sha, source.name, source.stat().st_size))
    h = hashlib.sha256()
    with open(source, "rb") as f:
        n = 0
        while piece := f.read(PIECE):
            h.update(piece)
            db.execute("INSERT INTO chunks VALUES (?, ?, ?)", (row.lastrowid, n, piece))
            n += 1
    if h.hexdigest() == sha:
        return True
    _drop(db, row.lastrowid)
    return False


def _drop(db: sqlite3.Connection, media: int) -> None:
    db.execute("DELETE FROM chunks WHERE media = ?", (media,))
    db.execute("DELETE FROM media WHERE id = ?", (media,))


def keep_only(db: sqlite3.Connection, shas: set[str]) -> bool:
    """Takes away the files that the project no longer uses (a score that was replaced)."""
    gone = [i for i, sha in db.execute("SELECT id, sha256 FROM media").fetchall() if sha not in shas]
    for i in gone:
        _drop(db, i)
    return bool(gone)


def shrink(path: Path) -> None:
    """Gives back to the disk the room of what was taken away."""
    with opened(path) as db:
        db.execute("PRAGMA incremental_vacuum").fetchall()


def sizes(path: Path) -> dict[str, tuple[str, int]]:
    """The files inside a project: sha256 -> (name, size)."""
    if is_zip(path):
        return {}
    with opened(path) as db:
        return {sha: (name, size) for sha, name, size in db.execute("SELECT sha256, name, size FROM media")}


def extract(path: Path, sha: str, target: Path) -> Path:
    """Writes a file of the project to disk, whole or not at all."""
    target.parent.mkdir(parents=True, exist_ok=True)
    half = target.with_name(f"{target.name}.{os.getpid()}-{threading.get_ident()}.part")
    with opened(path) as db, open(half, "wb") as f:
        for (piece,) in db.execute("SELECT data FROM chunks JOIN media ON media.id = chunks.media WHERE sha256 = ? ORDER BY n", (sha,)):
            f.write(piece)
    os.replace(half, target)
    return target
