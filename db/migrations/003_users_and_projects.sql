-- Aegis auth and owned projects, isolated from the legacy organization schema.
BEGIN;

CREATE TABLE aegis_auth_users (
  id            uuid PRIMARY KEY,
  name          varchar(160) NOT NULL,
  email         varchar(320) NOT NULL,
  position      varchar(120) NOT NULL,
  role          varchar(32) NOT NULL CHECK (role IN ('END_USER', 'CLIENT_ADMIN', 'SECURITY_AUDITOR')),
  status        varchar(16) NOT NULL CHECK (status IN ('active', 'pending')),
  password_hash varchar(256) NOT NULL,
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_aegis_auth_users_email_lower ON aegis_auth_users (lower(email));

CREATE TABLE aegis_projects (
  id           uuid PRIMARY KEY,
  owner_id     uuid NOT NULL REFERENCES aegis_auth_users(id) ON DELETE CASCADE,
  name         varchar(160) NOT NULL,
  description  text,
  endpoint_url varchar(2048),
  status       varchar(24) NOT NULL DEFAULT 'active',
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_aegis_projects_owner_id ON aegis_projects (owner_id);

COMMIT;
