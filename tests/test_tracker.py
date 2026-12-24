import json
import sqlite3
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
                        row(1, 0, "0.001"), row(1, 0, "3000.00")]:
            with self.assertRaises(ValueError):
                self.load(invalid)
        self.assertIsNone(self.load(row(1)))
