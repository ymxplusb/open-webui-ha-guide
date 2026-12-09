# OP #1065 data lake: chdl-1 ClickHouse + Keeper (seat t1y, session labadmin-6c)

2026-11-24 06:10-07:35 UTC. Briefs `briefs/dl-10-decisions.md`, `briefs/dl-11-kimi-chdl1.md` plus coordinator additions (lake.int name, 3-SAN cert,
MCP on ollama-1, Grafana unblock, TrueNAS2 target, latency alert). Handed to other agents (not done here): `lake.example.com`
publishing (UDM record, tunnel route, Access app, ufw .84/.85) and the Grafana datasource/dashboards.
Labels: **[V]** verified by command output · **[I]** inference.

## Result

| Item | State |
|---|---|
| VM | **chdl-1** vm-15548 `/example/vm/Database/chdl-1`, 10.1.0.170, 8 vCPU / 32 GB, 80 GB root (ext4, 76 G) + **750 GB data disk XFS at `/var/lib/clickhouse` (noatime)**, vsanDatastore. Running on **esxi-6 .176.30**: DRS placed it there; esxi-2 placement **overridden for memory** (esxi-2 was 68 % -> ~93 %; coordinator agreed). esxi-6 also hosts ollama-1 (GPU, shut down first for any esxi-6 MM) and owui-db [V] |
| Fleet baseline | AD `CN=CHDL-1,OU=Ubuntu` (testjoin, AES, allow/deny checks); DNS A + PTR; DNS both DCs + search domain; Salt minion 3006.30 (fingerprint matched before accept), pillar devnet; **pipeline 2637** (commit 4174adb = master): canary 30/30 ok (7 changed), **second apply 30/30 ok, 0 changed**, Wazuh 5/5 -> agent **054 active**; Graylog probe arrived; node_exporter up in Prometheus; Nessus scan login ok from snoopy; Registry **system 453**, accounts 837-840; **UniFi fixed IP .170** [V] |
| Patching hygiene | needrestart **list-only** (`/etc/needrestart/conf.d/90-list-only.conf`); apt-daily-upgrade **04:40 UTC + ≤20 min** [V] |
| ClickHouse | **26.8.36.3 LTS** (official apt repo, key `3A9EA119…2B48D754`), **pinned + apt-held**; embedded **Keeper** (9181 loopback client use, Raft 9234); cluster **`lake`** (1 shard / 1 replica, TLS 9440); macros shard 01 / replica chdl-1 [V] |
| Network/TLS | **TLS only**: HTTPS 8443, native TLS 9440, interserver HTTPS 9010; plaintext 8123/9000/9004(MySQL)/9005(PostgreSQL) **removed**. Cert int-EXAMPLE-CA **RequestId 249**, SANs **chdl-1.int, lake.int, lake.example.com**, to 2027-11-24; passes Windows strict revocation (HTTP CDP) [V] |
| DNS | `lake.int.example.internal` A -> .170 (no PTR; chdl-1 keeps it) [V] |
| ufw | 8443+9440 from nific1-3 .105-.107, Grafana .80, admin workstation .50.198, admin VPN 10.9.0.0/24; 8443 from ollama-1 .44; 9100 from .80. Keeper 9181/9234 and 9010 closed (verified blocked from owui-a) [V] |
| LDAP / RBAC | AD groups **CH-Lake-Admins / -Analysts / -ReadOnly** in OU=EXAMPLE (labadmin in Admins) -> roles Admins/Analysts/ReadOnly. Proof: non-member authenticates but **ACCESS_DENIED** on lake data; member gets role Admins and reads [V] |
| Schema | Rick's current security-first DDL, unchanged: siem raw 365 d, net.flows 180 d, metrics.unpoller_samples 90 d, hourly/daily rollups 1095 d (MVs); `ops.query_health` view (no query text) [V] |
| Proofs | Play UI `https://lake.int.example.internal:8443/play` 200; insert into ReplicatedMergeTree -> read via Distributed -> MV rollup -> Keeper replication log; local BACKUP + RESTORE; **off-host copy + restore from it** [V] |
| Backups | nightly **03:15 America/Denver** `lake-backup.timer`: BACKUP (siem, net, metrics, ops) -> sha256 -> rrsync write-only push to **TrueNAS2 `lake-backup@.202.4:/mnt/tank/lake-backups/chdl-1/`** (dataset `tank/lake-backups`, quota 300 GiB) -> read-back verify with the read-only key; local retention 7 d. First run ok + verified [V] |
| query_log -> Graylog | `lake-querylog-ship.timer` every 60 s, `application_name=clickhouse-query-log`, arrival proven; CREATE USER statements carry no hash/secret [V] |
| Disk-latency alert | Grafana rule **`fg58uzxhay8zkc`** "chdl-1 disk write latency > 20 ms" (folder example Systems, group lake-1065, 10 m), receiver **James email** directly. Baseline sda 1.4 ms, sdb 3.9 ms [V] |
| MCP | **mcp-clickhouse v0.7.0** on ollama-1, **built from tag commit 80128445 with upstream uv.lock** (image `sha256:e0e704c7…`, clickhouse-connect 1.8.0), 127.0.0.1:8000 only, systemd `mcp-clickhouse.service`; TLS to `lake.int:8443` verified, user **mcp_ro**; ingress **`/clickhouse/`** on owui-sidecars :8443; Open WebUI tool server **`clickhouse` ADMIN-ONLY** (`config.access_grants: []`). Real calls from **owui-a and owui-b**: list_databases `[metrics, net, siem]`, `SELECT count() FROM siem.ocsf_events` -> 0 as mcp_ro; INSERT refused (497) [V] |

## Users, roles, Vault (names only)

Vault `creds/apps/clickhouse/chdl-1` (v4): `lake_bootstrap` (access management, loopback), `lake_admin` (break-glass admin, loopback), `ingest_nifi`
(HOST .105/.106/.107, INSERT), `grafana_ro` (HOST .80, profile grafana_limits **readonly=2**, max_execution_time ≤30, quota), `mcp_ro`
(HOST .44, profile mcp_limits readonly=1 15 s 10k rows, quota mcp_hour), `backup_job` (LOCAL: BACKUP + disk RW only), `audit_ship`
(LOCAL: SELECT system.query_log only), `mcp_auth_token` (MCP bearer). Vault `creds/apps/clickhouse/backup-offhost` (v1): wo/ro private+public keys,
restrictions, known_hosts. The `default` user has a random never-stored password, loopback only. **Naming gotcha:** grafana_ro / mcp_ro / ingest_nifi are
both a USER and a ROLE; `GRANT … TO grafana_ro` lands on the USER.

## Findings / deviations (with what was done)

1. **esxi-2 placement overridden** for memory (above). Recorded for esxi-6 maintenance notes.
2. **vSAN: chdl-1 has ≥8 components on esxi-7 (.176.31)**: 2 on root, 3 on the data disk, 2 on VM home, + `naa.55cd2e404b6f845e` (Intel SSDSC2BP48, esxi-7); 3 unknowns not mapped by the helper. **Same accepted risk as owui-db: monitor** -> alert above. Not fixed.
3. **unattended-upgrades on the fresh VM + needrestart restarted salt-minion mid-apply** and killed the first canary state run (job 5233 failed "did not return"). Fixed by needrestart list-only + staggered timer; retry 5238 ok.
4. **Prometheus `prometheus.yml` is a single-file bind mount**: `sed -i` (new inode) never reached the container and `promtool` inside the container validated the OLD file. Validated the host file in a throwaway promtool container, then `docker restart prometheus`. Lesson for everyone editing it.
5. **My own config error:** I removed `interserver_http_port`, which left all 7 replicated tables **read-only** (inserts hung, async insert timeout). Fixed with `interserver_https_port 9010` + `interserver_http_host`, ufw-closed.
6. Template gaps fixed: `<backups>` allowlist missing; `<mysql_port>`/`<postgresql_port>` (plaintext 9004/9005) open by default -> removed; LDAP bind `DOMAIN\{user}` -> UPN `{user_name}@int.example.internal`; two `<ldap>` user directories collide -> one (dc1). **DC2 LDAP failover is a follow-up.**
7. **Any AD user can authenticate to ClickHouse** (LDAP); without a CH-Lake-* group they have no data access (proven). If James wants authentication itself gated, that needs a ClickHouse-side allowlist (follow-up).
8. **`ghcr.io/clickhouse/mcp-clickhouse` does not exist**; `docker.io/mcp/clickhouse:latest` is a 2025-10-31 build (not 0.7.0). Built from source instead. Installed `docker-buildx` on ollama-1 (NEEDRESTART_MODE=l, nothing restarted).
9. **Off-host pruning:** the write-only key cannot delete (by design), so TrueNAS2 copies accumulate inside the 300 GiB quota. Needs a TrueNAS-side retention (periodic task) or periodic manual prune: follow-up. Nightly full backups will grow with data; switch to weekly full + daily incremental (`base_backup`) once volume is known.
10. Local backups live on the 76 G root FS (`/srv/clickhouse-backups`), 7-day retention: fine at today's size, revisit with real data volume.
11. Keeper is single-member (design): coordination fails with the host. HA later needs a 3-voter Keeper quorum.

## Commands as run (secrets = `<placeholders>`)

Hosts: `C`=chdl-1 .170, `S`=ollama-1 .44, `DC1`, `CA` .202.6, `SALT` .202.40, `PROM` .202.80, `TN2` TrueNAS2 .202.4 (JSON-RPC API), all via `ssh -i ~/.ssh/claude_admin claude_admin@…`, `sudo -n`.
Helpers in `scratch/t1y/chdl/` (no secrets in files): `lake_sql.py` (Vault password as first stdin line -> CLICKHOUSE_PASSWORD), `tn.py` (TrueNAS API, key from Vault), `ch_creds.py`, `ch_users.py`, `backup_job_user.py`, `audit_ship_user.py`, `vault_offhost.py`, `mcp_env.py`, `ldap_probe.py`, `ro_test.py`.

```
# 1 VM (govc, MSYS_NO_PATHCONV=1)
preflight: govc vm.info chdl-1 (none); ping/ARP .170 INCOMPLETE; DC1 A/PTR none; Registry none; vSAN free 15.6 TB
govc vm.clone -vm=Ubuntu_24.04_Server -ds=vsanDatastore -folder=/example/vm/Database -host=…/10.1.1.26 -pool=…/Resources -net='DevNet Data' -c=8 -m=32768 -on=false chdl-1
govc vm.disk.change -vm=chdl-1 -disk.label="Hard disk 1" -size=80G ; govc vm.disk.create -vm=chdl-1 -name=chdl-1/chdl-1-data -size=750G -ds=vsanDatastore
govc vm.customize -vm=chdl-1 -name=chdl-1 -domain=int.example.internal -ip=10.1.0.170 -netmask=255.255.255.0 -gateway=10.1.0.1 -dns-server=10.1.0.5
govc vm.power -on chdl-1 ; govc vm.ip -wait=5m chdl-1     -> .170; DRS host .176.30
C: growpart /dev/sda 3; pvresize; lvextend -l +100%FREE; resize2fs -> / 76G, vg_free 0
C: mkfs.xfs -L chdata /dev/sdb; fstab UUID=<uuid> /var/lib/clickhouse xfs defaults,noatime; mount
C: netplan 99-netcfg-vmware.yaml nameservers += 10.1.0.16, search int.example.internal (was .5 only) ; netplan apply
# 2 baseline
DC1: dns-ad-owui.ps1 chdl-1 10.1.0.170 (OTP on stdin)  -> A+PTR, CN=CHDL-1,OU=Ubuntu
C: join-ad.sh chdl-1 (OTP on stdin) -> PASS testjoin/aes/id; sssctl claude.admin Success, svc-grafana-ldap denied
C: enroll-ubuntu.sh chdl-1 -> finger df:be:a0…a6:a6 == SALT salt-key -f ; SALT: salt-key -a chdl-1 ; pillar-chdl.sh (backup top.sls.pre-1065-202611240619)
GitLab project 57: POST pipeline ref main -> 2637 (sha 4174adb) ; play stage-formula 5232 ; play deploy-canary 5233 TARGET_MINIONS=chdl-1 -> FAILED (dpkg lock/needrestart, finding 3)
C: needrestart conf.d/90-list-only ; apt-daily-upgrade.timer.d/10-stagger (04:40 +20m)
retry 5233 -> 5238: 30/30 ok, 7 changed ; play deploy-production 5234: 30/30 ok, 0 changed ; play deploy-wazuh-canary 5235: 5/5
C: node_exporter + ufw 9100 from .80 ; nessus-acct.sh (pubkey fp qe3emp45…) ; snoopy -> nessus login+sudo rc 0
PROM: prometheus.yml += chdl-1:9100 (backup .pre-1065-202611240647) ; throwaway promtool check SUCCESS ; docker restart prometheus ; target up
Registry upsert systems chdl-1 -> 453 applied ; accounts claude_admin/codex_admin (agent), james (local human), labadmin (ad human) -> 837-840
UDM PUT rest/user/3973764f… {use_fixedip:true, fixed_ip:.170, network_id:<DevNet>, name:VM-chdl-1, note}
vSAN: venv/python vsan_layout.py chdl-1 (+ vsan_unknown/dev2host) -> finding 2
# 3 ClickHouse
C: keyring from packages.clickhouse.com (fp 3A9EA119…) ; deb … lts main ; apt-get install clickhouse-{common-static,server,client}=26.8.36.3 (policy-rc.d no start) ; apt-mark hold
DC1: dns-lake.ps1 -> lake A .170
C: openssl req -newkey rsa:2048 (key /etc/clickhouse-server/tls/server.key clickhouse 0600) SAN chdl-1.int,lake.int,lake.example.com
CA: sign-chdl.ps1 (EditFlags SAN2 check; certreq -attrib SAN:dns=…&dns=…&dns=…; resubmit; retrieve) -> RequestId 249
C: install server.crt + int-EXAMPLE-CA.pem ; verify chain OK ; key/cert match
ch_creds.py: Vault creds/apps/clickhouse/chdl-1 (cas=0) ; users.d/10-bootstrap.xml (hashes only, stdin, root:clickhouse 0640)
C: config.d/10-lake.xml + 20-ldap.xml (rendered-chdl-1/) ; extract-from-config ; systemctl start clickhouse-server
   -> removed 9004/9005 ; later interserver_https_port 9010 (finding 5)
DC1: ad-lake-groups.ps1 -> 3 groups + labadmin ; LDAP proof: claude.admin out (ACCESS_DENIED) / in (Admins) / removed again
lake_sql.py lake_bootstrap ch/10-schema.sql ; ch/00-rbac.sql (+ GRANT SELECT ON system.* TO admin) ; ch_users.py (CREATE USER … sha256_hash … HOST …)
GRANT BACKUP ON siem/net/metrics.* TO admin ; GRANT READ, WRITE ON DISK TO admin
Grafana unblock: ALTER SETTINGS PROFILE grafana_limits readonly=2, max_execution_time=30 MAX 30, max_memory_usage CONST ; grants system.parts/merges/disks ; ops.query_health (DEFINER lake_admin, SQL SECURITY DEFINER)
# 4 ufw (chdl-1) as table above ; blocked/allowed probes from owui-a, ollama-1, workstation
# 5 proofs
curl --cacert int-EXAMPLE-CA https://lake.int.example.internal:8443/play -> 200 (after local DNS cache flush)
lake_admin: INSERT ocsf_events_local -> SELECT via ocsf_events -> alerts_rule_hour 1 -> Keeper log 2 entries -> DELETE
BACKUP … TO Disk('backup_local','restore-test-1065b.zip') -> DROP TABLE … SYNC -> RESTORE TABLE -> 3 rows, readonly 0
TN2 (tn_create.py/tn_finish.py/tn_chown.py): group lake-backup 3007 ; dataset tank/lake-backups quota+refquota 300 GiB POSIX ;
   user lake-backup uid 3007 shell /usr/bin/sh, no SMB, pw disabled, sshpubkey = rrsync -wo -no-del -munge / rrsync -ro -munge …/chdl-1/ ;
   /mnt/tank/lake-backups 0750, chdl-1 0700 (lake-backup) ; owui-backup + its dataset verified unchanged
C: ssh-keygen offhost_ed25519 / offhost_ro_ed25519 (root 0400) ; vault_offhost.py -> Vault backup-offhost ; known_hosts (fp ctFrqcMt… == live)
C: wo push ok; wo list/pull/shell/--delete refused; ro list+pull ok, sha256 OK; ro write refused
RESTORE TABLE … FROM Disk('backup_local','offhost-restore/restore-test-1065b.zip') -> RESTORED, 3 rows
backup_job_user.py ; lake-backup.sh/.service/.timer ; manual run ok + offhost verified ; timer enabled
audit_ship_user.py ; lake-querylog-ship.sh/.service/.timer ; 83 rows shipped ; Graylog search application_name:clickhouse-query-log -> present
Grafana alerting_rules_write create fg58uzxhay8zkc (receiver James email)
# MCP (ollama-1)
S: git clone --depth 1 --branch v0.7.0 → commit 80128445… ; apt-get install docker-buildx (NEEDRESTART_MODE=l)
S: docker buildx build --load -t local/mcp-clickhouse:0.7.0-80128445 /opt/mcp-clickhouse/src-v0.7.0 (59 s) -> e0e704c7… ; mcp-clickhouse 0.7.0
mcp_env.py: Vault mcp_auth_token ; /etc/mcp-clickhouse/lake-mcp.env (root 0600: CLICKHOUSE_PASSWORD, CLICKHOUSE_MCP_AUTH_TOKEN)
S: mcp-clickhouse.service (docker run --read-only --cap-drop ALL --no-new-privileges --user 65534 … bind 127.0.0.1:8000) ; /health 200 ; /mcp no bearer 401
S: nginx owui-sidecars += location /clickhouse/ (backup owui-sidecars.v4-pre-clickhouse) ; nginx -t ; reload (same PID) ; sidecars unchanged ; chat 200/200
owui-a: owui_add_ch.py (admin token root-only; bearer on stdin) -> 19 connections, clickhouse mcp bearer, access_grants [] ; other 18 identical
owui-a/b: in-container MCPClient: list_tools, list_databases, run_query count() (as mcp_ro), INSERT refused 497
revoke: POST /api/v1/users/c6b3f143…/sessions/revoke -> 200, token 401 ; admin.env shredded
```

## Repo files

`configs/datalake/rendered-chdl-1/` (deployed configs: config.d, client, systemd, sql, ollama1 MCP unit; users.d as shape only),
`configs/ollama1/nginx-owui-sidecars.conf` (== deployed, sha `98d76f1e…`).

## Addendum 07:40-07:50 UTC: MV privilege fix, duplicate cleanup, guide

12. **Rollup MVs blocked every NiFi insert** (Henry, siem branch): `ingest_nifi` (INSERT-only) got 497 *"SELECT(time, source, rule_id) ON siem.ocsf_events_local while pushing to view siem.mv_alerts_rule_hour"*. The view's SELECT runs with the inserting user's rights unless it says otherwise. My 26.1 proof had run as lake_admin, so it never exercised this path.
    - **Fix:** `ALTER TABLE <mv> MODIFY SQL SECURITY DEFINER DEFINER = lake_admin` on all 4 MVs (siem.mv_alerts_rule_hour, net.mv_host_bytes_hour, net.mv_top_talkers_day, metrics.mv_unpoller_hour). The rollup target tables were not touched.
    - `configs/datalake/sql/10-schema.sql` and `rendered-chdl-1/sql/10-schema.sql` now create the MVs that way. lake_admin must therefore exist before the schema is applied.
    - **Proof** [V] (`scratch/t1y/chdl/ingest_probe.py`): as ingest_nifi from nific1 over HTTPS 8443, with credentials in `curl -K -` stdin headers only:
      - INSERT returned 200 into siem `_local`, siem Distributed, net.flows_local and metrics.unpoller_samples_local.
      - SELECT returned 403.
      - All 4 rollups populated.
      - Test rows deleted; 0 remain.
13. **Duplicates from the failed inserts.** 415 inserts failed with 497 (07:34-07:35), but each had already committed its 100 rows to ocsf_events_local: a ClickHouse insert into a table with views is not atomic. Henry then reset the consumer group to earliest, which left ~41k raw duplicates. The rollups were clean.
    - Cleanup, approved by coordinator labadmin-7e, run 07:44:45 UTC: `OPTIMIZE TABLE siem.ocsf_events_local FINAL DEDUPLICATE BY source, time, event_id`.
    - graylog_security: 42,371 rows (25,517 unique) → 25,517.
    - wazuh_alerts: 53,350 (29,342 unique) → 29,518, which includes 176 new rows.
    - Exact-duplicate groups after: 0. Duplicate event_id groups after: 0. Rollup sum(events) == uniqExact for both sources [V].
    - 753 wazuh pairs had the same event_id and time but slightly different raw JSON; one copy of each was kept.
    - net.flows / metrics.unpoller_samples and their rollups were 0 rows, so Henry can start those branches.
14. **Coordinator change on chdl-1:** a 443 → 8443 `REDIRECT` in `/etc/ufw/before.rules` (nat PREROUTING, dst .170). The 8443 allow rules still decide who gets in. Recorded in guide 24.5.

**Guide:** `guide-src/s22_datalake.py` sections 23-27 and 32 are rewritten from this report (commands as run, `nv=False` where proven).
- New step 26.1b covers the MV DEFINER fix and the dedup.
- 33.4 (tunnel route) is set to verified from the coordinator's completion.
- The status callout and the s21 identity rows (ingest_nifi / mcp_ro, not svc_lake_*) are corrected, and the backup line in the diagram now reads rrsync instead of gpg.
- Backup of the file before the edit: `s22_datalake.py.pre-t1y-dl11`.
- Regenerated `html-guides/openwebui-ha-install-guide.html`.

## Addendum 2, 07:47-08:00 UTC: coordinator's next three items (all done)

15. **LDAP DC failover** [V]
    - **Change:** `20-ldap.xml` `<host>` dc1.int → `int.example.internal` (the AD domain name).
      - It resolves to .5 and .16, and both DC certificates carry `int.example.internal` as a SAN, so TLS verification still passes.
      - Applied by the config reloader with no restart. Backup: `/root/20-ldap.xml.pre-dc2`. Repo copy: `rendered-chdl-1/config.d/20-ldap.xml` (LF line endings).
    - **Proof, REJECT case:** with an iptables OUTPUT tcp-reset to .5:636 on chdl-1 only, the claude.admin sign-in succeeded via dc2 in 1.1 s (1 packet rejected at dc1, 13 sent to dc2). It returned ACCESS_DENIED on data, as expected for a non-member.
    - **Proof, DROP case:** with a silent DROP to .5:636, sign-in also reached dc2 but took 30 s, which is the built-in network timeout.
    - `network_timeout` / `operation_timeout` / `search_timeout` are not ClickHouse keys: tried, ignored, removed.
    - All test rules were removed (0 left).
    - Only human AD logins are affected; service users are local.
16. **TrueNAS2 retention** [V]
    - **Change:** cron job **10**, user `lake-backup`, daily 06:30 (TrueNAS2 local), "OP#1065 lake off-host backups: keep newest 14 by name".
      - It mirrors owui-backup cron 7: it selects only `lake-YYYYMMDDTHHMMSSZ.zip`, deletes everything past the 14th together with its `.sha256`, and writes `.prune.log`.
    - **Dry run first** (temporary disabled job 9, run, then deleted): keep=14 selected nothing; keep=0 selected only the nightly zip.
    - **First real run:** SUCCESS, `remaining nightly: 1`, files intact. Log read back with the read-only key.
    - **owui-backup:** no gap. Cron 7 already prunes `open-webui-*.tar.zst.gpg` to 14 daily at 06:00. Not changed.
    - **Lesson:** `cronjob.run` returns a job id; wait for that job (core.get_jobs) before deleting a temporary cron entry.
17. **Patch window** [V]
    - **Prep:** gave Henry a heads-up, then ran a fresh backup `lake-20261124T075254Z.zip` (8,075,655 bytes, verified off-host).
    - **Upgrade:** `apt-get upgrade` (16 packages), then `dist-upgrade` (simulated first; kernel 6.8.0-151 plus its new packages, nothing removed). Both ran with NEEDRESTART_MODE=l.
    - **ClickHouse kept at 26.8.36.3** (held). **26.8.45.6 is offered** and needs its own decision and age check.
    - **Reboot:** 07:54:37. SSH was back at 07:55:15, on kernel 6.8.0-151.
    - **After the reboot:**
      - All services active, including the 443 REDIRECT and the timers.
      - 0 of 7 replicas read-only, replication queue 0, Keeper OK.
      - count = uniqExact on siem, net and metrics.
      - Inserts resumed by 07:55 with 0 errors.
    - **NiFi side (Henry):** 11 ConnectException bulletins at 07:55:07-09, all retried. DLQ 0, 4xx holds 0.

**Follow-ups now closed:** DC2 failover (15), off-host pruning (16), pending apt upgrades (17).
**Still open:**
- Weekly full + daily incremental backups once volume is known.
- Any AD user can authenticate (no data access).
- A 3-voter Keeper later.
- The ClickHouse 26.8.45.6 upgrade decision.
- The OTP check from a non-bypassed network (James).
