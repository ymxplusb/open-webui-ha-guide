-- OP #1065 security-first DDL. Validate on ClickHouse 26.8.36.3 staging.
-- Insert into _local tables; query Distributed tables over one-node cluster lake.
-- MVs run as DEFINER lake_admin (2026-11-24): with the default INVOKER-style check the INSERT-only ingest_nifi was refused (needs SELECT on the source
-- while pushing to the view). lake_admin (role admin) must therefore exist BEFORE this file is applied (25.4 user, then 25.3 schema).
CREATE DATABASE IF NOT EXISTS siem;
CREATE DATABASE IF NOT EXISTS net;
CREATE DATABASE IF NOT EXISTS metrics;

CREATE TABLE IF NOT EXISTS siem.ocsf_events_local (
 event_id String, source LowCardinality(String), stream LowCardinality(String),
 class_uid UInt32, category_uid UInt32, severity_id UInt8,
 time DateTime64(3,'UTC'), site LowCardinality(String),
 src_ip String, dst_ip String, actor String, rule_id String,
 product LowCardinality(String), raw JSON(max_dynamic_paths=256),
 ingested_at DateTime64(3,'UTC') DEFAULT now64(3)
) ENGINE=ReplicatedMergeTree('/clickhouse/tables/{shard}/siem/ocsf_events_local','{replica}')
PARTITION BY toYYYYMM(time) ORDER BY (source,time,event_id)
TTL time + INTERVAL 365 DAY DELETE;
CREATE TABLE IF NOT EXISTS siem.ocsf_events AS siem.ocsf_events_local
ENGINE=Distributed('lake','siem','ocsf_events_local',cityHash64(event_id));

CREATE TABLE IF NOT EXISTS net.flows_local (
 event_id String, time DateTime64(3,'UTC'), site LowCardinality(String),
 src_ip String, dst_ip String, src_port UInt16, dst_port UInt16,
 protocol LowCardinality(String), bytes UInt64, packets UInt64,
 collector LowCardinality(String), raw JSON(max_dynamic_paths=128)
) ENGINE=ReplicatedMergeTree('/clickhouse/tables/{shard}/net/flows_local','{replica}')
PARTITION BY toYYYYMM(time) ORDER BY (site,time,src_ip,event_id)
TTL time + INTERVAL 180 DAY DELETE;
CREATE TABLE IF NOT EXISTS net.flows AS net.flows_local
ENGINE=Distributed('lake','net','flows_local',cityHash64(event_id));

-- Raw selected unpoller samples, 5 minute cadence. Strip PII labels before Kafka.
CREATE TABLE IF NOT EXISTS metrics.unpoller_samples_local (
 sample_id String, time DateTime64(3,'UTC'), site LowCardinality(String),
 target LowCardinality(String), metric LowCardinality(String),
 value Float64, unit LowCardinality(String), source_job LowCardinality(String)
) ENGINE=ReplicatedMergeTree('/clickhouse/tables/{shard}/metrics/unpoller_samples_local','{replica}')
PARTITION BY toYYYYMM(time) ORDER BY (metric,site,target,time,sample_id)
TTL time + INTERVAL 90 DAY DELETE;
CREATE TABLE IF NOT EXISTS metrics.unpoller_samples AS metrics.unpoller_samples_local
ENGINE=Distributed('lake','metrics','unpoller_samples_local',cityHash64(sample_id));

-- SummingMergeTree rows merge asynchronously; queries must sum partial rows.
CREATE TABLE IF NOT EXISTS net.host_bytes_hour_local (
 hour DateTime('UTC'), site LowCardinality(String), src_ip String,
 bytes UInt64, packets UInt64
) ENGINE=ReplicatedSummingMergeTree('/clickhouse/tables/{shard}/net/host_bytes_hour_local','{replica}')
PARTITION BY toYYYYMM(hour) ORDER BY (site,hour,src_ip)
TTL hour + INTERVAL 1095 DAY DELETE;
CREATE TABLE IF NOT EXISTS net.host_bytes_hour AS net.host_bytes_hour_local
ENGINE=Distributed('lake','net','host_bytes_hour_local',cityHash64(src_ip));
CREATE MATERIALIZED VIEW IF NOT EXISTS net.mv_host_bytes_hour TO net.host_bytes_hour_local
  DEFINER = lake_admin SQL SECURITY DEFINER AS
SELECT toStartOfHour(time) hour,site,src_ip,sum(bytes) bytes,sum(packets) packets
FROM net.flows_local GROUP BY hour,site,src_ip;

CREATE TABLE IF NOT EXISTS net.top_talkers_day_local (
 day Date, site LowCardinality(String), src_ip String, bytes UInt64
) ENGINE=ReplicatedSummingMergeTree('/clickhouse/tables/{shard}/net/top_talkers_day_local','{replica}')
PARTITION BY toYYYYMM(day) ORDER BY (site,day,src_ip)
TTL day + INTERVAL 1095 DAY DELETE;
CREATE TABLE IF NOT EXISTS net.top_talkers_day AS net.top_talkers_day_local
ENGINE=Distributed('lake','net','top_talkers_day_local',cityHash64(src_ip));
CREATE MATERIALIZED VIEW IF NOT EXISTS net.mv_top_talkers_day TO net.top_talkers_day_local
  DEFINER = lake_admin SQL SECURITY DEFINER AS
SELECT toDate(time) day,site,src_ip,sum(bytes) bytes FROM net.flows_local GROUP BY day,site,src_ip;

CREATE TABLE IF NOT EXISTS siem.alerts_rule_hour_local (
 hour DateTime('UTC'), source LowCardinality(String), rule_id String, events UInt64
) ENGINE=ReplicatedSummingMergeTree('/clickhouse/tables/{shard}/siem/alerts_rule_hour_local','{replica}')
PARTITION BY toYYYYMM(hour) ORDER BY (source,hour,rule_id)
TTL hour + INTERVAL 1095 DAY DELETE;
CREATE TABLE IF NOT EXISTS siem.alerts_rule_hour AS siem.alerts_rule_hour_local
ENGINE=Distributed('lake','siem','alerts_rule_hour_local',cityHash64(rule_id));
CREATE MATERIALIZED VIEW IF NOT EXISTS siem.mv_alerts_rule_hour TO siem.alerts_rule_hour_local
  DEFINER = lake_admin SQL SECURITY DEFINER AS
SELECT toStartOfHour(time) hour,source,rule_id,count() events
FROM siem.ocsf_events_local GROUP BY hour,source,rule_id;

CREATE TABLE IF NOT EXISTS metrics.unpoller_hour_local (
 hour DateTime('UTC'), site LowCardinality(String), target LowCardinality(String),
 metric LowCardinality(String), samples SimpleAggregateFunction(sum,UInt64), value_sum SimpleAggregateFunction(sum,Float64),
 value_min SimpleAggregateFunction(min,Float64), value_max SimpleAggregateFunction(max,Float64)
) ENGINE=ReplicatedAggregatingMergeTree('/clickhouse/tables/{shard}/metrics/unpoller_hour_local','{replica}')
PARTITION BY toYYYYMM(hour) ORDER BY (metric,site,target,hour)
TTL hour + INTERVAL 1095 DAY DELETE;
CREATE TABLE IF NOT EXISTS metrics.unpoller_hour AS metrics.unpoller_hour_local
ENGINE=Distributed('lake','metrics','unpoller_hour_local',cityHash64(target));
CREATE MATERIALIZED VIEW IF NOT EXISTS metrics.mv_unpoller_hour TO metrics.unpoller_hour_local
  DEFINER = lake_admin SQL SECURITY DEFINER AS
SELECT toStartOfHour(time) hour,site,target,metric,count() samples,
 sum(value) value_sum,min(value) value_min,max(value) value_max
FROM metrics.unpoller_samples_local GROUP BY hour,site,target,metric;
