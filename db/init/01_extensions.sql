-- WinCondition storage extensions (IMPLEMENTATION.md › Storage Architecture).
-- One Postgres instance, three roles: relational + time-series + vector.
--
-- timescaledb is also listed in the image's shared_preload_libraries, so the
-- background workers are available; this just registers the SQL objects.

CREATE EXTENSION IF NOT EXISTS timescaledb;  -- hypertables for replay time-series
CREATE EXTENSION IF NOT EXISTS vector;       -- pgvector: embeddings for RAG
