# API Scraping Algorithm - Auto-Detection of Maximum ID

## Problem Statement

We need to scrape user data from an API endpoint where:
- User IDs are sequential integers starting from 1
- Not all IDs exist (we get 404 errors for missing IDs)
- We don't know the maximum ID in advance
- We want to avoid unnecessary API calls

## Current Approach (Inefficient)

```
For ID = 1 to 300:
    Fetch API data for ID
    Handle success or 404 error
```

**Issues:**
- Fixed range requires manual updates
- May stop too early (missing valid IDs beyond 300)
- May make unnecessary calls (if max ID is less than 300)

## Proposed Algorithm: Adaptive Range with Consecutive Failure Detection

### Core Concept

Stop scraping when we encounter a **configurable number of consecutive 404 errors**, assuming there are no more valid IDs beyond that point.

### Algorithm Flow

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

### Visual Example

```
ID:  1  2  3  4  5  6 ... 148 149 150 151 ... 189 190 191 192 ... 220
     ✓  ✓  ✓  ✓  ✓  ✓ ... ✓   ✓   ✗   ✓   ... ✓   ✓   ✗   ✗   ... ✗
                                    ^                   ^           ^
                                    |                   |           |
                              Reset counter      404 count = 2   404 count = 20 → STOP
```

### Advantages

1. **Automatic Discovery**: No need to manually set max ID
2. **Handles Gaps**: Resets counter when finding valid IDs after 404s
3. **Efficient**: Stops automatically when reaching the end
4. **Configurable**: Adjust `MAX_CONSECUTIVE_404` based on ID sparsity

### Configuration Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `START_ID` | 1 | First ID to check |
| `MAX_CONSECUTIVE_404` | 20 | Number of consecutive 404s before stopping |
| `RATE_LIMIT_DELAY` | 0.5 | Seconds to wait between requests |

### Choosing MAX_CONSECUTIVE_404

- **Sparse IDs** (many gaps): Use higher value (30-50)
- **Dense IDs** (few gaps): Use lower value (10-20)
- **Current data** (from 1-200 test):
  - Longest gap observed: ~10 consecutive 404s (IDs 191-200)
  - Recommended: 20 (provides 2x safety margin)

### Edge Cases Handled

1. **All IDs fail**: Stops after MAX_CONSECUTIVE_404 attempts
2. **Intermittent 404s**: Counter resets on each success
3. **Network errors**: Treated as failures but logged separately
4. **API rate limiting**: Configurable delay between requests

### Performance Comparison

**Scenario**: Max ID is 250, with 30 failed IDs scattered throughout

| Approach | API Calls | Explanation |
|----------|-----------|-------------|
| Fixed range (1-300) | 300 | Continues past actual max |
| Fixed range (1-200) | 200 | Stops too early, misses 50 IDs |
| **Adaptive (MAX_404=20)** | **270** | Stops at ID 270 (250 + 20 consecutive fails) |

### Implementation Benefits

- ✅ No manual range updates needed
- ✅ Discovers new IDs automatically as they're added
- ✅ Handles sparse ID distributions gracefully
- ✅ Self-optimizing based on actual data
- ✅ Easy to tune via configuration

---

## 2026 Site Updates (verified recon, Dec 2026)

The 2026 edition of the raffle changed several assumptions above.

### IDs are no longer dense from 1

`userId=1` returns 404 in 2026 while IDs in the low thousands exist, so the
"sequential integers starting from 1" assumption no longer holds. Recommended
approach now:

1. **Binary-search the current max ID first** — probe exponentially
   (1000, 2000, 4000, …) until a stable 404 band, then narrow to the boundary.
   ~30 requests give a known ceiling regardless of roster size.
2. **Sweep 1 → max with a HIGH consecutive-404 tolerance** — gaps are expected
   anywhere in the range; a miss inside the known range is a removed account,
   not the end of data.
3. **Persist `max_id` and swept bounds in scraper state** — incremental runs
   then only probe beyond the known ceiling instead of rescanning the range.

### Response-shape details

- A miss is not just a status code: the 404 body is JSON too —
  `{"success":false,"error":"User not found"}`. Branch on both shapes.
- `accumulated_amount` arrives as a **decimal string** (e.g. `"727.00"`) —
  parse with a decimal type, never float arithmetic.
- The user object now also returns `birthdate`, `age`, `gender`,
  `complete_address` (see the schema evolution block in `schema.sql`).

### Login is cosmetic for read access

The site's `POST /api/login` returns only identity fields; the frontend stores
that response in `sessionStorage` and the dashboard then reads data from the
same unauthenticated `get-user-details` endpoint. No cookie, token, or
Authorization header is involved — a read-only scraper needs no session.

### Fail-soft rules (new)

- HTTP 401/403 (auth added mid-season) → abort run, keep last good data, alert
- HTTP 429 → honor `Retry-After`
- Repeated 5xx / network errors → abort, alert; never loop
- Keep the inter-request delay at 0.5s or higher; do not access admin routes
  if encountered

### No entries-list endpoint

There is no separate entries/receipts endpoint in 2026 — entry data is the
`number_of_entries` + `accumulated_amount` fields on user details. Since these
totals grow during the raffle, capture a snapshot whenever a total changes (see
`entry_snapshots` sketch in `schema.sql`); a flat current-values table cannot
preserve that history.
