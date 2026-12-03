"""Ядро «Хранителя»: схема БД и работа с манифестом файлов.

Идея простая: всё, что человек оставляет после себя, лежит файлами и записями в SQLite,
а целостность подтверждается деревом Меркла — один корневой хеш, который можно распечатать.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS person (
    id          INTEGER PRIMARY KEY,
    gedcom_id   TEXT UNIQUE,
    name        TEXT NOT NULL,
    sex         TEXT,
    birth_date  TEXT,
    birth_place TEXT,
    death_date  TEXT,
    death_place TEXT,
    note        TEXT
);

CREATE TABLE IF NOT EXISTS family (
    id         INTEGER PRIMARY KEY,
    gedcom_id  TEXT UNIQUE,
    husband_id INTEGER REFERENCES person(id),
    wife_id    INTEGER REFERENCES person(id),
    note       TEXT
);

CREATE TABLE IF NOT EXISTS person_event (
    id         INTEGER PRIMARY KEY,
    person_id  INTEGER REFERENCES person(id),
    kind       TEXT,
    date       TEXT,
    place      TEXT,
    description TEXT
);

CREATE TABLE IF NOT EXISTS media (
    id         INTEGER PRIMARY KEY,
    rel_path   TEXT UNIQUE NOT NULL,
    sha256     TEXT NOT NULL,
    size       INTEGER NOT NULL,
    kind       TEXT,
    caption    TEXT,
    taken_at   TEXT,
    added_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_link (
    person_id INTEGER REFERENCES person(id),
    media_id  INTEGER REFERENCES media(id),
    role      TEXT,
    PRIMARY KEY (person_id, media_id, role)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: str | pathlib.Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def file_hash(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def merkle_root(hashes: list[str]) -> str:
    """Корень дерева Меркла. Пустой список -> sha256 пустой строки."""
    if not hashes:
        return hashlib.sha256(b"").hexdigest()
    level = sorted(hashes)
    while len(level) > 1:
        nxt: list[str] = []
        for i in range(0, len(level), 2):
            left = level[i]
            right = level[i + 1] if i + 1 < len(level) else left
            nxt.append(hashlib.sha256((left + right).encode()).hexdigest())
        level = nxt
    return level[0]


def kind_of(path: pathlib.Path) -> str:
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".heic", ".webp", ".tif", ".tiff"}:
        return "photo"
    if ext in {".mp4", ".mov", ".mkv", ".avi", ".webm"}:
        return "video"
    if ext in {".mp3", ".wav", ".m4a", ".flac", ".ogg"}:
        return "audio"
    if ext in {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md"}:
        return "document"
    if ext in {".ged", ".gedcom"}:
        return "gedcom"
    return "other"


@dataclass
class MediaEntry:
    rel_path: str
    sha256: str
    size: int
    kind: str


def add_paths(conn: sqlite3.Connection, root: pathlib.Path, paths: list[pathlib.Path]) -> list[MediaEntry]:
    """Добавляет файлы (или каталоги) в архив. Идемпотентно по rel_path."""
    added: list[MediaEntry] = []
    for raw in paths:
        p = raw if raw.is_absolute() else (root / raw)
        if p.is_dir():
            files = [f for f in sorted(p.rglob("*")) if f.is_file()]
        else:
            files = [p]
        for f in files:
            try:
                rel = str(f.resolve().relative_to(root.resolve()))
            except ValueError:
                rel = str(f)
            digest = file_hash(f)
            row = conn.execute("SELECT sha256 FROM media WHERE rel_path = ?", (rel,)).fetchone()
            if row and row["sha256"] == digest:
                continue
            conn.execute(
                "INSERT INTO media (rel_path, sha256, size, kind, added_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(rel_path) DO UPDATE SET sha256=excluded.sha256, size=excluded.size,"
                " kind=excluded.kind",
                (rel, digest, f.stat().st_size, kind_of(f), now()))
            added.append(MediaEntry(rel, digest, f.stat().st_size, kind_of(f)))
    conn.commit()
    return added


def manifest(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT rel_path, sha256, size, kind FROM media ORDER BY rel_path").fetchall()
    hashes = [r["sha256"] for r in rows]
    root = merkle_root(hashes)
    return {
        "created_at": now(),
        "files": [
            {"path": r["rel_path"], "sha256": r["sha256"], "size": r["size"], "kind": r["kind"]}
            for r in rows
        ],
        "count": len(rows),
        "total_size": sum(r["size"] for r in rows),
        "merkle_root": root,
    }


def verify(conn: sqlite3.Connection, root: pathlib.Path) -> dict:
    """Сверяет файлы на диске с записями. Возвращает отчёт."""
    rows = conn.execute("SELECT rel_path, sha256, size FROM media ORDER BY rel_path").fetchall()
    missing, changed, ok = [], [], 0
    for r in rows:
        p = root / r["rel_path"]
        if not p.exists():
            missing.append(r["rel_path"])
            continue
        if p.stat().st_size != r["size"] or file_hash(p) != r["sha256"]:
            changed.append(r["rel_path"])
            continue
        ok += 1
    stored = conn.execute("SELECT value FROM meta WHERE key='merkle_root'").fetchone()
    computed = merkle_root([r["sha256"] for r in rows])
    return {
        "ok": ok,
        "missing": missing,
        "changed": changed,
        "merkle_root_stored": stored["value"] if stored else None,
        "merkle_root_computed": computed,
        "merkle_match": (stored["value"] == computed) if stored else None,
    }


def save_root(conn: sqlite3.Connection) -> str:
    root = merkle_root([r["sha256"] for r in conn.execute("SELECT sha256 FROM media").fetchall()])
    conn.execute("INSERT INTO meta (key, value) VALUES ('merkle_root', ?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (root,))
    conn.commit()
    return root


def export_package(conn: sqlite3.Connection, root: pathlib.Path, out: pathlib.Path,
                   readme: str = "") -> pathlib.Path:
    """Собирает «пакет наследия»: файлы + манифест + README + корневой хеш."""
    import zipfile

    man = manifest(conn)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(man, ensure_ascii=False, indent=2))
        z.writestr("MERKLE_ROOT.txt", man["merkle_root"] + "\n")
        if readme:
            z.writestr("README.txt", readme)
        for entry in man["files"]:
            p = root / entry["path"]
            if p.exists():
                z.write(p, f"files/{entry['path']}")
    return out
