# OP #1065 — Rick NiFi/source wiring handoff

2026-11-23 local date. **Files only:** no NiFi or source configuration was changed and no processor was started. `[V]` means checked read-only on the live host, `[D]` local project memory, `[P]` design choice, `[G]` release gate.

## Deliverables

- `configs/datalake/nifi/README.md`: ordered source-to-KSEC and KSEC-to-ClickHouse steps, processor settings, retries, failure queues, capacity gates and acceptance cases.
- `configs/datalake/nifi/jolt/{wazuh-alert,graylog-security,graylog-netflow,unpoller-sample}.json`: source field maps retaining SIEM/flow raw JSON. These require sample-record execution in NiFi staging before activation.
- `configs/datalake/nifi/parameter-context.template.json`: parameter names and explicit non-secret placeholders; no credential values.
- `configs/datalake/sql/10-schema.sql`: security-first tables, 365-day SIEM raw, 180-day NetFlow, 90-day unpoller samples, 1095-day hour rollups; ReplicatedMergeTree family and Distributed query tables on `lake`.

## Verified source choices

| Feed | Read-only evidence | Chosen wiring |
|---|---|---|
| Wazuh | [V] wazuh-1 `.160`: manager and Filebeat active; `alerts.json` exists, `archives.json` absent; Filebeat output is Elasticsearch. | [P] Separate Vector JSONL tail with checkpoint and bounded disk buffer to `lake.wazuh.alerts.v1`; leave Wazuh/Filebeat indexing intact. |
| Graylog security | [V] Graylog `.12` is 7.2.2; Mongo exposes `Windows Stream`, `Ubuntu Stream`, `Unifi Steam`; no configured outputs and zero `licenses` records in queried collection. [External] [Graylog Kafka output requires Enterprise](https://go2docs.graylog.org/current/interacting_with_your_log_data/kafka_output.htm). | [P] NiFi Search Scripting API pull by **exact stream IDs**, fixed absolute windows, pages, watermark after Kafka acknowledgement; `lake.graylog.events.v1`. VMware/Default excluded. |
| UDM NetFlow | [V] Graylog `.12` Java process listens on UDP 2055 and has `UDM NETFLOW STREAM` (`69e590a5288573c4bfafbc35`). | [P] Pull this one stream through the same API to `lake.unifi.flows.v1`; no second NetFlow listener. [G] Verify a sample's field names and measured rate. |
| UniFi metrics | [V] Prometheus `.80` has 362 `unpoller_` metric names; checked client receive series and device CPU series. [V] nific1 reaches `https://prom.int.example.internal/api/v1/query` with HTTP 200. | [P] NiFi 5-minute `query_range` pull of four allowlisted gauges to `lake.unifi.metrics.v1`; strip direct PII labels, store 90-day samples plus 3-year hour rollup. |
| NiFi layout | [V] nific1 `.105` and nific2 `.106` have active NiFi 2.12.0. nific1 uses `flow.json.gz`; existing root child groups showed no version-control metadata. [D] nific3 `.107` is ZooKeeper only. | [P] Build separate stopped `lake-security-v1` group, export scrubbed definition for review, then schedule activation after chdl-1 and KSEC topics. |

## Gates before coordinator schedules activation

1. [G] KSEC topic/SCRAM/ACL work is still pending in the Kafka seat's `configs/datalake/kafka/README.md` execution record. That file currently contains an older seven-topic table and explicitly marks it superseded. Use the four exact input topics above plus `lake.nifi.dlq.v1`; reconcile the Kafka seat's commands and principals before creation. Never start `PublishKafka` against a missing topic; auto-create is off.
2. [G] Obtain a dedicated Graylog search token with stream-limited read access; the previously documented DevNet token was stale. Validate API `schema`/`datarows`, peak-window pagination, stream IDs, sampled field names and no access to Default/VMware. If 5-minute windows cannot drain before Graylog retention, use a different licensed/output design.
3. [G] Stage-test Jolt chains, explicit reader/writer schemas, OCSF-aligned mapping, ClickHouse JSONEachRow and SQL on 26.8.36.3. Wazuh is mapped to Detection Finding `2004` / Findings `2` per the [official OCSF class](https://schema.ocsf.io/classes/detection_finding). The lake table is OCSF-aligned, not a full OCSF object.
4. [G] Measure compressed bytes per 24-hour source sample and extrapolate all retention classes against the 750 GB data disk. Wazuh alone is ~0.65M/day; at 500 bytes compressed per event it would use ~119 GB for a year, at 2 KiB ~486 GB. Leave ~25% disk for merges/growth, targeting ≤560 GB of projected data. Flow volume is not measured.
5. [G] NiFi offsets commit on successful receipt into a NiFi session, ahead of ClickHouse insertion. Confirm durable queue capacity, alerting, replay and duplicate reconciliation. No failure relationship is auto-terminated. No exactly-once guarantee is claimed.

Static verification: all five new JSON files parsed locally; SQL/processor behavior still needs staging execution. No secret value was read, printed or written.

Sources: [NiFi Kafka3ConnectionService](https://nifi.apache.org/components/org.apache.nifi.kafka.service.Kafka3ConnectionService/), [ConsumeKafka 2.12](https://nifi.apache.org/components/org.apache.nifi.kafka.processors.ConsumeKafka/), [JoltTransformJSON 2.12](https://nifi.apache.org/components/org.apache.nifi.processors.jolt.JoltTransformJSON/), [Graylog Search API](https://go2docs.graylog.org/current/making_sense_of_your_log_data/simple_search_scripting_api.htm), [ClickHouse JSON](https://clickhouse.com/docs/reference/data-types/newjson).
