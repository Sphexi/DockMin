ALTER TABLE notification_channel
    ADD COLUMN include_output INTEGER NOT NULL DEFAULT 0 CHECK (include_output IN (0, 1));

INSERT OR IGNORE INTO notification_subscription (channel_id, event_type)
SELECT channel_id, 'container_restarted_by_automation'
FROM notification_subscription
WHERE event_type = 'automation_run_succeeded';
