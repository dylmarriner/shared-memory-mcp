-- Nexus shared-memory database initialisation
-- Creates separate databases for each backend that needs one.
-- Runs automatically on first postgres container start.

CREATE DATABASE honcho;
GRANT ALL PRIVILEGES ON DATABASE honcho TO nexus;

-- pgvector extension in all databases
\connect honcho
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

\connect nexus
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
