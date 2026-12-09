# Brief: what Open WebUI v0.13.4 needs to run as 2 instances (seat labadmin-14)

Read 00-COMMON.md in this folder first and obey it.

Research from the vendor source at tag v0.13.4 (github.com/open-webui/open-webui) and vendor docs. Cite file:line or doc URL for every claim.
1. Startup DB migrations (alembic + peewee): is there any lock? What happens if two instances start the new version at once? Is there an env var to disable migrations on one instance?
2. Persistent config: the `config` table vs env (ENABLE_PERSISTENT_CONFIG, ENABLE_OAUTH_PERSISTENT_CONFIG). When admin changes a setting on instance A, how/when does instance B see it (Redis pub/sub? reload? needs restart?).
3. Redis: which features use REDIS_URL vs WEBSOCKET_REDIS_URL (sessions, task cancel, model cache, rate limits, usage pool). Required keys/sentinel options.
4. Anything instance-local that breaks with 2 instances: in-memory caches (models list, tool specs), background tasks, the code-interpreter/terminal integrations, file cache dir /app/backend/data/cache (889 MB today: what is it, must it be shared?), embedding model downloads, uploads path.
5. Health endpoint(s) suitable for haproxy and keepalived checks (/health, /health/db).
6. Known GitHub issues for multi-replica + Postgres + pgvector in v0.12-v0.13 (bugs, workarounds via config only — we may not patch vendor code).
Conclude with a list: required env, things to verify in test, and risks.

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/tars-multiinstance.md
