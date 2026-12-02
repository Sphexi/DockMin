-- custom_template: Compose and Swarm stack templates owned by a user, optionally shared with
-- every user.

-- AUTOINCREMENT: a custom:<id> reference to a deleted template never resolves to a later one.
CREATE TABLE custom_template (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    title          TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 128),
    description    TEXT NOT NULL DEFAULT '' CHECK (length(description) <= 2000),
    kind           TEXT NOT NULL CHECK (kind IN ('compose', 'swarm')),
    compose_file   TEXT NOT NULL CHECK (length(CAST(compose_file AS BLOB)) BETWEEN 1 AND 131072),
    -- Entry shape and per-default sizes are not expressible without a subquery; the JSON
    -- ceiling allows for every default escaped.
    variables      TEXT NOT NULL DEFAULT '[]' CHECK (
                       length(CAST(variables AS BLOB)) <= 524288
                   ),
    owner_user_id  INTEGER REFERENCES user (id) ON DELETE SET NULL,
    shared         INTEGER NOT NULL DEFAULT 0 CHECK (shared IN (0, 1)),
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    -- json_type raises on malformed text, so validity is tested first.
    CHECK (
        CASE
            WHEN json_valid(variables) THEN
                json_type(variables) = 'array' AND json_array_length(variables) <= 100
            ELSE 0
        END
    )
);

CREATE INDEX idx_custom_template_owner ON custom_template (owner_user_id)
    WHERE owner_user_id IS NOT NULL;
