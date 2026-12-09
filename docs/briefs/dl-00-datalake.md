# Data lake (ClickHouse) — planning briefs, OP #1055 scope add (James approved 2026-11-24)

Design decided with James:
- ONE ClickHouse server now (VM "chdl-1" proposed), ClickHouse Keeper on it from day one, every table ReplicatedMergeTree with {shard}/{replica} macros, queries via Distributed tables over a 1-node cluster, schema-as-code in GitLab. Second replica later = new node + same DDL.
- Pipeline: sources -> Kafka (existing Jarvis cluster; auto-create is OFF, topics must be created) -> NiFi (normalize to OCSF) -> ClickHouse. ClickHouse Kafka engine is the alternative path.
- Sources: SIEM (Wazuh alerts/archives, Graylog streams), UniFi UDM network metrics (clients, interfaces, WAN/LAN throughput, DPI), flow/throughput data (NetFlow/IPFIX if the UDM can export it).
- Access: Grafana ClickHouse plugin, built-in Play UI, Apache Superset (optional), official mcp-clickhouse (read-only account + quotas) behind the ollama-1 :8443 sidecar ingress, AD LDAP auth with AD groups -> ClickHouse roles, row policies, settings profiles/quotas, system.query_log shipped to Graylog, TTL retention per table, BACKUP to disk/S3-compatible (no MinIO: archived) nightly.
- Must not disturb the Open WebUI cutover running now (owui-a/b/db, ollama-1, chat DNS). PHASE: PLANNING ONLY — read-only everywhere, files only.

Common rules: C:/Users/labadmin/Scripts/owui-ha/briefs/00-COMMON.md (read-only, no secret values, private scratch, one deliverable, DONE line).
