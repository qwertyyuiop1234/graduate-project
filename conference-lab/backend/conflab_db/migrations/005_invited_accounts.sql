-- Only accounts created by an invitation in this conference can have their
-- temporary password reissued here. Existing/legacy accounts are never inferred.
CREATE TABLE invited_account (
    user_id INTEGER PRIMARY KEY REFERENCES user(id) ON DELETE CASCADE,
    conference_id INTEGER NOT NULL REFERENCES conference(id) ON DELETE CASCADE
);
