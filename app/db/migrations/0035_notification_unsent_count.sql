-- Per channel and key, the events not queued because the channel already held its limit of
-- unsent rows of that key.

CREATE TABLE notification_unsent_count (
    channel_id  INTEGER NOT NULL REFERENCES notification_channel (id) ON DELETE CASCADE,
    event_type  TEXT NOT NULL CHECK (
                    length(event_type) BETWEEN 1 AND 64 AND event_type NOT GLOB '*[^a-z_]*'
                ),
    count       INTEGER NOT NULL CHECK (count > 0),
    PRIMARY KEY (channel_id, event_type)
) WITHOUT ROWID;

CREATE INDEX idx_notification_outbox_channel_event_type
    ON notification_outbox (channel_id, event_type);
