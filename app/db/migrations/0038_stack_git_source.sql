-- stack_git_source: the repository, ref and Compose path a Git-backed stack is read from, its
-- credential, and the commits it last saw, stored and deployed.

-- AUTOINCREMENT: secrets are sealed against the row id, which is never reissued.
CREATE TABLE stack_git_source (
    id                           INTEGER PRIMARY KEY AUTOINCREMENT,
    stack_id                     INTEGER NOT NULL UNIQUE REFERENCES stack (id) ON DELETE CASCADE,
    repository_url               TEXT NOT NULL CHECK (
                                     length(repository_url) BETWEEN 1 AND 400
                                     AND repository_url LIKE 'https://%'
                                     AND repository_url NOT GLOB '*[^ -~]*'
                                 ),
    ref_kind                     TEXT NOT NULL CHECK (ref_kind IN ('branch', 'tag', 'commit')),
    ref_name                     TEXT NOT NULL CHECK (
                                     length(ref_name) BETWEEN 1 AND 255
                                     AND ref_name NOT GLOB '*[^A-Za-z0-9._/-]*'
                                 ),
    compose_path                 TEXT NOT NULL CHECK (
                                     length(compose_path) BETWEEN 1 AND 256
                                     AND compose_path NOT GLOB '*[^A-Za-z0-9._/-]*'
                                     AND compose_path NOT GLOB '/*'
                                     AND compose_path NOT GLOB '*/'
                                     AND compose_path NOT GLOB '*//*'
                                 ),
    username                     TEXT
                                 CHECK (username IS NULL OR length(username) BETWEEN 1 AND 256),
    secret_kind                  TEXT NOT NULL CHECK (secret_kind IN ('none', 'static', 'derived')),
    -- No format CHECK: a row is inserted with an empty placeholder and sealed by a later
    -- statement in the same transaction.
    secret_ciphertext            TEXT,
    derived_secret_ciphertext    TEXT,
    derived_secret_expires_at    TEXT,
    derived_secret_refreshed_at  TEXT,
    remote_commit                TEXT CHECK (
                                     remote_commit IS NULL
                                     OR (length(remote_commit) = 40 AND remote_commit NOT GLOB '*[^0-9a-f]*')
                                 ),
    stored_commit                TEXT CHECK (
                                     stored_commit IS NULL
                                     OR (length(stored_commit) = 40 AND stored_commit NOT GLOB '*[^0-9a-f]*')
                                 ),
    deployed_commit              TEXT CHECK (
                                     deployed_commit IS NULL
                                     OR (length(deployed_commit) = 40 AND deployed_commit NOT GLOB '*[^0-9a-f]*')
                                 ),
    last_checked_at              TEXT,
    -- A product reason code, never text from the remote server.
    last_check_code              TEXT CHECK (
                                     last_check_code IS NULL
                                     OR (
                                         length(last_check_code) BETWEEN 1 AND 64
                                         AND last_check_code NOT GLOB '*[^a-z_]*'
                                     )
                                 ),
    created_at                   TEXT NOT NULL,
    updated_at                   TEXT NOT NULL,
    CHECK (
        ref_kind <> 'commit'
        OR (length(ref_name) = 40 AND ref_name NOT GLOB '*[^0-9a-f]*')
    ),
    CHECK (
        secret_kind <> 'none'
        OR (
            secret_ciphertext IS NULL
            AND derived_secret_ciphertext IS NULL
            AND derived_secret_expires_at IS NULL
            AND derived_secret_refreshed_at IS NULL
        )
    ),
    CHECK (secret_kind = 'none' OR secret_ciphertext IS NOT NULL),
    CHECK (
        secret_kind = 'derived'
        OR (
            derived_secret_ciphertext IS NULL
            AND derived_secret_expires_at IS NULL
            AND derived_secret_refreshed_at IS NULL
        )
    ),
    CHECK (
        (derived_secret_ciphertext IS NULL AND derived_secret_expires_at IS NULL)
        OR (derived_secret_ciphertext IS NOT NULL AND derived_secret_expires_at IS NOT NULL)
    )
);
