"""The deploy files agree with each other: every setting compose reads is one the server's template
names, every compose command reads the server's settings, and the timers name no one box's layout.

Each of these was a defect before it was a test (2026-11-03): `TUNNEL_TOKEN` was read by compose and
named nowhere an operator would look, and the units ran one person's `/home/...`, which is one server's
layout and not the next one's."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"

# Set by `deploy/compose.sh` itself, from the checkout's owner, rather than written by an operator.
SET_BY_THE_WRAPPER = {"APP_UID"}


def test_every_setting_compose_reads_is_in_the_server_template():
    read = set(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)", (DEPLOY / "compose.yml").read_text(encoding="utf-8")))
    template = (DEPLOY / "server.env.example").read_text(encoding="utf-8")
    named = set(re.findall(r"^([A-Z_][A-Z0-9_]*)=", template, re.MULTILINE))
    assert len(read) > 15, "compose.yml reads hardly anything: the pattern above has stopped matching"
    missing = sorted(read - SET_BY_THE_WRAPPER - named)
    assert missing == [], f"read by compose, named nowhere: {missing}"


def test_every_key_a_board_runs_on_reaches_the_harvester():
    """A board runs only with its key (`source_config.KEY_GATED`), and the harvester's container is given each
    setting by name: a key put in the server's settings and not named here never arrives, and its board is
    left out of every run with nothing to say which (Reed's, 2026-11-23)."""
    import yaml

    from services.harvester.source_config import KEY_GATED

    services = yaml.safe_load((DEPLOY / "compose.yml").read_text(encoding="utf-8"))["services"]
    given = set(services["harvester"]["environment"])
    assert sorted(set(KEY_GATED) - given) == []


def test_every_compose_command_goes_through_the_wrapper():
    """A bare `docker compose` reads no settings: every `${VAR:?}` fails and nothing starts."""
    for path in (DEPLOY / "deploy.sh", *DEPLOY.glob("*.service")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^[^#]*docker compose", text, re.MULTILINE), f"{path.name} runs compose itself"
    assert 'COMPOSE="deploy/compose.sh"' in (DEPLOY / "deploy.sh").read_text(encoding="utf-8")
    assert "--env-file \"$ENV_FILE\"" in (DEPLOY / "compose.sh").read_text(encoding="utf-8")


def test_the_timers_name_no_one_servers_layout():
    """Each unit's placeholders are the ones the installer fills in, and nothing in them is a fixed path."""
    rendered = set(re.findall(r"s#(@[A-Z]+@)#", (DEPLOY / "install-units.sh").read_text(encoding="utf-8")))
    for unit in DEPLOY.glob("*.service"):
        text = unit.read_text(encoding="utf-8")
        assert set(re.findall(r"@[A-Z]+@", text)) <= rendered, unit.name
        assert "/home/" not in text and "deploy/.env" not in text, unit.name


def test_no_running_code_or_config_reads_settings_from_deploy():
    """They live in certificates/ (owner, 2026-11-03). The README's steps for the old VPS name its
    `deploy/.env` on purpose: that box still has one. Asked of the files git keeps or would keep: what it
    ignores is no part of what runs, and the bench's output (`scripts/cvlab/out`, 1,900 scripts of its own
    on this machine) was nine in ten of the files read here."""
    import subprocess

    kept = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "--",  # noqa: S607
                           "libs", "services", "deploy", "scripts", "web/scripts"],
                          cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    code = [ROOT / name for name in kept
            if Path(name).suffix in {".py", ".sh", ".yml", ".service", ".timer"} and (ROOT / name).is_file()]
    assert len(code) > 100, "hardly any files: the folders above have moved"
    offenders = [path.relative_to(ROOT).as_posix() for path in [*code, ROOT / "pyproject.toml"]
                 if "deploy/.env" in path.read_text(encoding="utf-8")]
    assert offenders == []


def test_every_image_runs_the_python_the_code_is_written_for():
    """The sign-in broker's image was `node:22-slim` with Debian's own python3, which is 3.11. The code
    is written for 3.12 (`def insert[D: Document]`), so on the first deploy to the new server it
    crashed on import and restarted forever (2026-11-03). Every image ends on the one Python."""
    target = re.search(r'target-version = "py3(\d+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    python = f"python:3.{target.group(1)}-slim"
    dockerfiles = sorted((DEPLOY / "docker").glob("Dockerfile.*"))
    assert len(dockerfiles) >= 6, [path.name for path in dockerfiles]
    for dockerfile in dockerfiles:
        stages = re.findall(r"^FROM\s+(\S+)", dockerfile.read_text(encoding="utf-8"), re.MULTILINE)
        assert stages[-1].split("@")[0] == python, f"{dockerfile.name} runs on {stages[-1]}, not {python}"


def test_every_image_is_built_on_one_copy_of_each_base_image():
    """A base image named by its tag alone is whatever its maker published last, and `python:3.12-slim` is
    published again every few days: each time, the next deploy built every image from nothing, every package
    downloaded again and the title model's vectors made again on half the server's processors, for a change
    of one line (2026-12-23: two builds minutes apart, the second on a new copy). Each is named by its digest,
    the same in every file, and moved on deliberately (`deploy/README.md`)."""
    pinned: dict[str, set[str]] = {}
    for dockerfile in sorted((DEPLOY / "docker").glob("Dockerfile.*")):
        for base in re.findall(r"^FROM\s+(\S+)", dockerfile.read_text(encoding="utf-8"), re.MULTILINE):
            name, _, digest = base.partition("@")
            assert re.fullmatch(r"sha256:[0-9a-f]{64}", digest), f"{dockerfile.name}: {base} is not a digest"
            pinned.setdefault(name, set()).add(digest)
    assert {"python:3.12-slim", "node:22-slim"} <= set(pinned), "the premise: the files are read"
    assert all(len(digests) == 1 for digests in pinned.values()), pinned


def _site(health: dict | None):
    """A web server on a free local port answering `/health` with `health` (`None`: its own address)."""
    import http.server
    import json
    import threading

    class Health(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = f"http://127.0.0.1:{self.server.server_port}"
            body = json.dumps(health or {"status": "ok", "public_url": url}, separators=(",", ":"))
            self.send_response(200 if self.path == "/health" else 404)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Health)
    # `shutdown` waits for the loop's next look, half a second apart unless told: each test's whole time.
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    return server


def _reach(url: str):
    import os
    import subprocess

    return subprocess.run(["bash", str(DEPLOY / "reach.sh"), url], capture_output=True, text=True,  # noqa: S603, S607 - our own script
                          env={**os.environ, "REACH_TRIES": "1"}, timeout=30, check=False)


def test_the_deploy_passes_when_the_emails_address_reaches_this_site():
    server = _site(None)
    try:
        result = _reach(f"http://127.0.0.1:{server.server_port}/")
    finally:
        server.shutdown()
    assert result.returncode == 0, result.stdout
    assert "the links in emails work" in result.stdout


def test_the_deploy_fails_when_the_emails_address_reaches_another_server():
    """The old VPS still answering at the old name: up, healthy, and not where the accounts are."""
    server = _site({"status": "ok"})
    try:
        result = _reach(f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
    assert result.returncode == 1
    assert "does not reach this site" in result.stdout and "PUBLIC_URL" in result.stdout


def test_the_deploy_fails_when_the_emails_address_reaches_nothing():
    """`https://mahoraga-app…` once the old tunnel let it go: "This site can't be reached"."""
    server = _site(None)
    port = server.server_port
    server.shutdown()
    server.server_close()
    result = _reach(f"http://127.0.0.1:{port}")
    assert result.returncode == 1
    assert "does not reach this site" in result.stdout


def test_every_deploy_checks_the_emails_address():
    """A check nobody runs is no check: `deploy.sh` runs it with the address the running site uses."""
    text = (DEPLOY / "deploy.sh").read_text(encoding="utf-8")
    assert re.search(r"^deploy/reach\.sh .*site_url", text, re.MULTILINE)


# ── the nightly backup (2026-11-20) ───────────────────────────────────────────────────────────

def _backup():
    import importlib.util

    spec = importlib.util.spec_from_file_location("backup", DEPLOY / "scripts" / "backup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_backup_is_started_with_the_databases_address_and_nothing_else_of_the_servers_settings():
    """Its unit says the key to every stored credential is absent from its environment, and gave it all of
    `server.env`, the key with it: a dump written by a process that holds the key to what is in it."""
    unit = (DEPLOY / "backup.service").read_text()
    [started] = re.findall(r"^ExecStart=(.+)$", unit, flags=re.M)
    command = started.split()

    assert command[:2] == ["/usr/bin/env", "-i"], "started with an empty environment"
    given = {word.split("=", 1)[0] for word in command[2:command.index("@REPO@/.venv/bin/python")]}
    assert given == {"PATH", "MONGODB_URI", "MONGODB_DB"}


def test_the_nightly_backup_has_time_for_its_dump_and_the_archives_copy_after_it():
    """The unit is stopped at its `TimeoutStartSec`, and the archive's copy runs after the dump in it when it
    is due (`libs.ops.archive_copy.copy_if_due`): the dump's fifteen minutes and the copy's own limit, or
    systemd stops a copy the copy itself would have let finish, and its row says running for an hour."""
    from libs.ops.archive_copy import RUN_SECONDS

    unit = (DEPLOY / "backup.service").read_text()
    [minutes] = re.findall(r"^TimeoutStartSec=(\d+)min$", unit, flags=re.M)
    assert int(minutes) >= 15 + RUN_SECONDS // 60


def test_the_api_reads_the_archive_and_the_copys_keys_where_the_code_looks():
    """Admin → Storage reads the archive's size and copies it from the API's container, which had neither."""
    import yaml

    from libs.ops.archive_copy import SSH_DIR

    api = yaml.safe_load((DEPLOY / "compose.yml").read_text())["services"]["api"]
    mounts = dict(volume.split(":", 1) for volume in api["volumes"])
    assert mounts["../archive"] == f"{api['environment']['ARCHIVE_DIR']}:ro"
    assert mounts["../certificates/archive-copy"] == f"/app/{SSH_DIR}:ro"
    assert "certificates/archive-copy" in (DEPLOY / "deploy.sh").read_text(), "made by the deploying account"


def test_only_the_newest_copy_of_the_archive_is_kept_beside_the_backups(tmp_path):
    """A whole copy of the corpus archive is written beside each night's backup. Each holds everything the
    ones before it do, so only the newest is kept, whatever its age: the old ones were kept for the backups'
    thirty days, thirty whole copies on the server's own disk (owner, 2026-12-02: "keep only the newest")."""
    import os
    import time

    month_ago, yesterday, today = time.time() - 40 * 86400, time.time() - 86400, time.time()
    for name, written in (("mahoraga-old.jsonl.gz", month_ago), ("mahoraga-new.jsonl.gz", today),
                          ("corpus-archive-20261001T0320Z.tar.gz", month_ago),
                          ("corpus-archive-20261201T0320Z.tar.gz", yesterday),
                          ("corpus-archive-20261202T0320Z.tar.gz", today)):
        (tmp_path / name).write_bytes(b"x")
        os.utime(tmp_path / name, (written, written))

    assert _backup().prune(tmp_path, 30, copies=True) == 3

    left = sorted(path.name for path in tmp_path.iterdir())
    assert left == ["corpus-archive-20261202T0320Z.tar.gz", "mahoraga-new.jsonl.gz"]


def test_no_copy_of_the_archive_goes_until_the_newest_is_checked_to_hold_all_of_it(tmp_path):
    """The owner (2026-12-02): "we should not delete any archives on the server until they are confirmed to be
    backed up". The newest copy is read back and every archive file in it compared, byte for byte, with the
    archive's own; only then do the older copies go. The day still being written is not compared."""
    import shutil
    from datetime import UTC, datetime, timedelta

    from libs.corpus.archive import ARCHIVE_FILE_NAME

    backup = _backup()
    archive, out = tmp_path / "archive", tmp_path / "backups"
    archive.mkdir(), out.mkdir()
    yesterday = ARCHIVE_FILE_NAME.format(day=f"{datetime.now(UTC) - timedelta(days=1):%Y-%m-%d}")
    today = ARCHIVE_FILE_NAME.format(day=f"{datetime.now(UTC):%Y-%m-%d}")
    (archive / yesterday).write_bytes(b"jobs of yesterday")
    (archive / today).write_bytes(b"jobs so far")
    (out / "corpus-archive-20261101T0320Z.tar.gz").write_bytes(b"an older copy")
    bundle = Path(shutil.make_archive(str(out / "corpus-archive-20261202T0320Z"), "gztar", root_dir=archive))

    (archive / today).write_bytes(b"jobs so far, and more since")
    assert backup.holds(bundle, archive), "today's file grows while it is copied, and waits for tomorrow"
    (archive / yesterday).write_bytes(b"jobs of yesterdaY")
    assert not backup.holds(bundle, archive), "a file it holds differently is not held"
    bundle.write_bytes(bundle.read_bytes()[:20])
    assert not backup.holds(bundle, archive), "nor is one cut short"

    assert backup.prune(out, 30) == 0, "and nothing of the archive goes unless the newest copy was checked"
    assert len(list(out.glob("corpus-archive-*"))) == 2
    assert sorted(path.name for path in archive.iterdir()) == sorted([yesterday, today])


# ── what the images run as, and what they are built from (2026-11-20) ─────────────────────────

DOCKERFILES = sorted((DEPLOY / "docker").glob("Dockerfile.*"))


def test_no_image_runs_as_root():
    """Every service but the sign-in broker ran as root, the one that drives a browser without its sandbox
    and three AI tools among them: a fault in any of it was root, beside the key to every stored credential.
    Each runs as an account of its own, the last word its Dockerfile says about who."""
    for dockerfile in DOCKERFILES:
        users = re.findall(r"^USER\s+(\S+)", dockerfile.read_text(), flags=re.M)
        assert users and users[-1] not in ("root", "0"), f"{dockerfile.name} runs as root"


def test_every_image_is_built_for_the_account_that_owns_the_servers_folders():
    """The services write to `logs/` and `archive/`, which the server lends them: so each image's account
    has the id of the checkout's owner, read once by the wrapper and handed to every build."""
    import yaml

    compose = yaml.safe_load((DEPLOY / "compose.yml").read_text())
    built = {name: service["build"] for name, service in compose["services"].items() if "build" in service}
    assert len(built) >= 7, "the premise: the services built here"
    for name, build in built.items():
        assert build.get("args", {}).get("APP_UID") == "${APP_UID:-1001}", name
        assert "ARG APP_UID" in (ROOT / build["dockerfile"]).read_text(), name
    assert 'export APP_UID="${APP_UID:-$(stat -c %u "$ROOT")}"' in (DEPLOY / "compose.sh").read_text()


def test_every_lane_has_a_container_that_stays_up_to_work_it():
    """**A relationship.** A lane no container works is a queue that only fills, and nothing raises: a
    person's change to their CV would sit on "Saving…" (owner, 2026-12-09: "worker down should be avoided at
    all times"). The document worker's image works the one lane named by the word a container starts it
    with, `docgen` with none (`services.docgen.__main__.WORK`), so the lane a person waits at the button on
    is never the container that takes minutes over a document; the notifier's works `notify`."""
    import yaml

    from libs.db.models import LANES
    from services.docgen.__main__ import WORK

    services = yaml.safe_load((DEPLOY / "compose.yml").read_text(encoding="utf-8"))["services"]
    worked: dict[str, str] = {}
    for name, service in services.items():
        image = (service.get("build") or {}).get("dockerfile", "")
        if service.get("restart") != "always":
            continue
        if image.endswith("Dockerfile.docgen"):
            (lane,) = service.get("command") or ["docgen"]
            assert lane in WORK, f"{name} is started with {lane!r}, which the document worker does not work"
            worked[lane] = name
        elif image.endswith("Dockerfile.notifier"):
            worked["notify"] = name

    assert set(worked) == set(LANES), f"no container stays up to work: {sorted(set(LANES) - set(worked))}"


def test_a_deploy_rebuilds_every_container_this_code_runs_in():
    """`deploy.sh` names the services it rebuilds, because `up -d` skips anything behind a profile: one left
    off its list goes on running the last commit's code and reports healthy, which the harvester did for
    hours. So the list is every service compose builds from this repository."""
    import yaml

    services = yaml.safe_load((DEPLOY / "compose.yml").read_text(encoding="utf-8"))["services"]
    built = {name for name, service in services.items() if "build" in service}
    script = (DEPLOY / "deploy.sh").read_text(encoding="utf-8")
    (listed,) = re.findall(r'^ALL_SERVICES="([^"]+)"', script, re.M)

    assert len(built) >= 8, f"the premise: compose's services are read ({built})"
    assert built == set(listed.split())


def test_a_deploy_lets_the_document_being_written_finish():
    """**A relationship, not two numbers.** Stopped, a container has Docker's ten seconds unless it is given
    more, and a call writing a CV may take `libs.llm.client.TIMEOUT_SEC`: a deploy threw away a draft the
    person's own AI plan had paid for, and the retry paid again. The worker stops after the job in hand
    (`libs.queue.worker`), so what it is given to stop in is longer than the longest call."""
    import yaml

    from libs.llm.client import TIMEOUT_SEC

    grace = yaml.safe_load((DEPLOY / "compose.yml").read_text())["services"]["docgen"]["stop_grace_period"]
    amount, unit = re.fullmatch(r"(\d+)([sm])", grace).groups()

    assert int(amount) * {"s": 1, "m": 60}[unit] > TIMEOUT_SEC


def test_the_deploy_hands_the_folders_over_before_anything_writes_to_them():
    """What the services wrote while they ran as root is root's, and the account they run as now cannot add
    to it: a log that cannot be opened, an archive that cannot be written. Handed over before the schema
    step, the first thing a deploy runs in a container."""
    script = (DEPLOY / "deploy.sh").read_text()
    handed = script.index("--user root --entrypoint chown harvester")
    assert "/var/log/jobsearch /var/lib/jobsearch/archive" in script[handed:handed + 200]
    assert handed < script.index('say "Schema"') < script.index('say "Recreating"')


def test_the_images_install_the_versions_the_gates_ran_on():
    """A build took whatever was newest that day, so an image could differ from the code the gates passed
    with nothing saying so. Every service's install names the one list of versions
    (`scripts/pin_runtime.py`), everything a service asks for that is installed here is on it, and what is
    on it is the version installed here: move a version here without the list, and this fails."""
    import importlib.util
    from importlib import metadata

    spec = importlib.util.spec_from_file_location("pin_runtime", ROOT / "scripts" / "pin_runtime.py")
    pin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pin)

    pinned = dict(line.strip().split("==") for line in pin.CONSTRAINTS.read_text().splitlines()
                  if "==" in line and not line.startswith("#"))
    assert len(pinned) > 20, "the premise: the list is read"
    for name, version in pinned.items():
        try:
            here = metadata.version(name)
            assert here == version, f"{name} is {here} here and {version} in the list"
        except metadata.PackageNotFoundError:
            continue  # not on this machine (another system's package): nothing here to disagree with it
    absent = pin.pins()[1]  # once: it walks every installed package
    asked = [name for name in pin.required() if name not in absent]
    assert asked and not [name for name in asked if name not in pinned]

    for service in pin.SERVICES:
        dockerfile = (DEPLOY / "docker" / f"Dockerfile.{service}").read_text()
        installs = re.findall(r"^RUN pip install .*$", dockerfile, flags=re.M)
        assert installs and all("-c /tmp/constraints.txt" in line for line in installs), service


def test_the_tunnel_is_a_version_somebody_chose():
    """It holds the tunnel's token, and `latest` is whatever had been published the day the server pulled."""
    [image] = re.findall(r"image:\s*(cloudflare/cloudflared\S*)", (DEPLOY / "compose.yml").read_text())
    assert re.fullmatch(r"cloudflare/cloudflared:\d{4}\.\d+\.\d+", image), image
