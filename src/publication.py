"""Publish immutable snapshots by replacing one small manifest on the same volume."""
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).isoformat()


def code_hash():
    digest = sha256()
    for directory, pattern in [("src", "*.py"), ("sql", "*.sql")]:
        for path in sorted((ROOT / directory).glob(pattern)):
            digest.update(path.name.encode())
            digest.update(path.read_text(encoding="utf-8").encode())
    return digest.hexdigest()


def current(out):
    manifest = json.loads((out / "CURRENT.json").read_text(encoding="utf-8"))
    return out / "runs" / manifest["run_id"]


def switch(out, metadata):
    pending = out / (metadata["run_id"] + ".tmp")
    pending.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    pending.replace(out / "CURRENT.json")


@contextmanager
def publication(out, today, version):
    out.mkdir(parents=True, exist_ok=True)
    # A process exit releases this SQLite writer lock, including on Windows.
    with closing(sqlite3.connect(out / "writer.db", timeout=0)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        run_id = uuid4().hex
        folder = out / "runs" / run_id
        folder.mkdir(parents=True)
        prior = current(out) if (out / "CURRENT.json").exists() else None
        metadata = dict(run_id=run_id, previous=prior.name if prior else None,
                        as_of=today.isoformat(), version=version, started_utc=now(),
                        code_sha256=code_hash())
        try:
            with closing(sqlite3.connect(folder / "crm.db")) as db:
                if prior:
                    uri = (prior / "crm.db").resolve().as_uri() + "?mode=ro"
                    with closing(sqlite3.connect(uri, uri=True)) as previous:
                        previous.backup(db)
                with db:
                    yield db, folder, metadata
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Failed SQLite integrity check")
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("Foreign key violation")
                metadata["input_sha256"] = db.execute(
                    "SELECT input_hash FROM runs WHERE as_of=? AND version=?",
                    (metadata["as_of"], version)).fetchone()[0]
            metadata.update(ended_utc=now(), status="published")
            # This manifest is the only authoritative publication boundary.
            # Previous manifests are archived before the switch.
            if prior:
                (out / (prior.name + ".json")).write_bytes(
                    (out / "CURRENT.json").read_bytes())
            switch(out, metadata)
        except Exception as exc:
            try:
                metadata.update(status="failed", ended_utc=now(), error=str(exc))
                (folder / "failed.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
            except Exception as report_error:
                # Diagnostics must never replace the original publication failure.
                if hasattr(exc, "add_note"):
                    exc.add_note(f"Could not write failed.json: {report_error}")
            raise
