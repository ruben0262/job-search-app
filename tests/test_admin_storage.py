"""Admin → Storage: the room the jobs and the archive take, and the archive's copy on a machine on the
network (owner, 2026-12-02). The copy is real rsync, through a stand-in for ssh that runs the far side on this
machine: what is sent, what is checked and what is said when the machine is off are rsync's own."""
from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest

from libs.corpus.archive import ARCHIVE_FILE_NAME, archive_expired
from libs.db import insert, now
from libs.db.models import ArchiveCopy, CorpusJob, CorpusText, User
from libs.ops import archive_copy, storage
from tests.conftest import agreed

pytest.importorskip("fastapi")

ADMIN = "operator@example.com"
# ssh as rsync and the copy call it, with the machine this one: options, the machine, then its command. One
# called "offline" is off.
SSH = """#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in -i|-o|-p|-l) shift 2 ;; -*) shift ;; *) break ;; esac
done
case "$1" in *offline*) echo "ssh: connect to host $1 port 22: No route to host" >&2; exit 255 ;; esac
shift
exec sh -c "$*"
"""


@pytest.fixture()
def api(db, monkeypatch, running, tmp_path):
    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    from services.api import storage_routes
    from tests.conftest import access_cookie

    server, keys, tools = tmp_path / "archive", tmp_path / "keys", tmp_path / "bin"
    for folder in (server, keys, tools, tmp_path / "machine"):
        folder.mkdir()
    (keys / "id_ed25519").write_text("a key")
    (tools / "ssh").write_text(SSH)
    (tools / "ssh").chmod(0o755)
    monkeypatch.setattr(archive_copy, "SSH_DIR", keys)
    monkeypatch.setattr(storage_routes, "DEFAULT_ARCHIVE_DIR", server)
    monkeypatch.setenv("PATH", f"{tools}{os.pathsep}{os.environ['PATH']}")

    operator = insert(db, User(email=ADMIN, password_hash="x", status="active", email_verified_at=now(),
                               **agreed()))
    running.cookies.clear()
    running.cookies.set("access_token", access_cookie(db, operator.id), path="/")
    return running, db, server, tmp_path / "machine"


def _day(days_ago: int) -> str:
    return ARCHIVE_FILE_NAME.format(day=f"{now() - timedelta(days=days_ago):%Y-%m-%d}")


def _finished(http) -> dict:
    """The newest copy or check, once the one begun from the page has run: its thread is waited on."""
    for thread in threading.enumerate():
        if thread.name.startswith("archive-"):
            thread.join(60)
    return http.get("/admin/storage").json()["copies"][0]


def test_the_room_the_jobs_and_the_archive_take_is_kept_a_day_at_a_time(api):
    """Measured on each harvest run, after the archive pass (`services.harvester.cycle`): the jobs in the
    database, those past the keep, and the archive's files, with its days before the first measurement read
    from its files' own dates."""
    http, db, server, _machine = api
    insert(db, CorpusJob(url="https://example.com/old", source="test", title="Old",
                         first_seen_at=now() - timedelta(days=40)))
    insert(db, CorpusJob(url="https://example.com/new", source="test", title="New", first_seen_at=now()))
    (server / _day(5)).write_bytes(b"x" * 1000)
    archive_expired(db, directory=server)

    storage.record(db, server)
    report = http.get("/admin/storage").json()

    files = {path.name: path.stat().st_size for path in server.iterdir()}
    assert len(files) == 2, "the old job went to today's file"
    assert report["now"]["jobs"] == 1 and report["now"]["past_keep"] == 0
    assert report["now"]["archive_bytes"] == sum(files.values())
    days = {row["day"]: row for row in report["days"]}
    today, before = f"{now():%Y-%m-%d}", _day(5)[len("corpus-"):len("corpus-") + 10]
    assert days[today]["corpus_bytes"] > 0 and days[today]["corpus_jobs"] == 1
    assert days[today]["archive_bytes"] == sum(files.values())
    assert (days[before]["archive_bytes"], days[before]["corpus_bytes"]) == (1000, None)


def test_the_database_files_are_said_part_by_part_and_the_parts_are_the_whole(api):
    """Admin → Storage says what the database's files hold (owner, 2026-12-02: "show the real amount and how
    much space is need for the mongodb"): every byte of them is in one part, and the jobs' texts are one."""
    http, db, _server, _machine = api
    insert(db, CorpusJob(url="https://example.com/job", source="test", title="Job", first_seen_at=now()))
    db[CorpusText.COLLECTION].insert_one({"_id": db[CorpusJob.COLLECTION].find_one()["_id"],
                                          "description": "words " * 2000})
    # The files grow at MongoDB's checkpoint, once a minute: one landing between the page's reading and this
    # test's failed one run in a few (2026-12-14). Written out first, nothing is left for it to grow them by.
    db.client.admin.command("fsync")

    parts = {row["part"]: row["bytes"] for row in http.get("/admin/storage").json()["now"]["parts"]}

    files = db.command("dbStats")
    assert sum(parts.values()) == files["storageSize"] + files["indexSize"]
    assert parts["texts"] > 0 and parts["rows"] > 0 and parts["indexes"] > 0


def test_the_archive_is_copied_to_the_machine_and_every_file_there_is_checked(api):
    http, db, server, machine = api
    old, today = _day(1), _day(0)
    (server / old).write_bytes(b"yesterday's jobs")
    (server / today).write_bytes(b"today's, still being written")
    # A day the server no longer has, kept there all the same.
    (machine / _day(400)).write_bytes(b"a year ago")
    as_it_was = {path.name: path.read_bytes() for path in server.iterdir()}
    assert http.put("/admin/settings/archive_copy", json={"value": {
        "host": "backup.lan", "user": "ops", "port": 22, "folder": str(machine)}}).status_code == 200

    made = archive_copy.copy_if_due(db, server)  # as the nightly backup asks

    assert (made.outcome, made.files, made.sent_files) == ("ok", 1, 1)
    assert (machine / old).read_bytes() == b"yesterday's jobs"
    assert not (machine / today).exists(), "the day still being written waits for the next copy"
    assert archive_copy.copy_if_due(db, server) is None, "not due again until its days have passed"

    # Changed there with its size and time kept: only reading the file tells.
    written = (server / old).stat().st_mtime
    (machine / old).write_bytes(b"yesterday's JOBS")
    os.utime(machine / old, (written, written))
    started = http.post("/admin/storage/check")
    assert started.status_code == 202, started.text
    checked = _finished(http)
    assert (checked["id"], checked["kind"], checked["by"]) == (started.json()["id"], "check", ADMIN)
    assert (checked["outcome"], checked["differ"]) == ("differs", [old])

    copied = http.post("/admin/storage/copy")
    assert copied.status_code == 202, copied.text
    assert _finished(http)["outcome"] == "ok"
    assert (machine / old).read_bytes() == b"yesterday's jobs"

    # Nothing of the archive is deleted or changed, on the server or there, by a copy or a check (owner,
    # 2026-12-02: "they should not be deleted even if the backups went through").
    assert {path.name: path.read_bytes() for path in server.iterdir()} == as_it_was
    assert (machine / _day(400)).read_bytes() == b"a year ago"


def test_a_machine_that_is_off_is_said_and_the_next_night_tries_again(api):
    http, db, server, machine = api
    (server / _day(1)).write_bytes(b"jobs")
    http.put("/admin/settings/archive_copy", json={"value": {
        "host": "offline.lan", "user": "ops", "port": 22, "folder": str(machine)}})

    first = archive_copy.copy_if_due(db, server)

    assert first.outcome == "unreachable" and "No route to host" in first.error
    assert http.get("/admin/storage/machine").json()["problem"]
    assert archive_copy.copy_if_due(db, server) is not None, "no good copy yet, so it is due again"
    assert db[ArchiveCopy.COLLECTION].count_documents({"outcome": "unreachable"}) == 2


def test_the_machines_address_goes_into_ssh_only_as_plain_names(api):
    """It is handed to ssh and rsync as it is stored: an option where a name should be is refused."""
    http, _db, _server, machine = api
    for wrong in ({"host": "-oProxyCommand=touch /tmp/x", "user": "ops", "port": 22, "folder": str(machine)},
                  {"host": "backup.lan", "user": "ops", "port": 22, "folder": f"{machine}; rm -rf ~"},
                  {"host": "backup.lan", "user": "ops", "port": 22, "folder": "relative/path"}):
        assert http.put("/admin/settings/archive_copy", json={"value": wrong}).status_code == 400
    assert http.get("/admin/storage").json()["machine"]["host"] == ""
    assert http.post("/admin/storage/copy").status_code == 400, "nothing is copied to no machine"
