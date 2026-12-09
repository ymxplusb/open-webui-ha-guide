#!/usr/bin/env bash
# Runs ONCE, on first start of an empty /srv/postgres/data (official image docker-entrypoint-initdb.d).
# Creates the Open WebUI role + database and the pgvector extension (so the app does not need superuser;
# the app sets PGVECTOR_CREATE_EXTENSION=false (BUILD-PLAN; config.py v0.13.4 line 641), so this is the ONLY place it is created).
# The password comes from OPENWEBUI_DB_PASSWORD in secrets.env and is read with psql \getenv (psql 15+), never argv.
set -euo pipefail
: "${OPENWEBUI_DB_PASSWORD:?OPENWEBUI_DB_PASSWORD missing from secrets.env}"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
\getenv pw OPENWEBUI_DB_PASSWORD
CREATE ROLE openwebui LOGIN PASSWORD :'pw';
CREATE DATABASE openwebui OWNER openwebui ENCODING 'UTF8' TEMPLATE template0;
\connect openwebui
CREATE EXTENSION IF NOT EXISTS vector;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO openwebui;
SQL
