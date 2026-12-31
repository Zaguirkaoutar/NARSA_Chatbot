CREATE TABLE IF NOT EXISTS auth_tokens (
    jti UUID PRIMARY KEY,
    family_id UUID NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_type VARCHAR(16) NOT NULL CHECK (token_type IN ('access', 'refresh')),
    issued_at TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    replaced_by_jti UUID REFERENCES auth_tokens(jti) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_auth_tokens_family_active
    ON auth_tokens(family_id) WHERE revoked_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_auth_tokens_user_id ON auth_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_auth_tokens_expires_at ON auth_tokens(expires_at);
