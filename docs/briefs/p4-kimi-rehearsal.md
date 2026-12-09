# Phase 4 brief: full migration REHEARSAL (Kimi, session labadmin-6c)

AUTHORITY: James approved the build (OP #1055). This is a rehearsal: production chat on ollama-1 keeps running and serving users. Allowed changes: owui-a/b/db; on .44 ONLY the in-container SQLite backup (01-snapshot script) and the read-only upload/jar stream (04). NO chat DNS, UDM, Cloudflare, old nginx, old open-webui, or ops-broker changes. 00-COMMON rules 3-6 apply. Keep "Commands as run" (secrets as <placeholders>) for the human guide.

Runbook: C:/Users/labadmin/Scripts/owui-ha/configs/rehearse/README.md steps 1-9 exactly, scripts 00-06, migrator configs/migrate_sqlite_to_pg.py. Admin token: sign in as the break-glass local admin (Vault creds/apps/openwebui/devnet) against owui-a directly (https://chat.int.example.internal via --resolve to .166 or an /etc/hosts override on the test client only) and keep the token in a root-only env, never printed.

Also:
- Reprocess the 75 standalone file-<id> vector collections (POST /api/v1/retrieval/process/file per file) after the knowledge reindex; report counts before/after.
- The ops-broker relay is NOT set up in rehearsal (it moves a live socket at cutover). Expect the systems_admin_ssh tool to fail on the new nodes; record it as expected.
- Then run Kimi t1t's test plan (out/kimi-testplan.md) sections 2-6 against the rehearsal (baseline capture from .44 = section 1, read-only), including failover drills (stop open-webui on the active node mid-stream; stop keepalived on the VIP holder; restart). Users must stay signed in. Cloudflare/public name tests are out of scope until cutover; test chat.example.com via --resolve to the VIP.
- Write every discrepancy (count/hash mismatches, missing models/tools, errors in logs) with root cause. Fix scripts/configs when the fix is clearly correct and note it; ask me before anything that changes design.
- Leave both app nodes RUNNING at the end (so James can try it via hosts override) unless something is unsafe; say which.

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/p4-rehearsal.md (results table per test: pass/fail/evidence). Message coordinator labadmin-7e at milestones (migrated / both nodes up / tests done) and when blocked.
