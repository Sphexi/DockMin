-- activity_event rebuilt with a check on the shape of a subsystem name, every row copied with its
-- id and every index recreated, and an index for the events of one stack.

CREATE TABLE activity_event_new (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    category         TEXT NOT NULL CHECK (
                         category IN ('authentication', 'user_action', 'automation')
                     ),
    actor_type       TEXT NOT NULL CHECK (actor_type IN ('user', 'subsystem', 'anonymous')),
    actor_user_id    INTEGER REFERENCES user (id) ON DELETE RESTRICT,
    actor_subsystem  TEXT CHECK (
                         actor_subsystem IS NULL
                         OR (
                             length(actor_subsystem) BETWEEN 1 AND 64
                             AND actor_subsystem GLOB '[a-z]*-*'
                             AND actor_subsystem NOT GLOB '*[^a-z0-9-]*'
                             AND actor_subsystem NOT GLOB '*--*'
                             AND actor_subsystem NOT GLOB '*-'
                         )
                     ),
    rule_id          INTEGER REFERENCES automation_rule (id) ON DELETE SET NULL,
    job_run_id       INTEGER REFERENCES job_run (id) ON DELETE SET NULL,
    environment_id   INTEGER REFERENCES environment (id) ON DELETE SET NULL,
    target_type      TEXT NOT NULL,
    target_id        TEXT,
    action           TEXT NOT NULL,
    result           TEXT NOT NULL CHECK (result IN ('success', 'failure')),
    detail           TEXT,
    occurred_at      TEXT NOT NULL,
    request_id       TEXT CHECK (
                         request_id IS NULL OR (
                             length(request_id) BETWEEN 1 AND 64
                             AND request_id NOT GLOB '*[^A-Za-z0-9._-]*'
                         )
                     ),
    CHECK (
        (actor_type = 'user' AND actor_user_id IS NOT NULL AND actor_subsystem IS NULL)
        OR (actor_type = 'subsystem' AND actor_subsystem IS NOT NULL AND actor_user_id IS NULL)
        OR (actor_type = 'anonymous' AND actor_user_id IS NULL AND actor_subsystem IS NULL)
    )
);

INSERT INTO activity_event_new (
    id, category, actor_type, actor_user_id, actor_subsystem, rule_id, job_run_id,
    environment_id, target_type, target_id, action, result, detail, occurred_at, request_id
)
SELECT
    id, category, actor_type, actor_user_id, actor_subsystem, rule_id, job_run_id,
    environment_id, target_type, target_id, action, result, detail, occurred_at, request_id
FROM activity_event
ORDER BY id;

-- The copy leaves the sequence at the highest surviving id; a pruned id must never be reissued.
DELETE FROM sqlite_sequence WHERE name = 'activity_event_new';

INSERT INTO sqlite_sequence (name, seq)
SELECT 'activity_event_new', max(seq, (SELECT coalesce(max(id), 0) FROM activity_event_new))
FROM sqlite_sequence
WHERE name = 'activity_event';

DROP TABLE activity_event;

ALTER TABLE activity_event_new RENAME TO activity_event;

CREATE INDEX idx_activity_event_occurred_at ON activity_event (occurred_at);

CREATE INDEX idx_activity_event_category ON activity_event (category, occurred_at);

CREATE INDEX idx_activity_event_target
    ON activity_event (environment_id, target_type, target_id, occurred_at);

CREATE INDEX idx_activity_event_actor_subsystem
    ON activity_event (actor_subsystem, occurred_at)
    WHERE actor_subsystem IS NOT NULL;

CREATE INDEX idx_activity_event_actor_user_id
    ON activity_event (actor_user_id, occurred_at)
    WHERE actor_user_id IS NOT NULL;

CREATE INDEX idx_activity_event_environment ON activity_event (environment_id, occurred_at);

CREATE INDEX idx_activity_event_rule_id
    ON activity_event (rule_id, occurred_at)
    WHERE rule_id IS NOT NULL;

CREATE INDEX idx_activity_event_job_run_id
    ON activity_event (job_run_id)
    WHERE job_run_id IS NOT NULL;

CREATE INDEX idx_activity_event_action ON activity_event (action, occurred_at);

CREATE INDEX idx_activity_event_request_id
    ON activity_event (request_id, occurred_at)
    WHERE request_id IS NOT NULL;

CREATE INDEX idx_activity_event_stack
    ON activity_event (environment_id, lower(target_id), occurred_at)
    WHERE target_type = 'stack';
