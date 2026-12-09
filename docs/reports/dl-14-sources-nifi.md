# dl-14 — sources → KSEC and NiFi `lake-security-v1` (Henry / labadmin-14) — OP #1065

Status 2026-11-24 08:30 UTC: **DONE.**
- All three sources → KSEC are RUNNING (since 06:59 / 07:19 / 07:21 UTC).
- All three KSEC → ClickHouse sinks are RUNNING: siem since 07:41, net 07:45, metrics 07:46.
- Every insert since 07:40 succeeded; DLQ +0 since the 07:34 incident (§6).
- ClickHouse at 07:55:47 (Kimi, lake_admin), count = uniqExact everywhere:

| Table | Rows |
|---|---|
| siem graylog_security | 35,813 |
| siem wazuh_alerts | 35,862 |
| net.flows | 99 |
| metrics.unpoller_samples | 4,736 |

Spec: `configs/datalake/nifi/README.md` (Rick). The deviations from it are in §7.

## 1. Results

| Check | Result |
|---|---|
| lake.wazuh.alerts.v1 | +5,479 in 10 min (07:23:01→07:33:15), all 3 partitions; key = Wazuh `id`, value = original alert JSON |
| lake.graylog.events.v1 | +9,354 in 10 min (includes catch-up from the 07:19 start); full Graylog message + event_id/stream/stream_id/site |
| lake.unifi.flows.v1 | +27 in 10 min (low but matches Graylog's NetFlow stream: 13 per 5 min at the gate test); records carry src_ip-ready src_addr/dst_addr/ports/protocol/bytes/packets |
| lake.unifi.metrics.v1 | +1,182 in 10 min (two 5-min boundaries × 4 metrics); exactly 8 keys `{sample_id,timestamp,metric,value,site_name,target,job,unit}`, **no mac/ip/name/oui/hostname** |
| lake.nifi.dlq.v1 | +0 during the source proof (1 = dl-12 ACL proof record). Then **+39,560 at 07:34** from the first siem start (§6), all ClickHouse 403. These records are superseded; leave them to age out (7 d) per coordinator |
| Wazuh indexer | still ingesting: 207,707 (06:53) → 213,471 (07:04) |
| Vector | active since 06:59:12 UTC, 0 errors/warnings, ~62 MiB RSS, disk buffer ~4 MB |
| NiFi source failure queues | 0 across the 10 min (HOLD Graylog pull/publish, HOLD unpoller pull/publish all empty) |
| NiFi bulletins | 1 at 07:21:31: an `InterruptException`, caused by my own thread-terminate during the topic fix (§5), aged out after that. 1 Jolt parse bulletin at 07:34 is explained in §6 |
| Existing NiFi groups | unchanged: App Server 20,009 queued (same as pre-build), sentinel running 7 / stopped 1, the other groups unchanged. Cluster invalid count 12 = 8 pre-existing + 4 of ours (stopped consumers/DLQ while the svc-lake-nifi service was disabled) |
| NiFi node disk | / 53 % (8.1 GB free), content repository 29 MB |

## 2. Wazuh → KSEC (Vector on wazuh-1 .160)

Only a new Vector service was added. Wazuh manager, Filebeat and indexer config are untouched.

- **Version and package:**
  - Vector **0.61.0** `.deb`, sha256-verified against the release SHA256SUMS, `apt-mark hold vector`.
  - Installed with a `policy-rc.d` guard, so the packaged demo config never started.
- **Service user:**
  - User `vector`, groups `vector,wazuh` only (adm and systemd-journal removed).
  - It reads `/var/ossec/logs/alerts/alerts.json` through group read and has no write access there.
- **Config files:**
  - `/etc/vector/vector.yaml` (root:vector 0640) = `configs/datalake/vector/vector.yaml`.
  - systemd drop-in `vector.service.d/10-lake-hardening.conf` = `configs/datalake/vector/10-lake-hardening.conf`:
    - `ProtectSystem=strict`
    - `ReadOnlyPaths=/var/ossec`
    - `ReadWritePaths=/var/lib/vector`
    - `NoNewPrivileges`
    - empty CapabilityBoundingSet
    - `MemoryMax=1G`
- **Source:**
  - `file` on alerts.json only.
  - `read_from: end` (forward-only launch).
  - `fingerprint.strategy: checksum`: survives Wazuh's daily rotation by content, not by inode name. Rotation proof is still pending: next 00:00 UTC.
  - Checkpoints in `/var/lib/vector`.
- **Sink:**
  - Kafka `lake.wazuh.alerts.v1`, SASL_SSL SCRAM-SHA-512 as `svc-lake-wazuh`.
  - `ca_file` = int-EXAMPLE-CA, certificate and hostname verified.
  - `acks=all`, `enable.idempotence=true`, zstd, end-to-end acknowledgements.
  - Disk buffer 2 GiB with `when_full: block`.
- **Password:** Vector `directory` secret backend: `/etc/vector/secrets/ksec_wazuh` (root:vector 0640). Source: Vault `creds/apps/kafka-ksec/datalake/svc-lake-wazuh#password`.
  - **Deviation:** env interpolation (`${KSEC_WAZUH_PASSWORD}` from `/etc/default/vector`) failed SCRAM even though the value hash matched, so I switched to the secret backend. `/etc/default/vector` is now empty.
- **Known one-off:** the very first record (partition 2 offset 0) is an 893-byte fragment beginning `:`. It is the tail of the line Wazuh was writing when Vector opened the file at EOF. It is 1 of 24,035 records, sits in NiFi `HOLD siem transform/merge failures`, and is safe to drop.

## 3. NiFi `lake-security-v1` (nific1 .105 primary, nific2 .106)

Builder: `configs/datalake/nifi/build-lake-security-v1.py`, run on nific1 as root. Commands:

| Command | What it does |
|---|---|
| `build` | creates the context, group, services and both branch sets; secrets JSON on stdin |
| `start-sources` / `stop-sources` | run state of the source branches |
| `ch-prep` | points CH params at lake.int; CH password on stdin |
| `route-4xx` | adds the 4xx status routing (§6) |
| `start-sink` / `stop-sink <siem\|net\|metrics>` | run state of one sink branch |
| `drop-sink-queues <tag>` | drops queued FlowFiles on one stopped sink branch |
| `status` | counts, queues, services, bulletins |
| `teardown` | deletes this group and `lake-prod` only |

The builder never reads or edits another group.

**Parameter context `lake-prod`** (`0c6bb2b1-…`):

| Kind | Parameters |
|---|---|
| Plain | KSEC_BOOTSTRAP, KSEC_TRUSTSTORE_PATH, *_USERNAME, TOPIC_*, CH_HTTPS = `https://lake.int.example.internal:8443`, CH_INGEST_USERNAME = `ingest_nifi` |
| Sensitive (from Vault via stdin, never literal) | KSEC_TRUSTSTORE_PASSWORD, KSEC_NIFI/GRAYLOG/METRICS_PASSWORD, GRAYLOG_API_TOKEN, METRICS_SALT, CH_INGEST_PASSWORD (`creds/apps/clickhouse/chdl-1#ingest_nifi`) |

- Each sensitive parameter's description names its Vault path.
- KSEC_WAZUH_PASSWORD is deliberately **not** in NiFi; only Vector uses it.
- PROMETHEUS_READ_TOKEN is not needed: prom.int is unauthenticated read.

**Truststore:**
- `/opt/nifi/current/conf/lake-ksec-truststore.p12` on **both** nodes: nifi:nifi 0640, PKCS12, one entry `int-EXAMPLE-CA`.
- The CA fingerprint was checked before import.
- Password in Vault `creds/apps/lake/nifi-truststore`.

**Controller services** (in the group):
- `lake int-EXAMPLE-CA trust` (StandardRestrictedSSLContextService, TLSv1.2+).
- Three Kafka3ConnectionService instances: `KSEC producer svc-lake-graylog`, `KSEC producer svc-lake-unifi`, `KSEC consumer+DLQ svc-lake-nifi`. Each uses SASL_SSL, SCRAM-SHA-512 and the SSL service, with Client Timeout 60 s, max.block 30 s and ack wait 30 s.

### Source branches (RUNNING)

**Graylog:**
- `Graylog poll tick` (GenerateFlowFile, 60 s, **primary node**) → `Graylog pull` (ExecuteGroovyScript, script = `configs/datalake/nifi/groovy/graylog-pull.groovy`) → `Publish Graylog -> KSEC`. The publisher writes to `lake.unifi.flows.v1` when `lake.target=flows`, else `lake.graylog.events.v1`.
  - Publisher settings: svc-lake-graylog, acks=all, zstd, newline demarcator, transactions off.
  - Publisher `success` loops back into the pull processor as the **Kafka ack**.
  - Failures go to `HOLD Graylog pull failures` and `HOLD Graylog publish failures`. These are stopped LogAttributes that are never started; their queues are the visible failure queues. Nothing auto-terminates except the HOLD processors' own success.
- **Pull design:**
  - One processor handles all 4 streams (Windows, Ubuntu, "Unifi Steam", UDM NETFLOW). It uses `GET /api/search/universal/absolute` (full messages, all fields) with the read-only token `op1065-nifi-lake` (user `svc-lake-graylog-api`, Reader, view shares on exactly those 4 streams; 403 on others).
  - Per stream, a contiguous window `[watermark, now-90s)` of at most 10 min, paged 500 at a time and sorted by timestamp.
  - All-or-nothing: if any page fails, every page of that window is discarded, a failure FlowFile is emitted, and the same window is retried on the next poll.
  - The watermark lives in **cluster state** (survives a primary change). It advances only when every page of the window has been acked by Kafka. An un-acked window is re-pulled after 10 min (at-least-once).
  - `event_id = graylog-<gl2_message_id>` (sha256 fallback) is stable, so duplicates can be reconciled.
- **NetFlow records:**
  - Add `src_addr/dst_addr/src_port/dst_port/protocol/bytes/packets` from `nf_*`.
  - A message without `nf_bytes` goes to failure. Byte counts are never fabricated.

**Unpoller:**
- `unpoller poll tick` (300 s, **primary**) → `unpoller pull` (script = `groovy/prom-pull.groovy`) → `Publish unpoller samples -> KSEC` (svc-lake-unifi); ack loop as for Graylog.
- One Prometheus **instant** query per allowlisted metric at every 5-minute boundary after the watermark, catching up at most 12 boundaries per poll. Metrics:
  - `unpoller_client_receive_rate_bytes` (bytes/s)
  - `unpoller_client_transmit_rate_bytes` (bytes/s)
  - `unpoller_client_radio_signal_db` (dB)
  - `unpoller_device_cpu_utilization_ratio` (ratio)
- **Identity:**
  - Client series: `target = c-` + first 16 hex of HMAC-SHA256(salt, mac), with the salt in Vault `creds/apps/lake/metrics-salt`. mac/ip/name/oui are never copied.
  - Device series: `target = d-<device name>`.
- Non-finite values are skipped. `sample_id = sha256(metric|target|ts)[:32]`.

### Sink branches (built, STOPPED)

Per branch: `ConsumeKafka` (svc-lake-nifi, FLOW_FILE strategy, earliest, commit offsets) → [siem: `RouteOnAttribute` by `kafka.topic`] → `JoltTransformJSON` (v2 specs) → `ValidateJson` → `MergeContent` → `InvokeHTTP`.

| Branch | Group | Topics | Jolt spec | JSON Schema | Target |
|---|---|---|---|---|---|
| siem | lake-nifi-siem | wazuh + graylog.events | wazuh-alert / graylog-security | siem-ocsf-event | siem.ocsf_events_local |
| net | lake-nifi-net | unifi.flows | graylog-netflow | net-flow | net.flows_local |
| metrics | lake-nifi-metrics | unifi.metrics | unpoller-sample | metrics-unpoller-sample | metrics.unpoller_samples_local |

- **ValidateJson:** JSON Schema 2020-12 with `additionalProperties: false`, so the exact column set and types are enforced. Invalid rows go to the branch HOLD.
- **MergeContent:** binary concatenation, newline, 100 rows / 1 MB / 2 s.
- **InvokeHTTP:** POST `#{CH_HTTPS}/?query=INSERT INTO <table> FORMAT JSONEachRow&date_time_input_format=best_effort`.
  - Headers `X-ClickHouse-User` and `X-ClickHouse-Key` (sensitive); int-EXAMPLE-CA; 10 s / 60 s timeouts.
- **InvokeHTTP relationships:**

| Relationship | Destination |
|---|---|
| Retry, Failure | self (penalised 30 s) |
| No Retry | `Route <tag> 4xx`: HTTP 400 → DLQ publisher (svc-lake-nifi → lake.nifi.dlq.v1); any other 4xx → `HOLD <tag> ClickHouse config/auth 4xx` |
| Response (2xx) | a debug LogAttribute (counter) |
| Original | auto-terminated (the 2xx copy) |

## 4. Vault writes (creds/apps/lake/*)

- `graylog-api`: svc-lake-graylog-api user and password, user id, token `op1065-nifi-lake` (id `6b05374654623b248b4a6e9f`), url, stream ids. **Token has no expiry**: Graylog did not honour the TTL request. Rotate it with the next /pu.
- `nifi-truststore`: password, path, type, nodes.
- `metrics-salt`: HMAC salt.

## 5. Problems hit and fixed

1. **Parameter references in comments.** The Groovy header comments contained the text `#{GRAYLOG_API_TOKEN}` / `#{METRICS_SALT}`. NiFi parses `#{}` in Script Body, so the processors were invalid (sensitivity mismatch). Comments reworded; the group was torn down and rebuilt clean (it had never started).
2. **Primary-node scheduling.** NiFi 2.12 refuses `Primary Node only` on processors with incoming connections. Only the two ticks are primary-only. The pull processors run on all nodes, but FlowFiles exist only on the primary because the tick is primary-only, and the state is cluster-scoped.
3. **Topic expression.** Graylog publisher Topic Name `${…ifElse('#{TOPIC_NETFLOW}','#{TOPIC_GRAYLOG}')}`: NiFi does **not** substitute parameters inside EL string literals.
   - KSEC answered "Topic authorization failed for [#{TOPIC_GRAYLOG}]". Auto-create is off and the ACL denied it, so no topic was created.
   - Fixed to literal topic names. The hung publish thread was terminated, and the in-flight FlowFile went back to the queue.
4. **PublishKafka transactions.** `Transactions Enabled` defaults to true and would need TransactionalId ACLs that dl-12 never granted. Set to false; idempotent acks=all remains.
5. **Parameter update.** `lake-prod` update requests must restate `sensitive: true` (a 409 otherwise).

## 6. First siem start: ClickHouse 403, stopped after 1 min

**07:34 UTC:** started siem only, per coordinator.
- 40,886 records consumed; Jolt and ValidateJson passed 40,885 (1 = the Vector startup fragment in §2).
- **Every insert returned HTTP 403:** `ingest_nifi: Not enough privileges … SELECT(time, source, rule_id) ON siem.ocsf_events_local: while pushing to view siem.mv_alerts_rule_hour`. The MVs execute as the inserting user, and ingest_nifi is INSERT-only.
- Branch and DLQ publisher stopped at 07:35. Rows in ClickHouse: 0.
- 39,560 rows had already reached `lake.nifi.dlq.v1`: superseded, left to age out (7 d).

**Fixes:**
- Kimi (coordinator ruling): recreate the 4 MVs with `SQL SECURITY DEFINER` so ingest_nifi stays INSERT-only.
- Mine: `route-4xx`, so only HTTP 400 (bad data) reaches the DLQ and auth/config 4xx goes to a stopped HOLD.

**Recovery (approved), and the error I made in it:**
- siem queues dropped; `lake-nifi-siem` reset to earliest.
- I assumed "0 rows inserted, so no duplicates". **That was wrong.** ClickHouse had committed each failed INSERT's rows to `siem.ocsf_events_local` before the MV push failed: 415 failed inserts = about 41.5k rows.
- The reset therefore re-inserted about **40,862 duplicate raw rows**: wazuh 24,008 rows twice; graylog 16,848 twice, 3 three times.
- The rollup `siem.alerts_rule_hour` is exact, because the failed attempts never reached it.
- Agreed fix (Kimi, pending coordinator ruling): `OPTIMIZE TABLE siem.ocsf_events_local FINAL DEDUPLICATE BY source, time, event_id` (the full sort key), then an exact-duplicate = 0 check.

**siem restarted 07:41:28 UTC:**
- 52,969 consumed, 52,968 valid, 541 inserts with 0 errors (ClickHouse query_log, user ingest_nifi from .105/.106).
- DLQ +0; config/auth 4xx HOLD 0.
- Counts at 07:44 (Kimi, lake_admin):

| Source | Rows | Unique event_id | Time range (UTC) |
|---|---|---|---|
| wazuh_alerts | 52,754 | 28,746 | 06:59:12 → 07:43:28 |
| graylog_security | 41,426 | 24,572 | 07:15:26 → 07:41:25 |

- The difference between rows and unique ids is the duplicates above.

**Rule for operators (ClickHouse HTTP inserts):** a 4xx/5xx does **not** prove nothing was written. An MV failure happens after the base insert has committed. Before replaying a HOLD queue or resetting a consumer group, count the target for the affected event_ids / time range.

**Next:** net, then metrics, one at a time. Kimi confirms both targets are empty first; each start is verified with ClickHouse counts (count = uniqExact) and DLQ +0.

**After dedup:**
- Kimi ran the approved `OPTIMIZE … FINAL DEDUPLICATE`: count = uniqExact per source, 0 duplicate groups, rollups unchanged.
- net and metrics targets were confirmed empty, then started one at a time:
  - net 07:45: first 79 rows / 3 inserts, 2xx.
  - metrics 07:46: 3,554 rows / 36 inserts, 2xx.

**The 753 Wazuh pairs "same event_id, different raw":**
- A full read of `lake.wazuh.alerts.v1`, every partition from earliest: 47,881 records, 1 unparseable (the startup fragment), 47,880 unique ids. **No id appears twice at the source.**
- Every collapsed pair was therefore the same Kafka record inserted twice (07:34 + replay) through the same Jolt v2. The raw difference comes from ClickHouse's per-part JSON column representation, not the data.
- No data lost; the Wazuh `id` stays the key.

**chdl-1 patch reboot 07:54:37:**
- NiFi saw 11 ConnectException bulletins (07:55:07–09). The Retry/Failure loop re-sent them all, and inserts resumed by 07:55.
- DLQ +0, every config/auth 4xx HOLD 0. Kimi saw no failed ingest_nifi inserts.
- So the retry design rode through a target outage without loss or duplication.

**Throwaway consumer groups:**
- `lake-nifi-dl14sample` (the structure samplers) and `lake-nifi-dl14dupe` (the duplicate analysis) were deleted with kafka-admin after a no-members check. 0 `lake-nifi-dl14*` groups remain.
- svc-lake-nifi has READ but no DELETE on `lake-nifi-` groups. `kafka-consumer-groups --delete` exits 0 even when authorisation fails, so the samplers' "deleted" message was a false positive until the scripts checked the output.
- For the guide: read samples with `--partition N --offset earliest` (no group), not a throwaway group.

## 6b. Follow-ups done (coordinator scope: non-disruptive only), 08:20-08:30 UTC

**Flow export:** `configs/datalake/nifi/lake-security-v1.flow.json` (235,664 bytes).
- Checked on nific1 against the real secret values (stdin): no value and no 12-character prefix occurs.
- 7 sensitive parameters, 0 with a value.
- `lake-security-v1.ids.json` holds the id map the builder's run-control commands need; copy it to `/run/dl14-nifi/ids.json` to use them.

**HTTP 400 test (08:27:57):**
- A temporary one-shot GenerateFlowFile put one unparseable row (`sample_id` = `dl14-test-400`) straight into INSERT metrics.
- ClickHouse answered 400 → `Route metrics 4xx` → DLQ. DLQ 39,561 → **39,563** (+2: RUN_ONCE runs on both nodes).
- HOLDs 0, inserts kept flowing, no bulletins. The temporary processor and connection were deleted; 41 processors again.

**Grafana rules** (Platform / `datalake-1065-dl14`, labels `op=1065 stack=datalake`, receiver James email):

| Rule | Condition | Status |
|---|---|---|
| `p1065-nifi-hold` | any HOLD queue > 0 for 10 min | normal |
| `p1065-dlq-growth` | DLQ offset +>0 in 15 min | proven: pending → firing on the test; resolves by itself |
| `p1065-source-stall` | wazuh/graylog/metrics topic +0 in 20 min | normal |

- These sit beside the #1067 seat's `datalake-1067` group: ClickHouse, Vector, queue and lag rules.

**Design change:**
- **Found:** HOLD `Graylog pull failures` held 4 notices. Graylog answered HTTP 500 for all 4 streams in the window 08:00:25–08:01:25. The window was retried and the watermarks were current, so nothing was lost.
- **Changed:** both Groovy scripts now turn a source API error into `log.error` (a bulletin) plus a retry, instead of a HOLD FlowFile. Applied live via Script Body with stop/start; the cluster-state watermarks survived.
  - A permanent source fault is caught by `p1065-source-stall`.
  - NetFlow records without bytes still go to HOLD.
- **Dropped (documented):** the 4 notices and the 2 copies of the Vector startup fragment.

**Not simulated (production):** KSEC outage, long source outage, ClickHouse 429/500/timeout.
- ClickHouse unavailability is covered by the chdl-1 reboot ride-through.
- The rest is untested.

**Vector config drift (explained):**
- At 07:37 the #1067 seat added `internal_metrics` + `prometheus_exporter` (10.1.0.160:9598, ufw → .80 only), backup `vector.yaml.pre-1067-20261124T073727Z`. It hot-reloaded with 0 restarts.
- Repo copy synced to live (sha256 `52e1c010…`); the previous copy is kept as `vector.yaml.pre-1067`.

**Cleanup:**
- Removed: nific1 `/run/dl14-nifi` (token shredded) and `/tmp/dl14`; ksec1 `/tmp/dl14-*.sh`; all throwaway groups.
- Checked: nific2 has nothing left.
- **Remaining:** wazuh-1 `/tmp/wz-count.sh` only, for the 00:00 UTC rotation check.

## 7. Deviations from the README

| README | Done | Why |
|---|---|---|
| Graylog Search Scripting API (`POST /api/search/messages`, fixed `fields`) | `GET /api/search/universal/absolute` | Fields vary by message; universal search returns the full message. Throughput gate GO: largest stream (Unifi Steam) 3,548 msgs per 5 min paged in 0.78 s |
| Window `[wm-2m, now-30s)` overlap | contiguous `[wm, now-90s)`, no overlap | The overlap tripled duplicates into non-deduplicating MergeTree; 90 s lag covers Graylog indexing delay |
| Four poll branches, ReplaceText / InvokeHTTP / SplitJson | one ExecuteGroovyScript per source | Atomic window + paging + ack-gated watermark needs state and logic that a processor chain cannot hold safely |
| Prometheus `query_range` | instant query per 5-min boundary | Exact aligned samples, no step/lookback ambiguity, bounded catch-up |
| UpdateRecord + ValidateRecord | Jolt v2 (severity map, coercion, site, exact keys) + **ValidateJson** | ValidateRecord rewrites rows with its validation schema and would drop the nested `raw` JSON column |
| Wazuh `agent.id → site` | `site = example`; agent stays in `raw` | Site is the estate, not the agent |
| Graylog severity unmapped | syslog level 0-2→5, 3→4, 4→3, 5→2, 6-7→1, missing→0 | Explicit lookup per README note |
| KSEC_WAZUH_PASSWORD in NiFi | not in NiFi | Only Vector uses it |

Rick's original Jolt specs are kept in `configs/datalake/nifi/jolt/v1-rick/`.

## 8. Open / cleanup

- **Proposal (coordinator asked for it; not changed now): make the raw tables replay-safe.** Change `siem.ocsf_events_local`, `net.flows_local` and `metrics.unpoller_samples_local` to `ReplicatedReplacingMergeTree(ingested_at)`, keeping the current ORDER BY. Each sort key ends in event_id / sample_id, so the source/time/id key collapses duplicates on merge, and queries that need exact counts use `FINAL`.
  - Why: the sources are at-least-once by design (ack-gated watermark, 10-minute re-pull), and an operator replay of a HOLD queue or a consumer reset can re-insert rows, which the 07:34 incident proved.
  - Caveat: the rollup MVs still see every insert, so a replay would still inflate `*_hour` / `top_talkers` rows. Either guard replays with a pre-count, as in §6, or rebuild rollups from `FINAL` reads.
  - Migration: new table, `INSERT ... SELECT`, swap with `EXCHANGE TABLES` during a stopped-sink window. Kimi owns the table change.
- Wazuh rotation proof at the next 00:00 UTC (checksum fingerprint), then remove `/tmp/wz-count.sh` on wazuh-1.
- Then remove: `/run/dl14-nifi` (NiFi token, ids.json) and `/tmp/dl14` on nific1, and `/tmp/dl14-dlqcount.sh` and `/tmp/dl14-reset.sh` on ksec1. They are kept until the rotation check because they are the operator tools for this group.
- Monitoring: done (§6b, plus the #1067 rules).
- HOLD `siem transform/merge failures` holds 2 copies of the Vector startup fragment (partition 2 offset 0, read twice because of the reset). Safe to drop.
- 39,560 superseded DLQ records from 07:34 age out after 7 d.
- Flow export: done (§6b).
- Self-report: one analysis run aborted on CRLF line endings after writing a svc-lake-nifi client properties file to `/run/dl14-dp` (root 0700) on ksec1. It was shredded about a minute later. Scripts are now `sed 's/
$//'` + `bash -n` checked before upload.

## Commands as run (secrets only via stdin; nothing printed)

```bash
# NiFi token (claude.admin) -> /run/dl14-nifi/token 0600 on nific1
python claude_cred-based password | ssh nific1 'sudo bash nifi-token.sh'
# truststore on both nodes (password from Vault creds/apps/lake/nifi-truststore)
python vault2.py get creds apps/lake/nifi-truststore password | ssh nific{1,2} 'sudo bash dl14-truststore.sh'
# build (secrets JSON composed from Vault by dl14-secrets-json.py)
python dl14-secrets-json.py | ssh nific1 'sudo python3 -I -B /tmp/dl14/build-lake-security-v1.py build /tmp/dl14'
ssh nific1 'sudo python3 -I -B /tmp/dl14/build-lake-security-v1.py start-sources'
# fix Graylog publisher topic (literal names)
ssh nific1 "sudo python3 -I -B /tmp/dl14/dl14-setprop.py gl_pub '{\"Topic Name\": \"\${lake.target:equals(\\\"flows\\\"):ifElse(\\\"lake.unifi.flows.v1\\\",\\\"lake.graylog.events.v1\\\")}\"}'"
# 10-minute proof (svc-lake-nifi from Vault) on ksec1 via jump .202.12
python vault2.py get creds apps/kafka-ksec/datalake/svc-lake-nifi password | ssh ksec1 'sudo bash /tmp/dl14-counts.sh'
# ClickHouse prep + 4xx routing
python vault2.py get creds apps/clickhouse/chdl-1 ingest_nifi | jsonwrap ch_ingest | ssh nific1 'sudo python3 ... ch-prep /tmp/dl14'
ssh nific1 'sudo python3 ... start-sink siem'   # 07:34 -> 403, then stop-sink siem + dl14-ctl.py STOPPED dlq
ssh nific1 'sudo python3 ... drop-sink-queues siem; sudo python3 ... route-4xx'
python vault2.py get creds apps/kafka-ksec/datalake/svc-lake-nifi password | ssh ksec1 'sudo bash /tmp/dl14-reset.sh lake-nifi-siem lake.wazuh.alerts.v1 lake.graylog.events.v1'
ssh nific1 'sudo python3 ... start-sink siem'      # 07:41:28 after Kimi's DEFINER fix
ssh nific1 'sudo python3 ... start-sink net'       # 07:45:09 after Kimi confirmed dedup + empty targets
ssh nific1 'sudo python3 ... start-sink metrics'   # 07:46:26
python vault2.py get secret kafka-sasl/kafka-admin password | ssh ksec1 'sudo bash /tmp/dl14-grpdel.sh lake-nifi-dl14sample lake-nifi-dl14dupe'
```
