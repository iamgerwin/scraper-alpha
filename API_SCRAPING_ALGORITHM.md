# SWC 2026: what changed after the first implementation

The original scraper keeps current values in MariaDB and writes field-level
diffs. The December 2026 tracker needed to answer a different question:
**when did we last see a value, even if it stayed the same?**

## What we did first: adaptive stop

This is the original design, still used by `scrape_swc_data.py`. It is kept
to show the reasoning; [why it can miss records](#coverage-and-security-lessons)
is explained below.

Two claims in the original text do not match the script: network errors are
not logged separately from misses when counting toward the stop, and the
method does not guarantee that it finds new IDs or handles sparse ones.

### Problem Statement

We need to scrape user data from an API endpoint where:
- User IDs are sequential integers starting from 1
- Not all IDs exist (we get 404 errors for missing IDs)
- We don't know the maximum ID in advance
- We want to avoid unnecessary API calls

### Current Approach (Inefficient)

```
For ID = 1 to 300:
    Fetch API data for ID
    Handle success or 404 error
```

**Issues:**
- Fixed range requires manual updates
- May stop too early (missing valid IDs beyond 300)
- May make unnecessary calls (if max ID is less than 300)

### Proposed Algorithm: Adaptive Range with Consecutive Failure Detection

#### Core Concept

Stop scraping when we encounter a **configurable number of consecutive 404 errors**, assuming there are no more valid IDs beyond that point.

#### Algorithm Flow

```
1. Set starting ID = 1
2. Set consecutive_404_count = 0
3. Set MAX_CONSECUTIVE_404 = 20  // Configurable threshold

4. While True:
    a. Fetch data for current ID

    b. If successful (200):
        - Store data in database
        - Reset consecutive_404_count = 0
        - Increment ID

    c. If failed (404):
        - Increment consecutive_404_count
        - Increment ID

    d. If consecutive_404_count >= MAX_CONSECUTIVE_404:
        - Stop scraping (we've likely reached the end)
        - Report statistics

5. Done
```

#### Visual Example

```
ID:  1  2  3  4  5  6 ... 148 149 150 151 ... 189 190 191 192 ... 220
     ✓  ✓  ✓  ✓  ✓  ✓ ... ✓   ✓   ✗   ✓   ... ✓   ✓   ✗   ✗   ... ✗
                                    ^                   ^           ^
                                    |                   |           |
                              Reset counter      404 count = 2   404 count = 20 → STOP
```

#### Advantages

1. **Automatic Discovery**: No need to manually set max ID
2. **Handles Gaps**: Resets counter when finding valid IDs after 404s
3. **Efficient**: Stops automatically when reaching the end
4. **Configurable**: Adjust `MAX_CONSECUTIVE_404` based on ID sparsity

#### Configuration Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `START_ID` | 1 | First ID to check |
| `MAX_CONSECUTIVE_404` | 20 | Number of consecutive 404s before stopping |
| `RATE_LIMIT_DELAY` | 0.5 | Seconds to wait between requests |

#### Choosing MAX_CONSECUTIVE_404

- **Sparse IDs** (many gaps): Use higher value (30-50)
- **Dense IDs** (few gaps): Use lower value (10-20)
- **Current data** (from 1-200 test):
  - Longest gap observed: ~10 consecutive 404s (IDs 191-200)
  - Recommended: 20 (provides 2x safety margin)

#### Edge Cases Handled

1. **All IDs fail**: Stops after MAX_CONSECUTIVE_404 attempts
2. **Intermittent 404s**: Counter resets on each success
3. **Network errors**: Treated as failures but logged separately
4. **API rate limiting**: Configurable delay between requests

#### Performance Comparison

**Scenario**: Max ID is 250, with 30 failed IDs scattered throughout

| Approach | API Calls | Explanation |
|----------|-----------|-------------|
| Fixed range (1-300) | 300 | Continues past actual max |
| Fixed range (1-200) | 200 | Stops too early, misses 50 IDs |
| **Adaptive (MAX_404=20)** | **270** | Stops at ID 270 (250 + 20 consecutive fails) |

#### Implementation Benefits

- ✅ No manual range updates needed
- ✅ Discovers new IDs automatically as they're added
- ✅ Handles sparse ID distributions gracefully
- ✅ Self-optimizing based on actual data
- ✅ Easy to tune via configuration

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

The December 2026 review found that the site's login does not protect user
data. The dashboard reads profile data from an endpoint that requires no
session, cookie or token, so signing in changes what the page shows, not
what the server will return. A login screen is not access control. The
review also found no receipts or entry-list endpoint: only the two totals
are available, so individual purchases cannot be checked.

Report exposure privately to the operator. Require authentication and check access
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
  end. The finalization marker was first set in memory without being saved,
  so every later run would have repeated the final export. The deployment
  now saves it. Test one-time actions with a second invocation that reloads
  state from disk. Guard both dates before reusing the worker.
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
