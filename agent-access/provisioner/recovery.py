"""Offline backup and staging only. Never restore directly into a live service."""

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import stat
from contextlib import closing
from pathlib import Path


def digest(root):
    files = {}
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode):
            raise ValueError("Unexpected file in offline backup")
        with path.open("rb") as stream:
            files[str(path.relative_to(root))] = hashlib.file_digest(
                stream, "sha256"
            ).hexdigest()
    if "state" not in files or not any(k.startswith("db/") for k in files):
        raise ValueError("Incomplete backup")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def snapshot(source, output):
    if (
        (source / "db").is_symlink()
        or (source / "state").is_symlink()
        or output.is_relative_to(source)
    ):
        raise ValueError("Expected separate offline backup paths")
    output.mkdir(mode=0o700)
    data = output / "data"
    data.mkdir(mode=0o700)
    shutil.copytree(source / "db", data / "db", symlinks=True)
    with (
        closing(
            sqlite3.connect((source / "state").as_uri() + "?mode=ro", uri=True)
        ) as src,
        closing(sqlite3.connect(data / "state")) as dst,
    ):
        src.backup(dst)
    manifest = digest(data)
    (output / "checkpoint").write_text(manifest)
    return manifest


def stage(source, destination, expected):
    # The operator takes this digest from the authenticated off-host backup.
    # Even a matching pair could predate a revocation. Never restore access.
    if destination.exists() or source.joinpath("checkpoint").read_text() != expected:
        raise ValueError("Invalid checkpoint or occupied destination")
    if digest(source / "data") != expected:
        raise ValueError("Mismatched recovery set")
    destination.mkdir(mode=0o700)
    shutil.copytree(source / "data", destination / "staging", symlinks=True)
    staged = destination / "staging"
    if digest(staged) != expected:
        raise ValueError("Copy changed during restore")
    with (
        closing(
            sqlite3.connect((staged / "state").as_uri() + "?mode=rw", uri=True)
        ) as db,
        db,
    ):
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Invalid registry")
        db.execute("UPDATE projects SET stage='quarantine' WHERE stage != 'revoked'")
        tables = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "environments" in tables:
            db.execute("UPDATE environments SET status='revoked',code='',expires=0")
            db.execute("UPDATE bindings SET status='revoked',token=NULL")
    # Never copy host activation or a service credential. Leave the isolated
    # copy under a different path until an operator verifies ownership.
    staged.rename(destination / "locked")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "stage"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--checkpoint")
    args = parser.parse_args()
    if args.action == "snapshot":
        print(snapshot(args.source.resolve(), args.destination.resolve()))
    else:
        stage(args.source.resolve(), args.destination.resolve(), args.checkpoint)
