# Brief: backup and restore for owui-db (Kimi t1s)

Read 00-COMMON.md in this folder first and obey it.

Draft (files only) the backup design for owui-db (Ubuntu 24.04: Postgres 16 + pgvector, Redis 7, MinIO in Docker or packages):
- nightly pg_dump -Fc of database openwebui + WAL archiving (or pgBackRest if simpler — justify), retention 14 daily
- MinIO bucket `openwebui` mirror (mc mirror) to a second location
- the Open WebUI secret key and env (path only; it lives in Vault — find the existing Vault path pattern for openwebui under creds/apps/openwebui/ by NAME, do not read values)
- where backups land: check how other DevNet VMs are backed up today (Veeam? truenas fileshare .202.94?) by reading memory files in C:\Users\labadmin\.claude\projects\C--Users-labadmin\memory (grep veeam, truenas, fileshare) — recommend one.
- a restore runbook with a test-restore procedure into a scratch database and the verification queries (row counts for user, chat, config, model, access_grant, file, knowledge).
Write scripts to C:\Users\labadmin\Scripts\owui-ha\configs\backup\ (owui-pg-backup.sh, owui-minio-mirror.sh, systemd timer units, RESTORE.md). No secret values in files.

Deliverable summary: C:\Users\labadmin\Scripts\owui-ha\out\kimi-backup.md
