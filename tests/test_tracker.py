import fcntl
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from track_export import ingest


def row(uid, entries=0, amount="0.00"):
    return dict(id=uid, number_of_entries=entries, accumulated_amount=amount)


class TrackerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "sample.json"
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def load(self, *rows):
        self.source.write_text(json.dumps(rows))
        return ingest(self.db, self.source)

    def query(self, sql):
        return self.db.execute(sql).fetchall()

    def test_replay_progress_and_rollover(self):
        self.assertIsNone(self.load(row(1)))
        self.assertIsNone(self.load(row(1)))
        self.assertIsNone(self.load(row(1, 0, "2999.99")))
        self.assertEqual(self.load(row(1, 1, "0.01"), row(2, 4)),
                         "1 new users, 1 entry changes (net +1 existing entries)")
        self.assertEqual(self.query("SELECT count(*) FROM observations"), [(5,)])
        self.assertEqual(self.query("SELECT delta, delta_cents FROM history "
                                    "WHERE user_id=1 ORDER BY run_id"),
                         [(None, None), (0, 299999), (1, -299998)])

    def test_partial_export_and_ties(self):
        self.load(row(1, 1), row(2, 1), row(3))
        self.load(row(3, 1, "0.10"))
        self.assertEqual(self.query("SELECT user_id, position, run_id, remaining_cents "
                                    "FROM leaderboard ORDER BY user_id"),
                         [(1, 2, 1, 300000), (2, 2, 1, 300000), (3, 1, 2, 299990)])

    def test_duplicate_rolls_back_whole_run(self):
        self.load(row(1))
        with self.assertRaises(sqlite3.IntegrityError):
            self.load(row(1, 2), row(1, 3))
        self.assertEqual(self.query("SELECT status FROM runs ORDER BY id"),
                         [("success",), ("failed",)])
        self.assertEqual(self.query("SELECT number_of_entries FROM observations"), [(0,)])

    def test_invalid_export_does_not_establish_baseline(self):
        for invalid in [row(True), row(1, -1), row(1, False), row(1, 0, 0.1),
                        row(1, 0, "0.001"), row(1, 0, "3000.00"), row(1, 1_000_001)]:
            with self.assertRaises(ValueError):
                self.load(invalid)
        self.assertIsNone(self.load(row(1)))

    def test_decrease_warns_even_when_net_is_positive(self):
        self.load(row(1, 5), row(2, 0))
        self.assertEqual(self.load(row(1, 2), row(2, 9)),
                         "0 new users, 2 entry changes (net +6 existing entries)"
                         "; WARNING: 1 entry count(s) decreased, review history")

    def test_next_import_marks_abandoned_run_interrupted(self):
        self.load(row(1))
        with self.db:
            self.db.execute("INSERT INTO runs(started_at,status) VALUES('x','running')")
        self.load(row(1))
        self.assertEqual(self.query("SELECT status FROM runs ORDER BY id"),
                         [("success",), ("interrupted",), ("success",)])


class CommandTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        self.data.mkdir(mode=0o700)
        self.export = self.data / "sample.json"
        self.export.write_text(json.dumps([row(1)]))
        self.export.chmod(0o600)

    def run_import(self, source=None):
        script = Path(__file__).resolve().parents[1] / "track_export.py"
        return subprocess.run([sys.executable, str(script), str(source or self.export)],
                              cwd=self.root, capture_output=True, text=True, timeout=30)

    def test_creates_private_database(self):
        self.assertEqual(self.run_import().returncode, 0)
        self.assertEqual((self.data / "tracker.db").stat().st_mode & 0o777, 0o600)

    def test_rejects_unsafe_files(self):
        outside = self.root / "outside.json"
        outside.write_text(self.export.read_text())
        outside.chmod(0o600)
        self.assertEqual(self.run_import(outside).returncode, 1)
        self.export.chmod(0o644)
        self.assertEqual(self.run_import().returncode, 1)
        self.export.chmod(0o600)
        self.data.chmod(0o755)
        self.assertEqual(self.run_import().returncode, 1)
        self.assertFalse((self.data / "tracker.db").exists())

    def test_refuses_concurrent_import(self):
        with (self.data / "tracker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.run_import()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Another import is active", result.stderr)
