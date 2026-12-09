# Data lake design draft — OP #1055 (Rick t17)

Planning artifact, 2026-11-23. No deployment or writes to live hosts were performed. **[V]** directly verified; **[D]** from local project documents; **[P]** proposed design; **[G]** gate requiring validation. The Open WebUI cutover hosts and chat DNS were not accessed.

## Decision and topology

[P] Deploy one `chdl-1` ClickHouse 26.8.36.3 LTS node on DevNet, with embedded single-member Keeper from day one, cluster `lake`, replicated local MergeTree tables and Distributed query tables. [V] The upstream [26.8.36.3 LTS release](https://github.com/ClickHouse/ClickHouse/releases/tag/v26.8.36.3-lts) was tagged 26 Oct 2026, more than two weeks before this draft. [G] Assign its IP, capacity, DNS, certificate, backup target and approved security boundary; stage-test the XML and SQL on exactly this build. The single node/Keeper is a failure domain. A future HA design needs multiple data replicas and a 3-voter Keeper quorum, not merely a second data node.

[P] Source → KSEC SASL_SSL Kafka → NiFi 2.12 OCSF transform → ClickHouse HTTPS JSONEachRow. NiFi retains explicit failure queues and DLQ. Grafana and an MCP service receive separate read-only roles. Source event IDs are deterministic, but at-least-once transport can duplicate rows; rollups are not exact until deduplication/reconciliation is designed. Schema and retention are in `configs/datalake/sql/10-schema.sql`.

## KSEC read-only inventory and placement

| Item | Evidence and decision |
|---|---|
| Version | [V] All ksec1–3 report Kafka **4.4.0**. The older 4.3.1 memory is superseded. |
| Listeners/security | [V] Broker SASL_SSL on 9094, controller listener on 9095, SCRAM-SHA-512; 9094/9095 listening on all three. [V] Auto-create disabled. |
| Topics | [V] KSEC exporter on ksec2 currently exposes `jarvis.smoke` and `__consumer_offsets`; `jarvis.smoke` has one observed offset on partition 2. Exporter view is not a privileged admin list. |
| ACLs | [G] Live ACL enumeration unavailable without a safe admin client properties file. Historical memory reports `svc-nifi-kafka` prefix access to `jarvis.` and `kafka-admin`, but this is not proof of current ACLs. Enumerate before any topic/account change. |
| Disk | [V] Each 98 GiB `/data/kafka` filesystem had 93 GiB free, 1% used; broker config caps retention at 512 MiB per partition and segments at 256 MiB by default. |
| Traffic/headroom | [V] Broker 1 JMX sampled BytesIn/Out totals were 0 at check time. [G] This does not establish sustained throughput. Collect 24h rates, network and disk latency, CPU, under-replicated partitions, ISR, request queues and lag; run representative load before production sizing. |

[P] Place Wazuh alerts/archives, Graylog events, UDM metrics/clients and, if export exists, UDM flows on KSEC. SIEM requires authenticated, encrypted transport. The other feeds contain device/client identifiers and benefit from the same protection and one NiFi security context. Leave the plaintext Jarvis cluster (`broker1-3` .202.101-.103) for existing workloads. This is the recommended change from the original brief's Jarvis topic placement; confirm final approval before provisioning. [D] Prometheus distinguishes KSEC with `cluster=jarvis-sec` and exporter on ksec2. Topic details, ACL grants and a disk budget are in `configs/datalake/kafka/README.md`.

## Files and deployment sequence

1. Render `configs/datalake/config.d/10-lake.xml.tmpl`, `20-ldap.xml.tmpl`, and `users.d/10-bootstrap.xml.tmpl` with real IP/DNS, AD domain/base DN, int-EXAMPLE-CA certificate, Vault-derived hashes and CIDRs. Keep port 8123/9000 disabled; use TLS 8443/9440. Reject unresolved tokens. Validate config on staging before any live install.
2. Validate Keeper and `system.clusters` for `lake`. Apply `sql/10-schema.sql`, then `sql/00-rbac.sql`; create service users from Vault, assign roles and network restrictions. Verify LDAPS group mapping with test users from each AD group and a user with none. Confirm row-policy and quota behavior.
3. Follow `kafka/README.md` to enumerate current KSEC ACLs/topics, benchmark, create only approved topics with RF3/min ISR2, provision separate SCRAM accounts, apply least-privilege literal ACLs, and test denied access. The flows topic is gated on real IPFIX/NetFlow output.
4. Build the source and processor chains in `nifi/README.md`, using sensitive parameter contexts, durable retry/quarantine/DLQ paths and backpressure. Test failed publish, invalid input, unavailable ClickHouse and replay before real data.
5. Render Grafana and MCP templates in `access/`. Pin the MCP image by digest at deployment, mount the CA, set a Vault secret and require the existing sidecar ingress authentication at `/clickhouse`. Deploy neither to cutover hosts during the current change window.
6. Verify query latency, retention, backup/restore, Grafana panels, Play, MCP allowed SQL and row visibility. Superset remains optional.

## PPSM requests (proposed, source/destination CIDRs TBD)

| Source → destination | Port/protocol | Purpose / boundary |
|---|---|---|
| Wazuh producer → ksec1–3 | 9094 TCP TLS | Alerts and archives; SCRAM producer |
| Graylog producer or NiFi HTTP bridge → ksec1–3 | 9094 TCP TLS | Graylog events; SCRAM producer |
| NiFi UDM poller → UDM | 443 TCP TLS | API metrics/clients; only if poller on NiFi approved |
| UDM flow collector → ksec1–3 | 9094 TCP TLS | IPFIX-derived JSON; gated on export capability |
| nific1/2 → ksec1–3 | 9094 TCP TLS | Consume all lake topics, DLQ publish |
| nific1/2 → chdl-1 | 8443 TCP TLS | JSONEachRow inserts |
| Grafana → chdl-1 | 8443 TCP TLS | Read-only datasource |
| ollama-1 MCP → chdl-1 | 8443 TCP TLS | Read-only queries |
| Authorized admins → chdl-1 | 8443 TCP TLS | Play HTTPS UI; optional 9440 native client |
| Future ClickHouse data replica → chdl-1 | 9440 TCP TLS | Distributed/native replication path; future only |
| chdl-1 ↔ future Keeper voters | 9234 TCP (secure transport to be designed) | Raft quorum; future only |
| chdl-1/future replica → Keeper voters | 9181 TCP (private) | Coordination; localhost for day one |
| Prometheus → chdl-1 | 9100 TCP | node_exporter; bind/ACL to monitoring only |
| chdl-1 → off-host backup target | 22 TCP SSH or approved TLS port | Backup transfer; target TBD |
| chdl-1 → dc1/dc2 | 636 TCP TLS | LDAPS authentication/group mapping |
| ollama-1 ingress → local MCP | 8000 TCP loopback | `/clickhouse` rewrite to `/mcp`; no PPSM crossing if local |

No public inbound ClickHouse port is planned. For future Keeper peers, verify the supported secure Raft configuration before opening 9234 across hosts; keep day-one coordination local. Source hostnames, addresses and firewall ownership must be completed in a PPSM ticket.

## Major gates and evidence

[G] Confirm Graylog Kafka output capability; otherwise implement the documented HTTP-to-NiFi bridge. Confirm Wazuh archive logging and record rate. Confirm UDM flow/IPFIX export and privacy policy; interface and client metrics alone do not imply flow export. [G] Measure ingestion volume and tune Kafka 512 MiB/partition cap, ClickHouse TTL and disks from sample data. [G] Stage-test ClickHouse DDL/LDAP/role mapping and Grafana plugin provisioning; no ClickHouse binary was run in this planning task. [G] Resolve the MCP v0.7.0 image digest and verify ingress path rewrite, Host/Origin validation, auth and read-only role. [G] Select an off-host backup target and complete a restore test.

Primary references: [ClickHouse release](https://github.com/ClickHouse/ClickHouse/releases/tag/v26.8.36.3-lts), [ClickHouse Keeper](https://clickhouse.com/docs/guides/oss/deployment-and-scaling/keeper), [LDAP role mapping](https://clickhouse.com/docs/concepts/features/security/external-authenticators/ldap), [Distributed engine](https://clickhouse.com/docs/engines/table-engines/special/distributed), [backup/restore](https://clickhouse.com/docs/concepts/features/backup-restore/overview), [mcp-clickhouse v0.7.0](https://github.com/ClickHouse/mcp-clickhouse/releases/tag/v0.7.0), [NiFi ConsumeKafka](https://nifi.apache.org/components/org.apache.nifi.kafka.processors.ConsumeKafka/).
