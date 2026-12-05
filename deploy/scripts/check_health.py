"""Evaluate the platform's health and email the operator when something needs them."""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from libs.db import database
from libs.mail import sender_from_env
from libs.obs import audit, configure
from libs.ops import Alert, evaluate, platform_health, render
from libs.ops.announce import announce

logger = logging.getLogger("health")


# Every timer the platform depends on, and it is the list of unit files in `deploy/` rather than a
# second copy of it. Written out, it named `linkedin` and `notify-dispatch` for six days after both
# were deliberately deleted (ROADMAP 6ar: three timers, down from five — the LinkedIn pass rides the
# harvest tick and the dispatcher runs inside the notifier's own loop). So every run reported
# "TIMERS NOT ENABLED" and told the operator to install two units that do not exist, which is a
# message that cannot be false and therefore is not information (CLAUDE.md §8).
REQUIRED_TIMERS = tuple(sorted(
    path.stem for path in (Path(__file__).resolve().parents[1]).glob("*.timer")))

# What the exit code means. **`WARN_EXIT` is deliberately not 1**: that is what an uncaught exception
# returns, `health.service` tolerated 1 so a warning would not page, and the two together meant a
# crashing health check reported success for thirteen days while nothing was checked.
WARN_EXIT = 3
PAGE_EXIT = 2


def missing_timers() -> list[str]:
    """Which required timers are not enabled."""
    import shutil
    import subprocess

    if not shutil.which("systemctl"):
        return []
    missing = []
    for unit in REQUIRED_TIMERS:
        result = subprocess.run(["systemctl", "is-enabled", f"{unit}.timer"],
                                capture_output=True, text=True, check=False)
        if result.stdout.strip() != "enabled":
            missing.append(unit)
    return missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email-on", choices=("never", "page", "warn"), default="page",
                        help="lowest severity worth an email (default: page)")
    parser.add_argument("--to", default=os.environ.get("ADMIN_EMAILS", "").split(",")[0].strip(),
                        help="operator address; defaults to the first of ADMIN_EMAILS")
    args = parser.parse_args(argv)

    configure("health")
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    db = database()
    state = platform_health(db)
    alerts = evaluate(state)

    absent = missing_timers()
    summary = render(alerts)
    if absent:
        # Prepended rather than appended: it is the finding that explains the others.
        summary = ("TIMERS NOT ENABLED: " + ", ".join(absent)
                   + "\n  Fix with: sudo deploy/install-units.sh\n\n" + summary)
    print(f"{state.corpus_rows:,} corpus rows, {state.users_active} active users, "
          f"{state.database_bytes / 1e9:.1f} GB on a disk {state.disk_used_bytes / 1e9:.0f} of "
          f"{state.disk_total_bytes / 1e9:.0f} GB full")
    for lane in state.lanes:
        print(f"  {lane.lane:8} ready={lane.ready:<5} claimed={lane.claimed:<4} "
              f"dead={lane.dead:<4} oldest={lane.oldest_ready_min or 0:.0f}m")
    print()
    print(summary)

    paging = [alert for alert in alerts if alert.pages]
    if absent:
        # A missing timer pages.
        paging.append(f"timers not enabled: {', '.join(absent)}")
    # Each new one in the admins' bells and browsers (`libs.notify.admins`), once, a missing timer too.
    timers = [Alert("page", "timers", f"Timers not enabled: {', '.join(absent)}.",
                    "Run sudo deploy/install-units.sh on the server.")] if absent else []
    told = announce(db, alerts + timers)
    audit(logger, "health.checked", alerts=len(alerts), paging=len(paging),
          corpus=state.corpus_rows, timers_missing=len(absent), told=told)

    threshold_met = (args.email_on == "warn" and alerts) or (args.email_on == "page" and paging)
    if threshold_met and args.to:
        subject = (f"[job-search] {len(paging)} paging" if paging
                   else f"[job-search] {len(alerts)} warning(s)")
        try:
            sender_from_env().send(args.to, subject, summary)
            print(f"\nemailed {args.to}")
        except Exception as exc:
            # The exit code still carries the signal, which is the reason it is the interface.
            print(f"\nALERT EMAIL FAILED ({type(exc).__name__}) — the exit code still reports it",
                  file=sys.stderr)

    return PAGE_EXIT if paging else (WARN_EXIT if alerts else 0)


if __name__ == "__main__":
    raise SystemExit(main())
