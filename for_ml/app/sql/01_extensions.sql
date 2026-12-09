-- Every feature in this demo is an extension: new types, functions,
-- operators and index methods plugged into a stock PostgreSQL 16 server.
CREATE EXTENSION IF NOT EXISTS vector;       -- pgvector
CREATE EXTENSION IF NOT EXISTS postgis;      -- PostGIS
CREATE EXTENSION IF NOT EXISTS timescaledb;  -- TimescaleDB (preloaded via shared_preload_libraries)
CREATE EXTENSION IF NOT EXISTS plpython3u;   -- PL/Python ("u" = untrusted: superuser-only, full Python)

CREATE SCHEMA IF NOT EXISTS ml;  -- the in-database ML helpers (PostgresML-style API)
CREATE SCHEMA IF NOT EXISTS py;  -- general PL/Python helpers
