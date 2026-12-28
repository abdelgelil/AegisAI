-- Only for a brand new, empty database: creates the table that migration 001 alters.
-- Databases that already have document_chunks are left unchanged.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS document_chunks (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id  uuid NOT NULL,
  text         text NOT NULL,
  position     integer NOT NULL DEFAULT 0,
  content_hash varchar(128) NOT NULL,
  embedding    vector(1536) NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);
