"""The archive copied to a Linux machine on the network over SSH, and checked file by file (owner, 2026-12-02:
"send the archive files to backup on some other device on the network when its on ... checked if the sync is
correct between what we have on the server as archive and what we have on the backup device").

`rsync` does both. A copy sends each file the machine there has not got the same of, then checks. A check
compares every file's contents on both sides (`--checksum`) and sends nothing (`--dry-run`): a file named by
it is missing there or differs. Nothing there is ever deleted: the archive is kept for good, and the copy is
where it outlives this server. The day still being written (`archive.write_archive` adds to today's file all
day) waits for the next copy, so no copy holds half a day that the next check would call different.

Started from Admin → Storage (`start`, in the API), or by the nightly backup when the operator's days have
passed since the last good copy (`copy_if_due`). One at a time, under a lease as long as a run may take. Each
is a row (`ArchiveCopy`): what Admin lists, and what says when the last good copy was.

The machine is the operator's setting (`archive_copy`); the key that signs in to it, and the machine's own
key it is known by, are files on the server (`SSH_DIR`, deploy/SERVER.md), never settings.
"""
from __future__ import annotations

import logging
import os
import re
import shlex
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from pymongo.database import Database

from libs.corpus.archive import ARCHIVE_FILE_NAME
from libs.db import held, insert, lease, now
from libs.db.models import ArchiveCopy
from libs.ops.storage import archive_files
from libs.settings import get

logger = logging.getLogger(__name__)

# The key that signs in (`id_ed25519`) and the machine's own (`known_hosts`): the checkout's, on the server
# and in the API's container alike (deploy/compose.yml).
SSH_DIR = Path(os.environ.get("ARCHIVE_COPY_SSH_DIR") or "certificates/archive-copy")
# How long one copy or check may take, its sending and its check together, before it is stopped: and so how
# long one that died holds the lease. The nightly backup's unit allows its dump this and more
# (`deploy/backup.service`, tests/test_deploy_config.py).
RUN_SECONDS = 3600
COPY_LEASE = "archive_copy"
# How many differing files a row names; the count is said whole.
NAMED = 50

# What each part of the machine's address may hold: nothing a shell or `ssh` would read as more than a name.
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
_USER = re.compile(r"[a-z_][a-z0-9_.-]{0,31}")
_FOLDER = re.compile(r"/[A-Za-z0-9._/-]{0,500}")


@dataclass(frozen=True)
class Target:
    host: str
    user: str
    port: int
    folder: str

    @property
    def ready(self) -> bool:
        return bool(self.host and self.user and self.folder)

    def __str__(self) -> str:
        return f"{self.user}@{self.host}:{self.folder}" if self.ready else ""


def target(db: Database) -> Target:
    value = get(db, "archive_copy") or {}
    return Target(str(value.get("host") or ""), str(value.get("user") or ""), int(value.get("port") or 22),
                  str(value.get("folder") or "").rstrip("/") or "")


def problem(value: object) -> str | None:
    """Why `value` cannot be the machine's address (`archive_copy`), or None. All empty is none set."""
    if not isinstance(value, dict) or set(value) - {"host", "user", "port", "folder"}:
        return "The machine is a host, a user, a port and a folder."
    host, user, folder = (str(value.get(key) or "").strip() for key in ("host", "user", "folder"))
    port = value.get("port", 22)
    wrong = [
        (not _HOST.fullmatch(host), "The host is the machine's name or address, like 192.168.50.40."),
        (not _USER.fullmatch(user), "The user is an account name there: small letters, digits, _ . or -."),
        (not _FOLDER.fullmatch(folder) or ".." in folder.split("/"),
         "The folder is a full path on that machine, like /srv/mahoraga-archive."),
        (not isinstance(port, int) or not 0 < port < 65536, "The port is a number, 1 to 65535: SSH's is 22.")]
    return None if not (host or user or folder) else next((why for bad, why in wrong if bad), None)


def _ssh(aim: Target) -> list[str]:
    """`ssh` as every call here runs it: the key, the machine known by its own key and refused otherwise, and
    never a question asked of a person, who is not there."""
    return ["ssh", "-i", str(SSH_DIR / "id_ed25519"), "-o", f"UserKnownHostsFile={SSH_DIR / 'known_hosts'}",
            "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-p", str(aim.port)]


def reachable(db: Database) -> str | None:
    """None when the machine answers and its folder can be written to; otherwise why not, in a line."""
    aim = target(db)
    if not aim.ready:
        return "No machine is set."
    if not (SSH_DIR / "id_ed25519").is_file():
        return f"There is no key at {SSH_DIR}/id_ed25519 on the server (deploy/SERVER.md, Archive copy)."
    folder = shlex.quote(aim.folder)
    asked = [*_ssh(aim), f"{aim.user}@{aim.host}", "test", "-d", folder, "-a", "-w", folder]
    try:
        # Each part of the address is checked to be a plain name or path where it is saved (`problem`).
        done = subprocess.run(asked, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"It did not answer: {exc}"
    if done.returncode == 255:
        return f"It did not answer: {_last(done.stderr) or 'no reply'}"
    if done.returncode:
        return f"It answered, but {aim.folder} is not a folder its user can write to."
    return None


def start(db: Database, kind: str, *, by: str, source: Path) -> ArchiveCopy | None:
    """A copy or a check begun from Admin, run behind the request; None while one is running."""
    if held(db, COPY_LEASE):
        return None
    row = insert(db, ArchiveCopy(kind=kind, by=by, target=str(target(db))))
    threading.Thread(target=run, args=(db, row, source), name=f"archive-{kind}", daemon=True).start()
    return row


def copy_if_due(db: Database, source: Path) -> ArchiveCopy | None:
    """The copy, when the operator's days have passed since the last good one, counted in days so a night's
    run a few minutes earlier than last week's is due all the same; None when it is not."""
    every = int(get(db, "archive_copy_every_days"))
    if not every or not target(db).ready:
        return None
    last = db[ArchiveCopy.COLLECTION].find_one({"kind": "copy", "outcome": "ok"}, {"started_at": 1},
                                               sort=[("started_at", -1)])
    if last and (now().date() - last["started_at"].date()).days < every:
        return None
    row = insert(db, ArchiveCopy(kind="copy", target=str(target(db))))
    return run(db, row, source)


def run(db: Database, row: ArchiveCopy, source: Path) -> ArchiveCopy:
    """Do what `row` says, writing it as it goes, and close it with what came of it."""
    with lease(db, COPY_LEASE, RUN_SECONDS) as mine:
        if not mine:
            row.outcome, row.error = "failed", "Another copy or check was running."
        else:
            # Nobody holds the lease, so a row still running was left by a run that died.
            db[ArchiveCopy.COLLECTION].update_many({"outcome": "running", "_id": {"$ne": row.id}},
                                                   {"$set": {"outcome": "interrupted", "finished_at": now()}})
            try:
                _run(db, row, source)
            except Exception as exc:
                logger.exception("archive copy: the %s to %s failed", row.kind, row.target)
                row.outcome, row.error = "failed", f"{type(exc).__name__}: {exc}"[:500]
    row.finished_at = now()
    db[ArchiveCopy.COLLECTION].replace_one({"_id": row.id}, row.to_doc())
    log = logger.info if row.outcome == "ok" else logger.warning
    log("archive copy: %s to %s by %s, %s: %d file(s), %d sent (%d bytes), %d differ%s", row.kind,
        row.target, row.by or "the nightly backup", row.outcome, row.files, row.sent_files, row.sent_bytes,
        len(row.differ), f" ({row.error})" if row.error else "")
    return row


def _run(db: Database, row: ArchiveCopy, source: Path) -> None:
    aim, deadline = target(db), monotonic() + RUN_SECONDS
    if (reason := reachable(db)) is not None:
        row.outcome, row.error = "unreachable", reason
        return
    writing = ARCHIVE_FILE_NAME.format(day=f"{now():%Y-%m-%d}")
    row.files = sum(1 for day, _ in archive_files(source) if ARCHIVE_FILE_NAME.format(day=day) != writing)
    collection = db[ArchiveCopy.COLLECTION]
    collection.update_one({"_id": row.id}, {"$set": {"files": row.files}})
    if row.kind == "copy":
        # By contents, as the check compares: by size and time alone, a file there that changed and kept both
        # was never sent again, and every check after named it (tests/test_admin_storage.py).
        for size, _name in _rsync(aim, source, writing, deadline, "--checksum"):
            row.sent_files += 1
            row.sent_bytes += size
            collection.update_one({"_id": row.id}, {"$set": {"sent_files": row.sent_files,
                                                            "sent_bytes": row.sent_bytes}})
    names = [name for _size, name in _rsync(aim, source, writing, deadline, "--checksum", "--dry-run")]
    row.differ = names[:NAMED]
    row.outcome = "differs" if names else "ok"
    if len(names) > NAMED:
        row.error = f"{len(names)} files differ; the first {NAMED} are named."


def _rsync(aim: Target, source: Path, writing: str, deadline: float, *extra: str):
    """Each file rsync sends, or would, as (bytes, name). Raises when rsync fails, or is stopped at
    `deadline`. What it says besides comes on the same stream, so neither can fill while the other is read."""
    command = ["rsync", "--recursive", "--times", "--partial", "--protect-args", f"--exclude={writing}",
               "--out-format=%l %n", "-e", shlex.join(_ssh(aim)), *extra,
               f"{source}/", f"{aim.user}@{aim.host}:{aim.folder}/"]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)  # noqa: S603
    stop = threading.Timer(max(deadline - monotonic(), 1), process.kill)
    stop.start()
    said: list[str] = []
    try:
        for line in process.stdout:
            size, _, name = line.rstrip("\n").partition(" ")
            if not size.isdigit():
                said.append(line)
            elif not name.endswith("/"):
                yield int(size), name
        if process.wait():
            raise RuntimeError(f"rsync stopped ({process.returncode}): {_last(''.join(said)) or 'no reason'}")
    finally:
        stop.cancel()
        if process.poll() is None:
            process.kill()


def _last(text: str) -> str:
    """The last line something said, which is the one that says why."""
    return next((line.strip() for line in reversed(text.splitlines()) if line.strip()), "")


def last_good(db: Database) -> ArchiveCopy | None:
    """The newest copy whose check found every file the same."""
    return ArchiveCopy.from_doc(db[ArchiveCopy.COLLECTION].find_one({"kind": "copy", "outcome": "ok"},
                                                                    sort=[("started_at", -1)]))


def sessions(db: Database, limit: int = 50) -> list[ArchiveCopy]:
    """The newest copies and checks first."""
    return [ArchiveCopy.from_doc(row) for row in db[ArchiveCopy.COLLECTION].find(
        sort=[("started_at", -1)], limit=limit)]
