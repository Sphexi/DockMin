-- What keeps an updating rule from trying a target again, filled from each rule's newest events.

CREATE TABLE updater_hold (
    rule_id                INTEGER NOT NULL REFERENCES automation_rule (id) ON DELETE CASCADE,
    environment_id         INTEGER NOT NULL REFERENCES environment (id) ON DELETE CASCADE,
    target_type            TEXT NOT NULL CHECK (target_type IN ('container', 'service', 'stack')),
    target_id              TEXT NOT NULL,
    kind                   TEXT NOT NULL CHECK (
                               kind IN (
                                   'credential_refusal', 'rollback', 'recreate_refusal',
                                   'redeploy_refusal', 'update_refusal', 'force_update_refusal',
                                   'renewal_refusal'
                               )
                           ),
    held_at                TEXT NOT NULL,
    -- 0 when what the hold compares could not be read: it then holds whatever a run would do.
    is_known               INTEGER NOT NULL DEFAULT 1 CHECK (is_known IN (0, 1)),
    reason                 TEXT,
    -- A JSON array of [reference, reason] pairs.
    refusals               TEXT CHECK (refusals IS NULL OR json_valid(refusals)),
    digest                 TEXT,
    image_id               TEXT,
    awaits_swarm_rollback  INTEGER NOT NULL DEFAULT 0 CHECK (awaits_swarm_rollback IN (0, 1)),
    PRIMARY KEY (rule_id, environment_id, target_type, target_id, kind)
) WITHOUT ROWID;

CREATE INDEX idx_updater_hold_environment_id ON updater_hold (environment_id);

-- The events that start or end a hold. `detail` is null when it is not a JSON object.
CREATE TABLE hold_event AS
SELECT
    e.id, e.rule_id, e.environment_id, e.target_type, e.target_id, e.action, e.result,
    e.occurred_at, r.updated_at AS rule_updated_at,
    CASE WHEN json_valid(e.detail) THEN
        CASE WHEN json_type(e.detail) = 'object' THEN e.detail END
    END AS detail
FROM automation_rule r
JOIN activity_event e
    ON e.rule_id = r.id
    AND e.environment_id = r.environment_id
    AND e.actor_subsystem = r.subsystem
WHERE r.subsystem IN ('container-updater', 'webhook-receiver')
    AND e.target_id IS NOT NULL
    AND (e.target_type, e.action) IN (
        VALUES
        ('container', 'image_update_refused'),
        ('container', 'container_recreated'),
        ('container', 'container_update_rolled_back'),
        ('service', 'image_update_refused'),
        ('service', 'service_updated'),
        ('service', 'service_rolled_back'),
        ('service', 'service_force_updated'),
        ('service', 'service_credentials_refreshed'),
        ('stack', 'image_update_refused'),
        ('stack', 'stack_redeployed')
    );

-- A refusal stands until the rule next acts on the target.
INSERT INTO updater_hold (
    rule_id, environment_id, target_type, target_id, kind, held_at, is_known, refusals
)
SELECT
    rule_id, environment_id, target_type, target_id, 'credential_refusal', occurred_at,
    refused IS NOT NULL,
    -- Each item is split at its last '='; text cut before the '=' keeps no reason.
    CASE WHEN refused IS NOT NULL THEN (
        SELECT json_group_array(
            CASE WHEN head = '' THEN json_array(item, NULL)
            ELSE json_array(
                substr(item, 1, length(head) - 1), substr(item, length(head) + 1)
            ) END
        )
        FROM (
            SELECT value AS item, rtrim(value, replace(value, '=', '')) AS head
            FROM json_each('[' || replace(json_quote(refused), ',', '","') || ']')
            ORDER BY key
        )
    ) END
FROM (
    SELECT
        *,
        CASE WHEN json_type(detail, '$.refused') = 'text'
            THEN json_extract(detail, '$.refused') END AS refused,
        row_number() OVER (
            PARTITION BY rule_id, target_type, target_id ORDER BY occurred_at DESC, id DESC
        ) AS position
    FROM hold_event
    WHERE action IN (
        'image_update_refused', 'container_recreated', 'stack_redeployed', 'service_updated',
        'service_credentials_refreshed'
    )
)
WHERE position = 1 AND action = 'image_update_refused' AND rule_updated_at <= occurred_at;

-- A rollback stands until the rule next updates the target.
INSERT INTO updater_hold (
    rule_id, environment_id, target_type, target_id, kind, held_at, is_known, digest, image_id,
    awaits_swarm_rollback
)
SELECT
    rule_id, environment_id, target_type, target_id, 'rollback', occurred_at,
    is_known, CASE WHEN is_known THEN digest END, CASE WHEN is_known THEN image_id END,
    action = 'service_updated' AND result = 'success'
FROM (
    SELECT
        *,
        detail IS NOT NULL
            AND coalesce(digest_type, 'null') IN ('text', 'null')
            AND coalesce(image_type, 'null') IN ('text', 'null') AS is_known
    FROM (
        SELECT
            *,
            json_extract(detail, '$.verify_failure') AS verify_failure,
            json_type(detail, digest_path) AS digest_type,
            json_extract(detail, digest_path) AS digest,
            CASE WHEN target_type = 'container'
                THEN json_type(detail, '$.image_after') END AS image_type,
            CASE WHEN target_type = 'container'
                THEN json_extract(detail, '$.image_after') END AS image_id,
            row_number() OVER (
                PARTITION BY rule_id, target_type, target_id ORDER BY occurred_at DESC, id DESC
            ) AS position
        FROM (
            SELECT
                *,
                CASE action WHEN 'service_rolled_back' THEN '$.failed_digest'
                    ELSE '$.digest_after' END AS digest_path
            FROM hold_event
            WHERE action IN (
                'container_recreated', 'container_update_rolled_back', 'service_updated',
                'service_rolled_back'
            )
        )
    )
)
WHERE position = 1
    AND rule_updated_at <= occurred_at
    AND (NOT is_known OR digest IS NOT NULL OR image_id IS NOT NULL)
    AND CASE action
        WHEN 'container_update_rolled_back' THEN verify_failure IS NOT 'interrupted'
        WHEN 'service_rolled_back' THEN 1
        WHEN 'service_updated' THEN
            detail IS NULL
            OR (
                result = 'failure'
                AND verify_failure IN ('rolled_back_by_swarm', 'rollback_paused')
            )
            OR (result = 'success' AND verify_failure IS 'still_updating')
        ELSE 0
    END;

-- The newest redeploy of a Swarm stack, which Swarm itself may have rolled back.
INSERT INTO updater_hold (
    rule_id, environment_id, target_type, target_id, kind, held_at, awaits_swarm_rollback
)
SELECT rule_id, environment_id, 'stack', target_id, 'rollback', max(occurred_at), 1
FROM hold_event
WHERE action = 'stack_redeployed'
    AND EXISTS (
        SELECT 1 FROM stack s
        WHERE s.environment_id = hold_event.environment_id
            AND s.name = hold_event.target_id
            AND s.kind = 'swarm'
    )
GROUP BY rule_id, environment_id, target_id
HAVING max(rule_updated_at) <= max(occurred_at);

-- A failure a retry would repeat stands until the rule next tries the same thing.
INSERT INTO updater_hold (
    rule_id, environment_id, target_type, target_id, kind, held_at, is_known, reason
)
SELECT
    rule_id, environment_id, target_type, target_id,
    CASE action
        WHEN 'container_recreated' THEN 'recreate_refusal'
        WHEN 'stack_redeployed' THEN 'redeploy_refusal'
        WHEN 'service_updated' THEN 'update_refusal'
        WHEN 'service_force_updated' THEN 'force_update_refusal'
        ELSE 'renewal_refusal'
    END,
    occurred_at, is_known, CASE WHEN is_known THEN reason END
FROM (
    SELECT
        *,
        detail IS NOT NULL AND coalesce(json_type(detail, '$.reason'), 'null') IN ('text', 'null')
            AS is_known,
        json_extract(detail, '$.reason') AS reason,
        row_number() OVER (
            PARTITION BY rule_id, target_type, target_id, action
            ORDER BY occurred_at DESC, id DESC
        ) AS position
    FROM hold_event
    WHERE action IN (
        'container_recreated', 'stack_redeployed', 'service_updated', 'service_force_updated',
        'service_credentials_refreshed'
    )
)
WHERE position = 1
    AND result = 'failure'
    AND rule_updated_at <= occurred_at
    AND (
        NOT is_known
        OR (action, reason) IN (
            VALUES
            ('container_recreated', 'restricted_option'),
            ('container_recreated', 'not_recreatable'),
            ('container_recreated', 'invalid'),
            ('stack_redeployed', 'restricted'),
            ('stack_redeployed', 'refused_construct'),
            ('stack_redeployed', 'invalid'),
            ('stack_redeployed', 'would_remove'),
            ('stack_redeployed', 'would_create'),
            ('stack_redeployed', 'drifted'),
            ('service_updated', 'restricted'),
            ('service_force_updated', 'restricted'),
            ('service_credentials_refreshed', 'legacy_networks')
        )
    );

DROP TABLE hold_event;
