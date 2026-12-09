# Phase 3 brief: bring up owui-db (Henry, session labadmin-14)

AUTHORITY: James approved the build (OP #1055). Changes allowed ONLY on owui-db (.168) and Vault writes under creds/apps/openwebui/*. 00-COMMON rules 3-6 apply. Keep a "Commands as run" section (secrets as <placeholders>) — it feeds the human install guide.

Inputs: configs/compose/owui-db/* (compose.yaml, initdb/, .env.template, secrets.env.template, exports, nfs-notes.md), configs/backup/* (Kimi t1s is revising it now for NFS + docker exec pg_dump; take the latest), BUILD-PLAN.md.

1. Generate Postgres app password + Redis password; store in Vault creds/apps/openwebui/ha-db (fields pg_password, redis_password). Never print. Render /srv/owui-db/{.env,secrets.env} root 0600.
2. docker compose up -d postgres(pgvector 0.8.6-pg16 digest) + redis(7.4.11 digest); `docker compose config -q` first. Verify: healthchecks healthy; `vector` extension exists in DB openwebui; app user can connect from .166/.167 (test with psql/redis-cli in a throwaway container from owui-a, then remove it).
3. NFS: owui-uploads user/group uid/gid 10055 (check free), /srv/owui-uploads owned 10055, exports per configs (rw .166/.167 only, all_squash, anonuid/anongid 10055, nfsv4.2 only), exportfs -ra; mask rpcbind if nothing needs it. Mount test from owui-a (temporary mount, write+delete a file, unmount).
4. ufw on owui-db: 5432, 6379, 2049 from .166 and .167 only; 22 and 9100 per baseline. Show `ufw status numbered`.
5. Backups: install Kimi's latest scripts + timers; run one backup now; do one test restore into a scratch DB and verify, then drop the scratch DB.
6. Do NOT load any Open WebUI data yet (the rehearsal does that).

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/p3-henry-db.md. Message coordinator labadmin-7e when done.
