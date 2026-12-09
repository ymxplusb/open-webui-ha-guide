# OP #1067 — Monitoring coverage: Chat HA, ollama-1, data lake (mon-02)

Seat: agent-mon-cov (coordinator labadmin-7e). 2026-11-24 (UTC). Monitoring host: grafana/prometheus on 10.1.0.80 (`/opt/monitoring`).
No secret value was printed or written to this file; secrets appear as `<placeholders>`.

## 1. Result

- **20 new Prometheus targets in 7 new jobs, 20/20 `up == 1`** (includes node_exporter on 5 hosts that had none:
  ollama-1, wazuh-1, ksec1-3). All 9 blackbox probes `probe_success == 1`. `claude-queue` no longer present.
- **27 new Grafana alert rules** in folder **Platform** (uid `platform`), groups `owui-ha-1067` (9), `datalake-1067` (9),
  `ollama-1067` (4), `platform-1067` (5). Every rule `health=ok`; 26 Normal, 1 Pending by design (see §6).
- **Notification route** `op="1067"` AND `stack=~"owui-ha|datalake|ollama|platform"` → contact point **James email** (`fg58aukm8kpvke`),
  group_by `grafana_folder, alertname, stack`, repeat 4 h. Existing route `host=owui-db, op=1055` kept unchanged; existing
  rule `eg588shhm251cc` (owui-db disk latency) untouched.
- **Dashboard** "Platform – Chat & Lake health", uid `platform-chat-lake`, folder Platform:
  https://graph.example.com/d/platform-chat-lake — 26 panels; every panel query was evaluated against Prometheus and
  returns data (table in §7). The image renderer is not installed on .80 (render API 500), so no PNG render check was possible.
- **Removed** the retired `claude-queue` scrape job (codex .202.75 `/queue/metrics`; the orchestrator was retired 2026-09-28),
  per coordinator instruction.
- Prometheus has no `--web.enable-lifecycle`; every reload was **`docker kill -s HUP prometheus`** (config reload, not a restart).
  Blackbox reloaded the same way. No container on .80 was restarted or recreated by this seat.

## 2. What existed before (inventory)

| Component | Before this change |
|---|---|
| owui-a/b/db, chdl-1 | node_exporter in `ubuntu-node-exporter` (confirmed up) |
| nific1/2 | node_exporter + NiFi mTLS `/nifi-api/flow/metrics/prometheus` (jobs nific1/nific2) — already includes `lake-security-v1` process group and processor metrics |
| KSEC | `kafka-ksec-jmx` (9404 x3), `kafka-ksec-exporter` (ksec2:9308, kafka_exporter 1.9.0, no group/topic filter → all `lake.*` topics and `lake-nifi-*` groups are exported), `kafka-ksec-tls` cert probes; Prometheus rule file `kafka-ksec.yml` |
| ollama-1 | `ollama-ai` (gb10-ai-exporter :9835): both L4 GPUs (temp/util/mem/power), Ollama up/models/requests, and `openwebui_*` (reads the OLD .44 Open WebUI) |
| ollama-1, wazuh-1, ksec1-3 | **no node_exporter** |
| Chat VIP/HA, Postgres, Redis, haproxy, keepalived, ClickHouse, Vector, backups | **nothing** |
| Grafana alerting | 2 rules (owui-db and chdl-1 disk latency), 1 contact point, 1 route (owui-db/1055) |

## 3. Changes, commands as run

Scripts are in the (to-be-cleaned) scratch dir; each was copied to `/tmp`, run with `sudo -n bash`, then deleted.

### 3.1 owui-a .166 / owui-b .167 — haproxy exporter + keepalived VIP state
```
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.16{6,7} "sudo -n bash /tmp/a-node-1067.sh 10.1.0.16{6,7}"
```
- Backups: `/etc/haproxy/haproxy.cfg.pre-1067-20261124T073534Z` (a), `...T073539Z` (b).
- Appended to `/etc/haproxy/haproxy.cfg` (built-in `prometheus-exporter` service, compiled into Ubuntu 2.8.30):
  ```
  frontend prometheus_1067
      bind 10.1.0.16X:8405        # node address, never the VIP or 0.0.0.0
      mode http
      no log
      http-request use-service prometheus-exporter if { path /metrics }
      http-request deny
  ```
  `haproxy -c -f` valid (one cosmetic warning: "log format ignored ... no log address" from `no log`), then
  **`systemctl reload haproxy`** (seamless; no restart).
- `ufw allow from 10.1.0.80 to any port 8405 proto tcp comment 'Prometheus haproxy exporter (#1067)'`
- `/usr/local/sbin/keepalived-vip-textfile.sh` + `keepalived-vip-textfile.{service,timer}` (every 15 s) write
  `/var/lib/prometheus/node-exporter/keepalived.prom`: `keepalived_master{vip="10.1.0.169",node}` 1/0 (does this node
  hold the VIP) and `keepalived_up{node}`. keepalived itself was not touched. Read-back: owui-a 1, owui-b 0.

### 3.2 owui-db .168 — postgres_exporter + redis_exporter, least-privilege logins
```
python3 vault_dbmon.py --emit | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.168 "sudo -n bash /tmp/dbexp1067.sh"
```
(script by file; the two secrets alone on stdin; helper writes binary stdout so no CR reaches the host.)
- **Vault** `creds/apps/openwebui/ha-db` v2 → **v3** (LDAP login as claude.admin, cas=2, token revoked). New fields:
  `pg_monitor_user=pgmon`, `pg_monitor_password=<generated>`, `redis_monitor_user=redis_exporter`,
  `redis_monitor_password=<generated>`, `monitor_ticket=OP #1067`. All existing fields unchanged (read back).
- **Postgres**: role `pgmon` LOGIN, NOSUPERUSER/NOCREATEDB/NOCREATEROLE, CONNECTION LIMIT 3, `GRANT pg_monitor` (SQL over
  stdin to `docker exec -i -u postgres owui-postgres psql`).
- **Redis**: ACL user `redis_exporter` — `-@all +info +ping +config|get +slowlog|get +slowlog|len +latency|latest
  +latency|histogram +client|setname +client|info +cluster|info +dbsize +select +memory|stats`, no keys, no channels.
  Verified: AUTH + PING + INFO OK. Redis has no aclfile here, so **`owui-redis-monitor-acl.timer`** (every 2 min,
  `/usr/local/sbin/owui-redis-monitor-acl.sh`) re-applies the user idempotently after any Redis restart, from the root-only
  file `/srv/owui-monitor/redis_exporter.acl.pass` (0600). **The owui-db compose stack was not modified or restarted.**
- **Exporters**: separate compose project `/srv/owui-monitor/compose.yaml` (`name: owui-monitor`), `network_mode: host`,
  `read_only: true`, listen on **10.1.0.168** only:
  - `prometheuscommunity/postgres-exporter:v0.20.1@sha256:ac5ec343…` (tag pushed 2026-07-08) on :9187,
    `DATA_SOURCE_URI=127.0.0.1:5432/postgres?sslmode=disable`, `DATA_SOURCE_USER=pgmon`, password via
    `DATA_SOURCE_PASS_FILE` (`secrets/pg.pass`, 0400 uid 65534).
  - `oliver006/redis_exporter:v1.96.0@sha256:3d57b9eb…` (tag pushed 2026-10-24) on :9121, `--redis.user=redis_exporter`,
    password from `env_file: secrets/redis.env` (0400 root). Note: `--redis.password-file` was tried first and returned
    NOAUTH — in this exporter it only applies to multi-target `/scrape` requests.
- `ufw allow from 10.1.0.80 to any port 9187|9121 proto tcp comment 'Prometheus postgres_exporter|redis_exporter (#1067)'`
- Read-back: `pg_up 1` (17 backends on `openwebui`), `redis_up 1`, `redis_exporter_last_scrape_error 0`.

### 3.3 owui-db .168 and chdl-1 .170 — backup freshness
`/usr/local/sbin/backup-units-textfile.sh` + `backup-units-textfile.{service,timer}` (every 5 min) write
`backup_units.prom` to the node_exporter textfile dir:
`backup_unit_installed{unit}`, `backup_last_run_success{unit}` (1/0 for the most recent finished run) and
`backup_last_success_timestamp_seconds{unit}` (persisted in `/var/lib/backup-textfile/<unit>.last_success`, survives reboot).
Units: owui-db `owui-pg-backup`, `owui-uploads-backup`; chdl-1 `lake-backup`. The backup units were not modified.
**None of the three has run yet** (installed today; next runs 09:18 / 09:45 / 10:15 UTC), so only `backup_unit_installed` exists now.

### 3.4 chdl-1 .170 — ClickHouse native Prometheus endpoint (incl. Keeper)
- New `/etc/clickhouse-server/config.d/30-prometheus.xml` (root:clickhouse 0640): `<prometheus>` endpoint `/metrics`, port
  **9363**, metrics + events + asynchronous_metrics + errors. Listens on the existing `listen_host` (127.0.0.1, .170).
- ClickHouse picked the file up by itself (config hot reload, listeners included) — **no restart**; port up within seconds.
- `ufw allow from 10.1.0.80 to any port 9363 proto tcp comment 'Prometheus clickhouse metrics (#1067)'`
- ~3.4 k series; embedded Keeper is covered (`ClickHouseMetrics_Keeper*`, `ZooKeeperSession`).

### 3.5 wazuh-1 .160 — Vector self-metrics + node_exporter
- Backup `/etc/vector/vector.yaml.pre-1067-20261124T073727Z`. Added source `vector_internal_1067` (`internal_metrics`, 15 s) and
  sink `prometheus_1067` (`prometheus_exporter`, `address: "10.1.0.160:9598"`). `vector validate --no-environment` OK
  (run as user vector), then **`systemctl reload vector`** (the unit's ExecReload = validate + HUP). Kafka sink untouched;
  `vector_component_sent_events_total{component_id="ksec"}` kept counting.
- `ufw allow from 10.1.0.80 to any port 9598 proto tcp comment 'Prometheus vector metrics (#1067)'`
- node_exporter: `apt-get install --no-install-recommends prometheus-node-exporter` (1.7.0-1ubuntu0.3, Ubuntu archive),
  `ufw allow from 10.1.0.80 to any port 9100 ... (#1067)`.

### 3.6 ollama-1 .44 — node_exporter + probe access to the sidecar ingress
- node_exporter as in 3.5 (same package/version, same ufw rule).
- `/etc/nginx/sites-available/owui-sidecars` (backup `/root/owui-sidecars.pre-1067-20261124T073802Z`, kept outside the nginx dirs):
  - new `location = /healthz { access_log off; return 200 "ok\n"; }`
  - `location /ollama/` now has its own `allow 10.1.0.166; allow 10.1.0.167; allow 10.1.0.80; deny all;`
  - all other locations keep the server-level owui-a/owui-b allowlist.
  `nginx -t` OK, **`systemctl reload nginx`**.
- `ufw allow from 10.1.0.80 to any port 8443 proto tcp comment 'Prometheus blackbox -> sidecar ingress /healthz,/ollama only (#1067)'`
- Verified from .80: `/healthz` 200, `/ollama/api/version` 200, `/burp/` `/wazuh/` `/term/coding/` **403**. From owui-a:
  `/ollama/api/version` 200 (unchanged path for the app).

### 3.7 ksec1-3 .121-.123 — node_exporter (for the disk alert)
Via the DevNet jump (`ProxyCommand=ssh -i ~/.ssh/claude_admin -W %h:%p claude_admin@10.1.0.12`): same package and
ufw rule as 3.5. All three active.

### 3.8 Monitoring host .80
```
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.80 'sudo -n bash /tmp/mon1067/apply80.sh'    # then apply80b.sh
```
- Backups: `/opt/monitoring/blackbox/blackbox.yml.pre-1067-20261124T074117Z`,
  `/opt/monitoring/prometheus/prometheus.yml.pre-1067-20261124T074117Z` and `...pre-1067b-20261124T074339Z`.
- **blackbox.yml** (+4 modules): `http_2xx_chat_int` / `http_2xx_chat_public` / `http_2xx_lake_public` (Host header + TLS SNI
  pinned so a node or VIP IP is probed as the real vhost; same TLS stance as the existing `http_2xx`: expiry read, chain not
  verified because int-EXAMPLE-CA is not mounted in the container), `http_ollama_tags` (body must contain a non-empty `"models"` list).
  Checked with a throwaway `prom/blackbox-exporter --config.check` against the new file.
- **prometheus.yml**: `claude-queue` job removed; jobs added before `alerting:`: `platform-probes`, `owui-haproxy`,
  `owui-db-postgres`, `owui-db-redis`, `platform-node`, `chdl-clickhouse`, `wazuh-vector`. Checked with a throwaway
  `prom/prometheus:v3 promtool check config` (rules, certs and icmp file mounted) — SUCCESS.
- Both files written **in place** (`cat new > file`); inode verified unchanged (prometheus.yml 394766 on host and in the
  container; blackbox.yml 664543), then `docker kill -s HUP` → "Completed loading of configuration file".
- Disk: root was 37 % used (59 GB free) when the higher-cardinality jobs (ClickHouse ~3.4 k series) were added.

## 4. PPSM — new flows (all TCP, source 10.1.0.80 grafana/prometheus only)

| # | Source | Destination | Port | Protocol / purpose | Host control |
|---|---|---|---|---|---|
| 1 | .202.80 | owui-a 10.1.0.166 | 8405 | HTTP, haproxy built-in Prometheus exporter (`/metrics`) | ufw allow .80 → 8405 (#1067) |
| 2 | .202.80 | owui-b 10.1.0.167 | 8405 | HTTP, haproxy exporter | ufw allow .80 → 8405 (#1067) |
| 3 | .202.80 | owui-a .166 / owui-b .167 | 443 | HTTPS blackbox `/health` per node (Host/SNI chat.int) | existing ufw 10.1.5.0/16 → 80,443 (no change) |
| 4 | .202.80 | VIP 10.1.0.169 | 443 | HTTPS blackbox `/health` as chat.int and as chat.example.com | existing (VIP on owui-a/b) |
| 5 | .202.80 | owui-db 10.1.0.168 | 9187 | HTTP, postgres_exporter | ufw allow .80 → 9187 (#1067) |
| 6 | .202.80 | owui-db 10.1.0.168 | 9121 | HTTP, redis_exporter | ufw allow .80 → 9121 (#1067) |
| 7 | .202.80 | ollama-1 10.1.0.44 | 8443 | HTTPS blackbox, sidecar ingress `/healthz` + `/ollama/` only (nginx allowlist), TLS expiry | ufw allow .80 → 8443 (#1067) + nginx location allow |
| 8 | .202.80 | ollama-1 10.1.0.44 | 11434 | HTTP blackbox `/api/tags` | existing ufw 10.1.5.0/16 → 11434 (no change) |
| 9 | .202.80 | ollama-1 10.1.0.44 | 9100 | HTTP, node_exporter | ufw allow .80 → 9100 (#1067) |
| 10 | .202.80 | chdl-1 10.1.0.170 | 9363 | HTTP, ClickHouse native Prometheus endpoint (incl. Keeper) | ufw allow .80 → 9363 (#1067) |
| 11 | .202.80 | chdl-1 10.1.0.170 | 8443 | HTTPS blackbox `/ping` as lake.int and as lake.example.com, TLS expiry | existing ufw .80 → 8443,9440 (#1065) |
| 12 | .202.80 | wazuh-1 10.1.0.160 | 9598 | HTTP, Vector `prometheus_exporter` sink | ufw allow .80 → 9598 (#1067) |
| 13 | .202.80 | wazuh-1 10.1.0.160 | 9100 | HTTP, node_exporter | ufw allow .80 → 9100 (#1067) |
| 14 | .202.80 | ksec1-3 10.1.0.121-.123 | 9100 | HTTP, node_exporter | ufw allow .80 → 9100 (#1067) on each |

Unchanged flows reused: .80 → ksec2:9308 (kafka_exporter), .80 → nific1/2:8443 (NiFi mTLS metrics), .80 → owui-a/b/db,
chdl-1 :9100, .80 → ollama-1:9835. Removed: .80 → codex .202.75:443 `/queue/metrics` (claude-queue job deleted).
Local-only (no network flow): haproxy stats stays on 127.0.0.1:8404; keepalived/backup state via the node_exporter textfile dir.

## 5. Coverage table

| Component | Metric / probe (job) | Alert (folder Platform, rule uid) |
|---|---|---|
| Chat VIP .169 (chat.int) | `probe_success{probe="chat-int-vip"}` https://chat.int.example.internal/health (platform-probes) | Chat VIP down, 2 m, critical (`p1067-chat-vip-down`) |
| Chat public name via VIP | `probe_success{probe="chat-public-vip"}` https://10.1.0.169/health, Host/SNI chat.example.com | same rule |
| owui-a / owui-b nginx→haproxy path | `probe_success{probe="node-nginx",node}` https://.166 / .167 /health (Host chat.int) | node path down, 3 m (`p1067-node-nginx-down`) |
| haproxy backends | `haproxy_server_status{proxy="owui_back",state="UP"}` (owui-haproxy, :8405) | both backends down on a node, 1 m, critical (`p1067-haproxy-both-down`); one backend down 5 m (`p1067-haproxy-one-down`) |
| keepalived / VRRP | `keepalived_master{vip}`, `keepalived_up` (textfile) | holder count != 1 (0 or split brain), 1 m, critical (`p1067-vip-holder`); keepalived inactive 2 m (`p1067-keepalived-down`) |
| Open WebUI app | no native metrics endpoint in v0.13.4 → covered by `/health` probes + haproxy `/ready` checks | the rules above |
| Postgres (owui-db) | `pg_up`, `pg_stat_database_*` (owui-db-postgres) | Postgres down or unmonitored, 1 m, critical (`p1067-postgres-down`) |
| Redis (owui-db) | `redis_up`, `redis_connected_clients`, memory (owui-db-redis) | Redis down or unmonitored, 1 m, critical (`p1067-redis-down`) |
| NFS uploads on a/b | `node_filesystem_avail_bytes{mountpoint="/srv/owui-uploads",fstype=~"nfs.*"}` | NFS mount missing, 2 m, critical (`p1067-nfs-missing`) |
| owui-db disk latency | node_exporter (existing) | existing `eg588shhm251cc` (kept as is) |
| ollama-1 Ollama | `probe_success{probe="ollama-api"}` http://.44:11434/api/tags non-empty models; `gb10_ollama_*` (ollama-ai) | Ollama API down / no models, 3 m, critical (`p1067-ollama-api`) |
| ollama-1 sidecar ingress | `probe_success{probe=~"sidecar-ingress|sidecar-ollama"}` :8443 /healthz, /ollama/api/version | ingress down, 3 m, critical (`p1067-sidecar-ingress`) |
| ollama-1 GPUs (2x L4) | `gb10_gpu_*` (ollama-ai, existing exporter covers temp/util/mem/power per GPU) | GPU temp > 85 C 10 m (`p1067-gpu-temp`); exporter down 5 m (`p1067-ai-exporter`) |
| ClickHouse chdl-1 | `up{job="chdl-clickhouse"}`, probes lake-int / lake-public-lan `/ping` | ClickHouse down, 2 m, critical (`p1067-ch-down`) |
| ClickHouse replication | `ClickHouseMetrics_ReadonlyReplica` | read-only replica 5 m, critical (`p1067-ch-readonly`) |
| ClickHouse Keeper | `ClickHouseMetrics_ZooKeeperSession`, `ClickHouseMetrics_Keeper*` | Keeper session lost 3 m, critical (`p1067-ch-keeper`) |
| ClickHouse parts | `ClickHouseAsyncMetrics_MaxPartCountForPartition` | > 300 for 15 m (`p1067-ch-parts`) |
| KSEC lake.* topics | `kafka_topic_partition_current_offset{topic=~"lake.*"}` (existing kafka-ksec-exporter; no filter change needed) | (dashboard) + existing `kafka-ksec.yml` rules |
| KSEC lake-nifi-* lag | `kafka_consumergroup_lag{consumergroup=~"lake-nifi-.*"}` | lag > 1000 and growing for 30 m, groups siem/net/metrics (`p1067-kafka-lake-lag`) |
| NiFi lake-security-v1 | `nifi_amount_items_queued{component_name="lake-security-v1"}` (existing nific1/2 jobs) | > 10 000 queued 15 m (`p1067-nifi-queue`) |
| Vector wazuh-1 | `up{job="wazuh-vector"}`, `vector_buffer_size_bytes` / `vector_buffer_max_size_bytes`, `vector_component_*` | Vector down 3 m, critical (`p1067-vector-down`); buffer > 50 % 10 m (`p1067-vector-buffer`); sink errors 10 m (`p1067-vector-errors`) |
| Disk, all platform hosts | node_exporter on owui-a/b/db, chdl-1, ollama-1, wazuh-1, ksec1-3, nific1/2 | any real filesystem > 85 % 10 m (`p1067-disk-85`) |
| TLS certs | `probe_ssl_earliest_cert_expiry` for chat.int (325 d), chat.example.com (365 d), owui-sidecars.int (365 d), lake.int / lake.example.com (365 d) | < 21 days for 1 h (`p1067-cert-21d`) |
| Backups owui-db + chdl-1 | `backup_last_success_timestamp_seconds`, `backup_last_run_success`, `backup_unit_installed` (textfile) | stale > 26 h (`p1067-backup-stale`); last run failed (`p1067-backup-failed`); never succeeded for 26 h (`p1067-backup-never`) |

## 6. Verification

- Targets: all new jobs `up=1` (platform-probes 9, owui-haproxy 2, owui-db-postgres 1, owui-db-redis 1, platform-node 5,
  chdl-clickhouse 1, wazuh-vector 1); `probe_success=1` on all 9 probes.
- Rules: `GET /api/prometheus/grafana/api/v1/rules?folder_uid=platform` → 27/27 `health=ok`, no lastError; 26 `inactive`
  (Normal). **`p1067-backup-never` is `pending`** — correct: no backup unit has run yet; it only fires if none succeeds within
  26 h. It returns to Normal after the first successful runs (09:18 / 09:45 UTC owui-db, 10:15 UTC chdl-1).
- Every rule and dashboard query evaluated directly against Prometheus (58 expressions): all return series except the ones that
  are empty by design (backup last-success / last-run until first run; `vector_component_errors_total` has never incremented;
  lake lag rule returns nothing while lag is low). Those rules use NoData = OK.
- Test notification: see §8.

## 7. Dashboard query check (instant values at build time)

Endpoints 4/4 UP; VIP holder owui-a=1, owui-b=0; haproxy backends 4/4 UP; pg_up 1, redis_up 1, NFS 2/2; Ollama + ingress 3/3;
models installed 3 / loaded 0; GPU temp 48/45 C; ClickHouse probes 2/2, metrics up, Keeper session 1; read-only 0, max parts 6;
Vector up, buffer 0 %; NiFi lake-security-v1 queued 129; lake.* produce rate 5 topics; ClickHouse inserted rows ≈ 545/s,
Vector → KSEC ≈ 8.4 ev/s; disk 11 hosts (max 55.8 %); certs 5 probes; backups "no run yet" x3.

## 8. Test-fire to James email

The Grafana Alertmanager API refuses externally posted alerts (400), so the real routing path was exercised with a temporary
always-firing rule `p1067-routing-test` (folder Platform, group `zz-routing-test-1067`, labels `op=1067, stack=platform,
severity=info`, expr `vector(1)`), then deleted. Result:
- Grafana AM alert group `{alertname="OP1067 routing test - please ignore", grafana_folder="Platform", stack="platform"}`
  → receiver **James email**, active from 07:50:20Z.
- Relay .202.75 `/var/log/mail.log` (times MST): `02:00:00 2BB78AB268: client=prom.int.example.internal[10.1.0.80]`,
  `from=<DoNotReply@example.com>, size=38714`, `00:50:57 ... to=<james-email>, relay=smtp.azurecomm.net:587, dsn=2.6.0,
  status=sent (250 ... Queued mail for delivery)` = 07:50:57Z. Inbox arrival not checked (Azure 250 ≠ inbox; check Junk).
- Rule `p1067-routing-test` deleted afterwards (James will also get a "resolved" mail for it).

## 9. Findings / follow-ups (not changed)

1. **kafka_exporter on ksec2 has the SASL password on its command line** (`--sasl.password=...` in `ps`), readable by any local
   user. Suggest moving it to an environment file / config (kafka_exporter supports env via systemd `EnvironmentFile`).
2. The `ollama-ai` exporter still exports `openwebui_*` from the **old .44 Open WebUI** (stopped at cutover) — `openwebui_up`
   still reads 1. These series no longer describe the live chat service; the new dashboard does not use them.
3. `lake-nifi-dl14sample` is a stale sample consumer group with 0 members and growing lag (~30 k on wazuh alerts). It is
   excluded from the alert; deleting the group would clean the dashboard.
4. `lake-nifi-siem` started committing offsets during this work (the consume branches were apparently started by another seat).
   The lag rule description still says the groups do not exist yet; the rule itself is correct.
5. Added a route for the existing chdl-1 disk-latency rule (`host=chdl-1, op=1065` → James email); before this it matched no
   route and notified nobody. The rule itself was not changed.
6. The Prometheus rule files (`alerts.yml` etc.) route through Alertmanager (separate from Grafana alerting); unchanged.
7. Blackbox TLS probes do not verify the chain (int-EXAMPLE-CA not mounted in the blackbox container, pre-existing design); expiry
   is still read correctly.
8. No image renderer on .80, so dashboards cannot be rendered via API; a human look at the dashboard is still worthwhile.
