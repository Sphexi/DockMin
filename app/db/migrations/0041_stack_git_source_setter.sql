-- stack_git_source gains the user who last set the source; NULL on every existing row.
ALTER TABLE stack_git_source
    ADD COLUMN set_by_user_id INTEGER REFERENCES user (id) ON DELETE SET NULL;
