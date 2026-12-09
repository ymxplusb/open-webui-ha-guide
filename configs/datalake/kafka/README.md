# KSEC topics, SCRAM principals and ACLs for the data lake (OP #1065) - AS RUN 2026-11-24

**Executed and verified** by seat t1y (session labadmin-14) on 2026-11-24 06:39-06:55 UTC, after Rick's read-only preflight.
Names follow the coordinator ruling (2026-11-24): the NiFi design's `lake.*` topics and `svc-lake-*` principals; the
brief's `siem.*`/`network.*`/`dl-*` names are **superseded**. No broker restart, no broker config change, no firewall change.

## Result

| Topic | Partitions / RF / min ISR | retention.ms | retention.bytes (per partition) | segment.bytes | compression | Producer (WRITE+DESCRIBE) | Consumer (READ+DESCRIBE) |
|---|---|---|---|---|---|---|---|
| `lake.wazuh.alerts.v1` | 3 / 3 / 2 | 259200000 (72 h) | 2147483648 (2 GiB) | 134217728 | zstd | `svc-lake-wazuh` | `svc-lake-nifi` |
| `lake.graylog.events.v1` | 3 / 3 / 2 | 259200000 (72 h) | 2147483648 (2 GiB) | 134217728 | zstd | `svc-lake-graylog` | `svc-lake-nifi` |
| `lake.unifi.flows.v1` | 3 / 3 / 2 | 86400000 (24 h) | 536870912 (512 MiB) | 134217728 | zstd | `svc-lake-graylog` (UDM NETFLOW stream) | `svc-lake-nifi` |
| `lake.unifi.metrics.v1` | 3 / 3 / 2 | 259200000 (72 h) | 536870912 (512 MiB) | 134217728 | zstd | `svc-lake-unifi` | `svc-lake-nifi` |
| `lake.nifi.dlq.v1` | 3 / 3 / 2 | 604800000 (7 d) | 536870912 (512 MiB) | 134217728 | zstd | `svc-lake-nifi` | (replay: separate reviewed account, not created) |

All topics: `cleanup.policy=delete`, `unclean.leader.election.enable=false`. Consumer groups: `svc-lake-nifi` has READ+DESCRIBE on
the **PREFIXED** group `lake-nifi-` (NiFi uses `lake-nifi-siem`, `lake-nifi-net`, `lake-nifi-metrics`).
Disk bound per broker (all 15 partitions on every broker): 2x3x2 GiB + 3x3x0.5 GiB = 16.5 GiB retained, plus up to 15 x 128 MiB
open segments = about 18.4 GiB, under 40% of the 93 GB free on each `/data/kafka`. Indexes and internal topics are extra; recheck with real traffic.

Credentials: SCRAM-SHA-512, 8192 iterations. Vault KV v2 `creds/apps/kafka-ksec/datalake/<principal>`, field `password`
(+ non-secret `username`, `mechanism`, `bootstrap`, `security_protocol`, `truststore`, `acl`, `cluster`, `ticket`).
Client: `bootstrap.servers=ksec1.int.example.internal:9094,ksec2...:9094,ksec3...:9094`, `security.protocol=SASL_SSL`,
`sasl.mechanism=SCRAM-SHA-512`, trust anchor **int-EXAMPLE-CA** (PEM: `ssl.truststore.type=PEM`).

## Commands as run (secrets = `<placeholders>`; every Kafka command used the admin client file below)

Access: ksec1-3 accept SSH only via the DevNet jump host Graylog `.202.12`:
`ssh -i ~/.ssh/claude_admin -o 'ProxyCommand=ssh -i ~/.ssh/claude_admin -W %h:%p claude_admin@10.1.0.12' claude_admin@10.1.0.121`
(`-J` does not pass `-i` to the jump hop).

**0. Admin client (ephemeral, root-only tmpfs)**: `kafka-admin` password read from Vault `secret/kafka-sasl/kafka-admin#password`
by the claude.admin LDAP login and piped as the ONLY stdin of the render script:
```
# /run/dl12-1065 (root 0700), admin.properties (root 0600):
bootstrap.servers=ksec1.int.example.internal:9094,ksec2.int.example.internal:9094,ksec3.int.example.internal:9094
security.protocol=SASL_SSL
sasl.mechanism=SCRAM-SHA-512
ssl.truststore.type=PEM
ssl.truststore.location=/usr/local/share/ca-certificates/int-EXAMPLE-CA.crt
sasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required username="kafka-admin" password="<kafka-admin password>";
```
Gotchas: `/opt/kafka/current/config/producer.properties` is Apache's stock sample (`localhost:9092`, plaintext), not a KSEC
client (that is why the earlier preflight timed out). The Vault value has no trailing newline, so `IFS= read -r PW` returns 1:
use `read -r PW || true` under `set -e`, then check the length.

**1. Inventory (read-only)**
```
K=/opt/kafka/current/bin; C=/run/dl12-1065/admin.properties; B=ksec1.int.example.internal:9094
$K/kafka-broker-api-versions.sh --bootstrap-server $B --command-config $C        # ids 1,2,3
$K/kafka-metadata-quorum.sh --bootstrap-server $B --command-config $C describe --status   # leader 1, voters 1-3
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --list               # __consumer_offsets, jarvis.smoke
$K/kafka-topics.sh ... --describe --under-replicated-partitions ; --unavailable-partitions   # none
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --list                # svc-topic-manager, svc-kafka-exporter, svc-nifi-kafka (jarvis.), cortex-ai-lab-ro
$K/kafka-configs.sh ... --describe --entity-type users                           # kafka-admin, svc-broker, svc-nifi-kafka, svc-topic-manager, svc-kafka-exporter, cortex-ai-lab-ro
$K/kafka-configs.sh ... --describe --entity-type brokers --entity-name 1 --all   # auto.create=false, RF3, minISR2, 168h, 512MiB/256MiB, lz4, unclean=false
```
No `lake.*` topic or `svc-lake-*` user existed (no collision).

**2. Topics (one at a time; each refused if it already exists; each checked 3 partitions x 3 replicas all in ISR)**
```
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --create --topic lake.wazuh.alerts.v1 --partitions 3 --replication-factor 3 \
  --config cleanup.policy=delete --config min.insync.replicas=2 --config compression.type=zstd \
  --config retention.ms=259200000 --config retention.bytes=2147483648 --config segment.bytes=134217728 --config unclean.leader.election.enable=false
# lake.graylog.events.v1: same as wazuh | lake.unifi.flows.v1: retention.ms=86400000 retention.bytes=536870912
# lake.unifi.metrics.v1: retention.ms=259200000 retention.bytes=536870912 | lake.nifi.dlq.v1: retention.ms=604800000 retention.bytes=536870912
$K/kafka-topics.sh ... --describe --topic <topic>          # PartitionCount 3, RF 3, Isr 3 replicas on all partitions
$K/kafka-configs.sh ... --describe --entity-type topics --entity-name <topic>
```
(Kafka prints "topics with a period or underscore could collide": harmless, the names use periods only.)

**3a. SCRAM users (one at a time; password generated in Vault, piped as the only stdin of the script, never printed)**
```
# Vault (claude.admin LDAP): generate creds/apps/kafka-ksec/datalake/<principal>#password (secrets.token_urlsafe(32)), cas=0, then add metadata
# on ksec1, script dl12-scram.sh <principal>:  refuses if the user already has SCRAM credentials
$K/kafka-configs.sh ... --alter --entity-type users --entity-name <principal> --add-config-file <0600 file: SCRAM-SHA-512=[iterations=8192,password=<pw>]>
#   -> STILL FAILS on Kafka 4.4.0 (same as 4.3.1); stderr kept in a root-only file, never shown (it can echo the password)
$K/kafka-configs.sh ... --alter --entity-type users --entity-name <principal> --add-config 'SCRAM-SHA-512=[iterations=8192,password=<pw>]'
#   -> "Completed updating config"; the password is in that local process's argv only (sudo logs just the script name)
$K/kafka-configs.sh ... --describe --entity-type users --entity-name <principal>   # SCRAM-SHA-512=iterations=8192
```

**3b. ACLs (one grant at a time, all LITERAL topics; one PREFIXED group)**
```
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-wazuh   --operation WRITE --operation DESCRIBE --topic lake.wazuh.alerts.v1   --resource-pattern-type LITERAL
$K/kafka-acls.sh ... --add --allow-principal User:svc-lake-graylog --operation WRITE --operation DESCRIBE --topic lake.graylog.events.v1 --resource-pattern-type LITERAL
$K/kafka-acls.sh ... --add --allow-principal User:svc-lake-graylog --operation WRITE --operation DESCRIBE --topic lake.unifi.flows.v1    --resource-pattern-type LITERAL
$K/kafka-acls.sh ... --add --allow-principal User:svc-lake-unifi   --operation WRITE --operation DESCRIBE --topic lake.unifi.metrics.v1  --resource-pattern-type LITERAL
$K/kafka-acls.sh ... --add --allow-principal User:svc-lake-nifi    --operation READ  --operation DESCRIBE --topic <each of the 4 source topics> --resource-pattern-type LITERAL
$K/kafka-acls.sh ... --add --allow-principal User:svc-lake-nifi    --operation WRITE --operation DESCRIBE --topic lake.nifi.dlq.v1       --resource-pattern-type LITERAL
$K/kafka-acls.sh ... --add --allow-principal User:svc-lake-nifi    --operation READ  --operation DESCRIBE --group lake-nifi-             --resource-pattern-type PREFIXED
$K/kafka-acls.sh ... --list --principal User:<principal>        # read back each principal
```

**4. Proof with the real principals** (client files rendered like step 0 with each principal's password, root 0600)
```
printf '{"op":"1065","test":"dl12",...}\n' | $K/kafka-console-producer.sh --bootstrap-server $B --producer.config <principal>.properties --topic <topic> --producer-property acks=all
$K/kafka-console-consumer.sh --bootstrap-server $B --consumer.config svc-lake-nifi.properties --topic <topic> --group lake-nifi-dl12test --from-beginning --max-messages 1
```
| Test | Result |
|---|---|
| svc-lake-wazuh -> lake.wazuh.alerts.v1; svc-lake-graylog -> events + flows; svc-lake-unifi -> metrics; svc-lake-nifi -> dlq | **OK** (5/5) |
| svc-lake-nifi consumes each of the 4 source topics (group lake-nifi-dl12test) | **1/1 test record each** |
| svc-lake-wazuh -> lake.graylog.events.v1; svc-lake-unifi -> lake.wazuh.alerts.v1; svc-lake-graylog -> lake.unifi.metrics.v1 | **TopicAuthorizationException** |
| svc-lake-nifi -> lake.wazuh.alerts.v1 (write to a source) | **TopicAuthorizationException** |
| svc-lake-nifi read with group `dl12-wrong-group` (outside prefix) | **GroupAuthorizationException** |
| svc-lake-wazuh reading its own topic | **GroupAuthorizationException** |
| svc-lake-wazuh -> jarvis.smoke | **TopicAuthorizationException** |

**5. Remove the test data so NiFi never ingests it**
```
$K/kafka-get-offsets.sh ... --topic <topic> --time latest   # -> offsets JSON for partitions with data
$K/kafka-delete-records.sh --bootstrap-server $B --command-config $C --offset-json-file <json>   # low_watermark: 1 on each written partition
$K/kafka-consumer-groups.sh ... --delete --group lake-nifi-dl12test   # and lake-nifi-dl12x, dl12-wrong-group
# earliest == latest on all 5 topics afterwards (empty)
```

**6. Cleanup and health**: `shred -u /run/dl12-1065/*` (admin and 4 client files), `rmdir /run/dl12-1065`, scripts removed from /tmp.
`--under-replicated-partitions` 0, `--unavailable-partitions` 0; `kafka-combined` active on ksec1-3; 93 GB free each.

## For NiFi (Rick t17)
Use exactly these names (they already match `configs/datalake/nifi/parameter-context.template.json`). Consumer `group.id`s must start
with `lake-nifi-`. Before enabling any `PublishKafka`, keep failures in a visible queue (never auto-terminate). Replay of the DLQ needs
a separate, reviewed account (not created).
