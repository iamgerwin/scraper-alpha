"""Import authorized SWC totals into a private, local SQLite history (POSIX)."""
import argparse
import fcntl
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


# Sanity bound, far above any plausible count; larger values mean a bad export.
MAX_ENTRIES = 1_000_000


def now():
    return datetime.now(timezone.utc).isoformat()


def records(source):
    rows = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected a nonempty export")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid row")
        uid = row.get("id")
        entries = row.get("number_of_entries")
        amount = row.get("accumulated_amount")
        if (type(uid) is not int or uid <= 0 or
                type(entries) is not int or not 0 <= entries <= MAX_ENTRIES or
                not isinstance(amount, str) or
                not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,2})?", amount)):
            raise ValueError("invalid totals")
        cents = int(Decimal(amount) * 100)
        if cents >= 300000:
            raise ValueError("progress outside the 2026 coupon range")
        yield uid, entries, cents


def ingest(db, source):
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(Path(__file__).with_name("tracker.sql").read_text())
    with db:
        db.execute("UPDATE runs SET status='interrupted', finished_at=? "
                   "WHERE status='running'", (now(),))
        rid = db.execute("INSERT INTO runs(started_at,status) VALUES(?,'running')",
                         (now(),)).lastrowid
    try:
        with db:
            db.executemany("INSERT INTO observations VALUES(?,?,?,?)",
                           ((rid, *row) for row in records(source)))
            db.execute("UPDATE runs SET status='success', finished_at=? WHERE id=?",
                       (now(), rid))
            new, changes, net, drops = db.execute("""
                SELECT count(*) FILTER (WHERE delta IS NULL),
                       count(*) FILTER (WHERE delta <> 0), coalesce(sum(delta), 0),
                       count(*) FILTER (WHERE delta < 0)
                FROM history WHERE run_id=?
            """, (rid,)).fetchone()
            baseline = not db.execute(
                "SELECT 1 FROM runs WHERE status='success' AND id < ? LIMIT 1",
                (rid,)).fetchone()
    except Exception:
        with db:
            db.execute("UPDATE runs SET status='failed', finished_at=? WHERE id=?",
                       (now(), rid))
        raise
    if not baseline and (new or changes):
        summary = f"{new} new users, {changes} entry changes (net {net:+d} existing entries)"
        if drops:
            summary += f"; WARNING: {drops} entry count(s) decreased, review history"
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="private JSON file under data/")
    args = parser.parse_args()
    os.umask(0o077)
    data = Path.cwd() / "data"
    try:
        data.mkdir(mode=0o700, exist_ok=True)
        source = args.export.resolve()
        if (data.is_symlink() or data.stat().st_mode & 0o077 or
                not source.is_relative_to(data) or not source.is_file() or
                source.stat().st_mode & 0o077):
            sys.exit("Use a private export (0600) inside data/ (0700).")
        with (data / "tracker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with closing(sqlite3.connect(data / "tracker.db")) as db:
                summary = ingest(db, source)
        if summary:
            print(summary)
    except BlockingIOError:
        sys.exit("Another import is active.")
    except (OSError, sqlite3.Error, ValueError, OverflowError, RecursionError):
        sys.exit("Import failed; check the export and local storage.")


if __name__ == "__main__":
    main()
