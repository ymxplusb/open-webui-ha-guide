# OP #1065 — KSEC Kafka execution record (2026-11-24)

**Status: DONE.** Executed by seat t1y (session labadmin-14), 06:39-06:55 UTC, taking over Rick's blocked seat (t16). Rick's
read-only preflight findings below were confirmed and are kept as background. Changes were made only on KSEC (topics, SCRAM
users, ACLs) and in Vault `creds/apps/kafka-ksec/datalake/*`. **No broker restart, no broker config change, no firewall change.**
Secrets were never printed: every password went Vault -> stdin of a script on ksec1 -> a root-only tmpfs file, deleted at the end.

## Execution

### Names (coordinator ruling, 2026-11-24)
The brief's `siem.*`/`network.*` topics and `dl-*` principals conflicted with the NiFi design already wired by Rick t17
(`configs/datalake/nifi/parameter-context.template.json`). Ruling: **NiFi names**. Topics `lake.wazuh.alerts.v1`, `lake.graylog.events.v1`,
`lake.unifi.flows.v1`, `lake.unifi.metrics.v1`, plus DLQ `lake.nifi.dlq.v1`. Principals `svc-lake-wazuh`, `svc-lake-graylog`
(writes events AND flows), `svc-lake-unifi`, and `svc-lake-nifi`. Consumer groups: PREFIXED `lake-nifi-`. The brief has been updated to match.

### What exists now (verified)
| Topic | P/RF/minISR | retention.ms | retention.bytes / partition | segment | Writer | Reader |
|---|---|---|---|---|---|---|
| lake.wazuh.alerts.v1 | 3/3/2 | 72 h | 2 GiB | 128 MiB | svc-lake-wazuh | svc-lake-nifi |
| lake.graylog.events.v1 | 3/3/2 | 72 h | 2 GiB | 128 MiB | svc-lake-graylog | svc-lake-nifi |
| lake.unifi.flows.v1 | 3/3/2 | 24 h | 512 MiB | 128 MiB | svc-lake-graylog | svc-lake-nifi |
| lake.unifi.metrics.v1 | 3/3/2 | 72 h | 512 MiB | 128 MiB | svc-lake-unifi | svc-lake-nifi |
| lake.nifi.dlq.v1 | 3/3/2 | 7 d | 512 MiB | 128 MiB | svc-lake-nifi | (replay account: not created) |

All topics use `compression.type=zstd`, `cleanup.policy=delete` and `unclean.leader.election.enable=false`, with every partition at 3 replicas, all in ISR.
The worst-case disk bound per broker is about 18.4 GiB, under 40% of the 93 GB free. SCRAM-SHA-512 (8192 iterations) users have passwords in
Vault `creds/apps/kafka-ksec/datalake/{svc-lake-wazuh,svc-lake-graylog,svc-lake-unifi,svc-lake-nifi}` (field `password` plus non-secret
metadata). Each ACL was read back per principal and is exactly as in the table; the group grant is PREFIXED `lake-nifi-`.

### Evidence
- **Authenticated inventory before any change:** brokers 1-3, KRaft leader 1 with voters 1-3. Topics: `__consumer_offsets` and `jarvis.smoke` only, no URP or unavailable partitions.
  ACLs: svc-topic-manager, svc-kafka-exporter, svc-nifi-kafka (`jarvis.`/`nifi-`), cortex-ai-lab-ro. SCRAM users: kafka-admin, svc-broker,
  svc-nifi-kafka, svc-topic-manager, svc-kafka-exporter, cortex-ai-lab-ro. Effective broker defaults: auto-create false, RF 3, min ISR 2, 168 h,
  512 MiB retention / 256 MiB segment, lz4, unclean false. **No collisions.**
- **Topics:** each created only after a not-exists check, then described: 3/3 partitions with 3 replicas all in ISR, and the effective
  overrides read back.
- **Proof with the real principals:** 5/5 producer writes OK, and `svc-lake-nifi` consumed 1/1 test record from each of the 4 source topics.
  Every control was refused: a cross-topic write by each producer (TopicAuthorizationException x3), NiFi writing a source topic
  (TopicAuthorization), NiFi using a group outside `lake-nifi-` (GroupAuthorization), a producer reading its own topic (GroupAuthorization),
  and a lake producer writing `jarvis.smoke` (TopicAuthorization).
- **Test data removed:** `kafka-delete-records` moved the low watermark to 1 on each written partition. The test groups were deleted, and
  earliest == latest on all 5 topics, so NiFi will not ingest test records.
- **After:** URP 0, unavailable 0, `kafka-combined` active on ksec1-3, 93 GB free each. `/run/dl12-1065` (admin and client files)
  was shredded and removed, and the /tmp scripts were deleted.

### Issues found and fixed (gotchas, also in the README)
1. ksec1-3 refuse SSH from the workstation directly; Rick's route is the DevNet jump `.202.12`. `ssh -J` does not pass `-i` to the
   jump hop, so use `-o 'ProxyCommand=ssh -i ~/.ssh/claude_admin -W %h:%p claude_admin@10.1.0.12'`.
2. `config/producer.properties` is Apache's stock sample (`localhost:9092`, plaintext), not a KSEC client; that is why the preflight's list
   commands timed out. The admin client was rendered from Vault into tmpfs with a PEM truststore (int-EXAMPLE-CA).
3. The first render printed nothing and wrote nothing: the Vault value has no trailing newline, so `IFS= read -r` returned 1 and
   `set -e` exited silently. Fixed with `read -r PW || true` plus a length check.
4. **`--add-config-file` is still broken for SCRAM on Kafka 4.4.0** (as on 4.3.1). The script tries it with stderr kept root-only (it can
   echo the password), then falls back to `--add-config`: the password sits in that local process's argv only (sudo logs the script
   name). This is the accepted residual from project-kafka-43-sasl.
5. Vault access: Rick's workstation AppRole is denied `secret/kafka-sasl/kafka-admin` and cannot write `creds/...`. The claude.admin
   LDAP identity (vault-admin) was used for both, per the standing Vault rule.

### For the next seats
- NiFi (Rick t17): the names already match the parameter context. `group.id` values must start with `lake-nifi-`. Credentials are in Vault
  `creds/apps/kafka-ksec/datalake/<principal>`. Keep PublishKafka failures visible (never auto-terminate).
- Not done (not in scope): a DLQ replay account, exporter label checks for the new topics, and a load test with real traffic (re-measure
  retention against real bytes).

## Background: Rick's read-only preflight (confirmed)
Kafka 4.4.0 on ksec1-3, SASL_SSL 9094 / SCRAM-SHA-512, controller SSL 9095, StandardAuthorizer, `allow.everyone.if.no.acl.found=false`,
super.users = kafka-admin, svc-broker and the three broker certificate DNs. Auto-create off, RF 3 / min ISR 2. About 93 GB free on
each 98 GB `/data/kafka`.

DONE C:\Users\labadmin\Scripts\owui-ha\out\dl-12-kafka.md
