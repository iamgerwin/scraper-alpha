-- SQLite only. A run represents one imported export.
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL CHECK (status IN ('running','success','failed','interrupted'))
);

CREATE TABLE IF NOT EXISTS observations (
    run_id INTEGER NOT NULL REFERENCES runs(id),
    user_id INTEGER NOT NULL,
    number_of_entries INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    PRIMARY KEY (run_id, user_id)
);
CREATE INDEX IF NOT EXISTS by_user ON observations(user_id, run_id);

-- Derive change points from the audit log so the two cannot diverge.
CREATE VIEW IF NOT EXISTS history AS
WITH changes AS (
    SELECT o.*, r.started_at AS observed_at,
           number_of_entries - lag(number_of_entries) OVER w AS delta,
           amount_cents - lag(amount_cents) OVER w AS delta_cents
    FROM observations o JOIN runs r ON r.id = o.run_id
    WHERE r.status = 'success'
    WINDOW w AS (PARTITION BY user_id ORDER BY run_id)
)
SELECT * FROM changes WHERE delta IS NULL OR delta <> 0 OR delta_cents <> 0;

CREATE VIEW IF NOT EXISTS leaderboard AS
WITH latest AS (
    SELECT user_id, max(run_id) AS run_id
    FROM observations JOIN runs ON runs.id = run_id
    WHERE status = 'success' GROUP BY user_id
)
SELECT rank() OVER (ORDER BY number_of_entries DESC, amount_cents DESC) AS position,
       user_id, run_id, number_of_entries, amount_cents,
       300000 - amount_cents AS remaining_cents
FROM observations JOIN latest USING (user_id, run_id);
