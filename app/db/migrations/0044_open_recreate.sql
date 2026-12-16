-- Recreates that started changing a container and have not been settled.

CREATE TABLE open_recreate (
    environment_id  INTEGER NOT NULL REFERENCES environment (id) ON DELETE CASCADE,
    container_id    TEXT NOT NULL CHECK (
                        length(container_id) = 64
                        AND container_id NOT GLOB '*[^0-9a-f]*'
                    ),
    name            TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 512),
    parked_name     TEXT NOT NULL CHECK (length(parked_name) BETWEEN 1 AND 512),
    was_live        INTEGER NOT NULL CHECK (was_live IN (0, 1)),
    started_at      TEXT NOT NULL CHECK (length(started_at) <= 64),
    stop_timeout    INTEGER,
    -- On the host's clock; null when it was not read or no stop was sent.
    stop_sent_at    TEXT,
    start_sent_at   TEXT,
    stack           TEXT,
    replacement_id  TEXT CHECK (
                        length(replacement_id) = 64
                        AND replacement_id NOT GLOB '*[^0-9a-f]*'
                    ),
    -- Set once the replacement runs and passed verification, which rules a rollback out.
    replaced        INTEGER NOT NULL DEFAULT 0 CHECK (replaced IN (0, 1)),
    actor_user_id   INTEGER REFERENCES user (id) ON DELETE RESTRICT,
    -- Plain values: the rule and the run may be deleted while the row waits.
    subsystem       TEXT CHECK (length(subsystem) BETWEEN 1 AND 64),
    rule_id         INTEGER,
    rule_name       TEXT,
    job_run_id      INTEGER,
    opened_at       TEXT NOT NULL,
    reported        TEXT,
    CHECK ((actor_user_id IS NULL) <> (subsystem IS NULL)),
    CHECK (replaced = 0 OR replacement_id IS NOT NULL),
    PRIMARY KEY (environment_id, container_id)
) WITHOUT ROWID;

CREATE INDEX idx_open_recreate_actor_user_id ON open_recreate (actor_user_id);
