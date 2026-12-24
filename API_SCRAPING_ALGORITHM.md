# SWC 2026: what changed after the first implementation

The original scraper keeps current values in MariaDB and writes field-level
diffs. The December 2026 tracker needed to answer a different question:
**when did we last see a value, even if it stayed the same?**

## What the totals mean

Each ₱3,000 of eligible purchases earns one coupon. `number_of_entries`
counts earned coupons. `accumulated_amount` is the remainder toward the
next coupon. For example, going from 0 entries and ₱2,999.99 to 1 entry
and ₱0.01 implies a net increase of two centavos in credited value:

```
change in credited centavos = 300000 × entry delta + progress delta in cents
```

The negative progress delta in this example is normal. The totals alone
cannot establish receipt amounts, purchase times, refunds or actual spend.
The offline importer parses decimal strings into integer centavos and rejects
out-of-range progress. Review the campaign rules before changing that limit.

## Audit design

| Question | Original script | 2026 offline tracker |
| --- | --- | --- |
| Did the job finish? | Console output | `runs` with UTC times and status |
| Did we observe this ID? | Current row and field edits | One `observations` row per run and supplied ID |
| What changed? | Text values in `audit_trail` | `history` with typed deltas from `lag()` |
| Who is ahead? | Query current rows | `leaderboard` ranks by entries, then progress |

The local deployment writes both snapshots and observations. The [SQLite
schema](tracker.sql) derives change points from observations to avoid dual
writes. The first observation has null deltas. For a stable display, sort
equal ranks by `user_id`. A partial export leaves earlier values in the
leaderboard; check `run_id` for freshness. Missing rows give no evidence
of deletion. Backfilling old changes cannot recover unchanged observations.

The importer commits a running marker, then writes the whole export and
its success status together. A duplicate or invalid record rolls back the
batch. The next writer marks abandoned runs interrupted under an exclusive
file lock. `observed_at` is the import start time. Importing an old file
again creates a new measurement and can reverse a newer value.

## Coverage and security lessons

The original script's `max_consecutive_404` counter also counts transport
and parsing failures. A long empty prefix can stop it before the first
record. The earlier binary-search proposal also assumed that ID existence
was monotonic. With IDs 1 and 3 present and 2 absent, a miss at 2 says
nothing about 3. Use an authorized roster or export with a declared scope
and reconcile counts against it before claiming complete coverage.

The 2026 review identified a server-side access control concern. Report
exposure privately to the operator. Require authentication and check access
to each requested record on the server. Test with two synthetic accounts:
anonymous reads must fail, each account may read its own permitted fields,
and cross-account reads must disclose no profile data. Keep personal data
out of logs, traces, fixtures and public reports. Treat pseudonymous IDs
and their history as sensitive too.

For an authorized integration, stop on access denials, respect `Retry-After`,
and preserve the last successful data on service failures. An HTML error
page cannot establish whether a record exists. Bound the entire job:
socket timeouts alone may leave DNS resolution waiting.

## Lessons from operating the separate tracker

- **Scheduling:** the revised schedule is midnight and noon Asia/Manila
  (`0 0,12 * * *` in that zone), December 1, 2026 through January 31, 2027
  inclusive. The worker reads the start date but currently only checks the
  end. It sets a finalization marker in memory without saving it. Before
  relying on one-time archival, guard both dates, persist the marker after
  a verified archive and test a second invocation in a fresh process.
- **Dashboard:** rebuilding NocoDB tables repeatedly exhausted the SQLite
  connection pool. Reuse matching schemas, add missing tables and reserve
  rebuilds for incompatible changes. Verify record reads after publishing.
  Keep the database authoritative and refresh the projection independently
  of notifications, since progress-only changes are silent.
- **Review:** check decreases and large gains against actual observations
  for that ID. A successful run can omit an ID. A delayed upload can look
  like a sudden gain. These signals alone cannot establish fraud.

The [offline example](README.md#2026-tracker-try-it-offline) includes the
importer and views. Scheduling, archival, live collection, profile matching
and dashboard publishing remain outside this example.
