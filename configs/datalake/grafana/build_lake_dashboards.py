#!/usr/bin/env python3
"""OP #1065 - build the three Data Lake dashboards (Grafana 13.3, grafana-clickhouse-datasource 4.23.x).
Writes lake-siem.json, lake-network.json, lake-ingest-health.json next to this file.
Import: POST /api/dashboards/db {"dashboard": <json>, "folderUid": "data-lake", "overwrite": true}
No secrets in here: the datasource is referenced by uid only (clickhouse-lake)."""
import json, os

DS = {"type": "grafana-clickhouse-datasource", "uid": "clickhouse-lake"}
PLUGIN_VER = "4.23.4"
TS, TABLE = 0, 1   # plugin Format enum: TIMESERIES=0, TABLE=1
OUT = os.path.dirname(os.path.abspath(__file__))


def target(sql, fmt, ref="A"):
    return {"refId": ref, "datasource": DS, "editorType": "sql", "rawSql": sql.strip(),
            "format": fmt, "queryType": "timeseries" if fmt == TS else "table", "pluginVersion": PLUGIN_VER}


class Grid:
    def __init__(self):
        self.x = 0; self.y = 0; self.rowh = 0; self.id = 0

    def place(self, w, h):
        if self.x + w > 24:
            self.x = 0; self.y += self.rowh; self.rowh = 0
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x += w; self.rowh = max(self.rowh, h); self.id += 1
        return pos, self.id


def panel(g, ptype, title, sql, fmt, w=12, h=8, unit=None, desc="", options=None, fieldcfg=None, overrides=None):
    pos, pid = g.place(w, h)
    defaults = {"unit": unit} if unit else {}
    if fieldcfg:
        defaults.update(fieldcfg)
    p = {"id": pid, "type": ptype, "title": title, "description": desc, "gridPos": pos, "datasource": DS,
         "pluginVersion": "13.3.1", "targets": [target(sql, fmt)],
         "fieldConfig": {"defaults": defaults, "overrides": overrides or []}, "options": options or {}}
    if ptype == "timeseries":
        p["fieldConfig"]["defaults"].setdefault("custom", {"drawStyle": "bars", "stacking": {"mode": "normal", "group": "A"},
                                                         "fillOpacity": 80, "lineWidth": 1, "showPoints": "never"})
        p["options"] = options or {"legend": {"displayMode": "table", "placement": "right", "calcs": ["sum"]},
                                   "tooltip": {"mode": "multi", "sort": "desc"}}
    return p


def var_custom(name, label, query, all_value=None, multi=True, desc=""):
    opts = [{"text": k.split(" : ")[0], "value": k.split(" : ")[1], "selected": False} for k in query.split(",")]
    v = {"name": name, "label": label, "type": "custom", "query": query, "multi": multi, "includeAll": all_value is not None,
         "options": opts, "description": desc, "hide": 0}
    if all_value is not None:
        v["allValue"] = all_value
        v["current"] = {"text": ["All"], "value": ["$__all"]}
    else:
        v["current"] = {"text": opts[0]["text"], "value": opts[0]["value"]}
    return v


def var_query(name, label, sql, all_value, desc=""):
    return {"name": name, "label": label, "type": "query", "datasource": DS,
            "query": {"rawSql": sql, "editorType": "sql", "format": TABLE, "queryType": "table", "pluginVersion": PLUGIN_VER},
            "definition": sql, "refresh": 2, "multi": True, "includeAll": True, "allValue": all_value,
            "current": {"text": ["All"], "value": ["$__all"]}, "sort": 1, "description": desc, "hide": 0}


def bucket_var():
    v = var_custom("bucket", "Bucket", "10 minutes : 10 MINUTE,1 hour : 1 HOUR,1 day : 1 DAY", multi=False,
                   desc="Time bucket for raw-table charts. Rollup charts are always hourly.")
    v["current"] = {"text": "1 hour", "value": "1 HOUR"}
    return v


def dash(uid, title, panels, variables, tags, desc):
    return {"uid": uid, "title": title, "description": desc, "tags": ["data-lake", "clickhouse", "op-1065"] + tags,
            "timezone": "browser", "editable": True, "graphTooltip": 1, "schemaVersion": 41,
            "time": {"from": "now-24h", "to": "now"}, "refresh": "5m",
            "templating": {"list": variables}, "annotations": {"list": []},
            "links": [{"title": "Data Lake", "type": "dashboards", "tags": ["data-lake"], "asDropdown": True,
                       "includeVars": False, "keepTime": True}],
            "panels": panels}


BAR_OPTS = {"displayMode": "gradient", "orientation": "horizontal", "showUnfilled": True, "valueMode": "color",
            "reduceOptions": {"calcs": [], "fields": "", "values": True}}
LINE = {"drawStyle": "line", "lineWidth": 2, "fillOpacity": 10, "showPoints": "never", "stacking": {"mode": "none"}}

# ---------------- SIEM ----------------
SEV_NAME = ("multiIf(severity_id=0,'0 Unknown',severity_id=1,'1 Informational',severity_id=2,'2 Low',"
            "severity_id=3,'3 Medium',severity_id=4,'4 High',severity_id=5,'5 Critical','6 Fatal')")
SRC = "('__all__' IN (${source:singlequote}) OR source IN (${source:singlequote}))"
SIEM_WHERE = "$__timeFilter(time) AND " + SRC + " AND severity_id IN (${severity:csv})"
WLEVEL = "toUInt8OrZero(toString(raw.rule.level))"
g = Grid(); P = []
P.append(panel(g, "stat", "Events in range", f"SELECT count() AS events FROM siem.ocsf_events WHERE {SIEM_WHERE}", TABLE, w=6, h=4, unit="short"))
P.append(panel(g, "stat", "High / Critical / Fatal events",
               f"SELECT count() AS events FROM siem.ocsf_events WHERE {SIEM_WHERE} AND severity_id >= 4", TABLE, w=6, h=4, unit="short",
               fieldcfg={"color": {"mode": "thresholds"}, "thresholds": {"mode": "absolute", "steps": [
                   {"color": "green", "value": None}, {"color": "orange", "value": 1}, {"color": "red", "value": 100}]}}))
P.append(panel(g, "stat", "Distinct agents", f"SELECT uniqExact(actor) AS agents FROM siem.ocsf_events WHERE {SIEM_WHERE} AND actor != ''", TABLE, w=6, h=4, unit="short"))
P.append(panel(g, "stat", "Distinct rules", f"SELECT uniqExact(rule_id) AS rules FROM siem.ocsf_events WHERE {SIEM_WHERE} AND rule_id != ''", TABLE, w=6, h=4, unit="short"))
P.append(panel(g, "timeseries", "Events per bucket by OCSF severity", f"""
SELECT toStartOfInterval(time, INTERVAL ${{bucket}}) AS t, {SEV_NAME} AS severity, count() AS events
FROM siem.ocsf_events WHERE {SIEM_WHERE}
GROUP BY t, severity ORDER BY t""", TS, w=12, h=9, unit="short", desc="Raw Distributed table siem.ocsf_events; OCSF severity_id 0-6."))
P.append(panel(g, "timeseries", "Wazuh alerts per bucket by rule level", f"""
SELECT toStartOfInterval(time, INTERVAL ${{bucket}}) AS t, concat('level ', leftPad(toString({WLEVEL}), 2, '0')) AS level, count() AS alerts
FROM siem.ocsf_events WHERE {SIEM_WHERE} AND source = 'wazuh_alerts'
GROUP BY t, level ORDER BY t""", TS, w=12, h=9, unit="short", desc="Wazuh rule.level (0-15) read from the raw JSON column."))
P.append(panel(g, "timeseries", "Events per hour by source (rollup siem.alerts_rule_hour)", f"""
SELECT hour AS t, source, sum(events) AS events
FROM siem.alerts_rule_hour WHERE $__timeFilter(hour) AND {SRC}
GROUP BY t, source ORDER BY t""", TS, w=24, h=7, unit="short",
    desc="Hourly rollup (SummingMergeTree; partial rows are summed at query time). Not filtered by severity: the rollup has no severity column."))
P.append(panel(g, "table", "Top rules", f"""
SELECT r.rule_id AS rule, d.description AS description, d.max_level AS wazuh_level, r.events AS events
FROM (SELECT rule_id, sum(events) AS events FROM siem.alerts_rule_hour
      WHERE $__timeFilter(hour) AND rule_id != '' AND {SRC}
      GROUP BY rule_id ORDER BY events DESC LIMIT 25) AS r
LEFT JOIN (SELECT rule_id, any(toString(raw.rule.description)) AS description, max({WLEVEL}) AS max_level
      FROM siem.ocsf_events WHERE $__timeFilter(time) AND rule_id != '' GROUP BY rule_id) AS d USING (rule_id)
ORDER BY events DESC""", TABLE, w=12, h=10, desc="Counts from the hourly rollup; description and level looked up from raw events."))
P.append(panel(g, "bargauge", "Top agents", f"""
SELECT actor AS agent, count() AS events FROM siem.ocsf_events
WHERE {SIEM_WHERE} AND actor != '' GROUP BY agent ORDER BY events DESC LIMIT 20""", TABLE, w=12, h=10, unit="short", options=BAR_OPTS))
P.append(panel(g, "table", "Latest high-severity events (OCSF >= High or Wazuh level >= 10)", f"""
SELECT time, source, {SEV_NAME} AS severity, {WLEVEL} AS wazuh_level, actor AS agent, rule_id,
       toString(raw.rule.description) AS description, src_ip, dst_ip
FROM siem.ocsf_events
WHERE {SIEM_WHERE} AND (severity_id >= 4 OR (source = 'wazuh_alerts' AND {WLEVEL} >= 10))
ORDER BY time DESC LIMIT 200""", TABLE, w=24, h=12))
siem_vars = [
    var_query("source", "Source", "SELECT DISTINCT source FROM siem.alerts_rule_hour WHERE hour > now() - INTERVAL 30 DAY ORDER BY source",
              "'__all__'", desc="Event source (wazuh_alerts, graylog_security, ...)."),
    var_custom("severity", "OCSF severity", "Unknown : 0,Informational : 1,Low : 2,Medium : 3,High : 4,Critical : 5,Fatal : 6",
               all_value="0,1,2,3,4,5,6", desc="OCSF severity_id filter for raw-table panels."),
    bucket_var()]
siem = dash("lake-siem", "Lake – SIEM", P, siem_vars, ["siem"], "Wazuh/Graylog security events in the ClickHouse data lake (siem.*).")

# ---------------- Network ----------------
SITE = "('__all__' IN (${site:singlequote}) OR site IN (${site:singlequote}))"
CLIENT_METRICS = "('unpoller_client_receive_rate_bytes', 'unpoller_client_transmit_rate_bytes')"
g = Grid(); P = []
P.append(panel(g, "timeseries", "NetFlow bytes per hour (rollup net.host_bytes_hour)", f"""
SELECT hour AS t, site, sum(bytes) AS bytes FROM net.host_bytes_hour
WHERE $__timeFilter(hour) AND {SITE} GROUP BY t, site ORDER BY t""", TS, w=12, h=8, unit="decbytes"))
P.append(panel(g, "timeseries", "NetFlow packets per hour (rollup net.host_bytes_hour)", f"""
SELECT hour AS t, site, sum(packets) AS packets FROM net.host_bytes_hour
WHERE $__timeFilter(hour) AND {SITE} GROUP BY t, site ORDER BY t""", TS, w=12, h=8, unit="short"))
P.append(panel(g, "bargauge", "Top talkers - source (rollup)", f"""
SELECT src_ip AS source, sum(bytes) AS bytes FROM net.host_bytes_hour
WHERE $__timeFilter(hour) AND {SITE} GROUP BY source ORDER BY bytes DESC LIMIT 15""", TABLE, w=8, h=10, unit="decbytes", options=BAR_OPTS))
P.append(panel(g, "bargauge", "Top talkers - destination (raw net.flows)", f"""
SELECT dst_ip AS destination, sum(bytes) AS bytes FROM net.flows
WHERE $__timeFilter(time) AND {SITE} GROUP BY destination ORDER BY bytes DESC LIMIT 15""", TABLE, w=8, h=10, unit="decbytes", options=BAR_OPTS))
P.append(panel(g, "table", "Top conversations (raw net.flows)", f"""
SELECT src_ip, dst_ip, dst_port, protocol, sum(bytes) AS bytes, sum(packets) AS packets, count() AS flows
FROM net.flows WHERE $__timeFilter(time) AND {SITE}
GROUP BY src_ip, dst_ip, dst_port, protocol ORDER BY bytes DESC LIMIT 50""", TABLE, w=8, h=10,
    overrides=[{"matcher": {"id": "byName", "options": "bytes"}, "properties": [{"id": "unit", "value": "decbytes"}]}]))
P.append(panel(g, "timeseries", "UniFi clients - total rx / tx rate (hourly avg, rollup metrics.unpoller_hour)", f"""
SELECT hour AS t, if(metric = 'unpoller_client_receive_rate_bytes', 'rx', 'tx') AS direction, sum(value_sum / samples) AS rate
FROM metrics.unpoller_hour
WHERE $__timeFilter(hour) AND {SITE} AND metric IN {CLIENT_METRICS}
GROUP BY t, direction ORDER BY t""", TS, w=12, h=8, unit="Bps",
    desc="Sum over clients of each client's hourly average rate. Client ids are HMAC pseudonyms (c-...).",
    options={"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["mean", "max"]}, "tooltip": {"mode": "multi", "sort": "desc"}},
    fieldcfg={"custom": dict(LINE)}))
P.append(panel(g, "table", "Top UniFi clients by rx+tx (avg over range)", f"""
SELECT target AS client, site,
       sumIf(value_sum, metric = 'unpoller_client_receive_rate_bytes') / greatest(sumIf(samples, metric = 'unpoller_client_receive_rate_bytes'), 1) AS avg_rx,
       sumIf(value_sum, metric = 'unpoller_client_transmit_rate_bytes') / greatest(sumIf(samples, metric = 'unpoller_client_transmit_rate_bytes'), 1) AS avg_tx
FROM metrics.unpoller_hour
WHERE $__timeFilter(hour) AND {SITE} AND metric IN {CLIENT_METRICS}
GROUP BY client, site ORDER BY avg_rx + avg_tx DESC LIMIT 25""", TABLE, w=12, h=8,
    overrides=[{"matcher": {"id": "byRegexp", "options": "avg_.*"}, "properties": [{"id": "unit", "value": "Bps"}]}]))
P.append(panel(g, "timeseries", "UniFi device CPU (5-min samples, metrics.unpoller_samples)", f"""
SELECT toStartOfInterval(time, INTERVAL 5 MINUTE) AS t, target AS device, avg(value) AS cpu
FROM metrics.unpoller_samples
WHERE $__timeFilter(time) AND {SITE} AND metric = 'unpoller_device_cpu_utilization_ratio'
GROUP BY t, device ORDER BY t""", TS, w=24, h=8, unit="percentunit",
    options={"legend": {"displayMode": "table", "placement": "right", "calcs": ["mean", "max"]}, "tooltip": {"mode": "multi", "sort": "desc"}},
    fieldcfg={"min": 0, "max": 1, "custom": dict(LINE, lineWidth=1, fillOpacity=0)}))
net_vars = [var_query("site", "Site",
                      "SELECT DISTINCT site FROM (SELECT site FROM net.host_bytes_hour WHERE hour > now() - INTERVAL 30 DAY "
                      "UNION ALL SELECT site FROM metrics.unpoller_hour WHERE hour > now() - INTERVAL 30 DAY) ORDER BY site",
                      "'__all__'", desc="Site label from flows / unpoller.")]
network = dash("lake-network", "Lake – Network", P, net_vars, ["network"],
               "NetFlow and UniFi (unpoller) data in the ClickHouse data lake (net.*, metrics.*).")

# ---------------- Ingest health ----------------
DBS = "database IN ('siem', 'net', 'metrics')"
QH = "ops.query_health"   # view over system.query_log WITHOUT query text; raw query_log is not granted to grafana_ro
LAG_SQL = " UNION ALL ".join(
    f"SELECT '{t}' AS tbl, count() AS rows_24h, if(count() = 0, NULL, max(time)) AS newest_event, "
    f"if(count() = 0, NULL, dateDiff('second', max(time), now64(3))) AS lag_s FROM {t} WHERE time > now() - INTERVAL 1 DAY"
    for t in ("siem.ocsf_events", "net.flows", "metrics.unpoller_samples")) + " ORDER BY tbl"
g = Grid(); P = []
P.append(panel(g, "timeseries", "Rows ingested per table per 10 min", """
SELECT toStartOfTenMinutes(ingested_at) AS t, 'siem.ocsf_events' AS tbl, count() AS rows FROM siem.ocsf_events WHERE $__timeFilter(ingested_at) GROUP BY t
UNION ALL
SELECT toStartOfTenMinutes(time) AS t, 'net.flows' AS tbl, count() AS rows FROM net.flows WHERE $__timeFilter(time) GROUP BY t
UNION ALL
SELECT toStartOfTenMinutes(time) AS t, 'metrics.unpoller_samples' AS tbl, count() AS rows FROM metrics.unpoller_samples WHERE $__timeFilter(time) GROUP BY t
ORDER BY t""", TS, w=24, h=8, unit="short",
    desc="siem uses ingested_at (arrival time); net.flows and unpoller_samples have no ingest column, so they are bucketed by event time."))
P.append(panel(g, "table", "Newest event per table (lag)", LAG_SQL, TABLE, w=12, h=7,
    desc="Looks back 24 h regardless of the time picker. Empty lag = no rows in 24 h.",
    overrides=[{"matcher": {"id": "byName", "options": "lag_s"}, "properties": [
        {"id": "unit", "value": "s"}, {"id": "custom.cellOptions", "value": {"type": "color-background"}},
        {"id": "thresholds", "value": {"mode": "absolute", "steps": [
            {"color": "green", "value": None}, {"color": "orange", "value": 900}, {"color": "red", "value": 3600}]}}]}]))
P.append(panel(g, "table", "Disks", """
SELECT name, path, type, total_space - free_space AS used, total_space AS total,
       if(total_space = 0, NULL, (total_space - free_space) / total_space) AS used_ratio
FROM system.disks ORDER BY name""", TABLE, w=12, h=7,
    overrides=[{"matcher": {"id": "byRegexp", "options": "^(used|total)$"}, "properties": [{"id": "unit", "value": "bytes"}]},
               {"matcher": {"id": "byName", "options": "used_ratio"}, "properties": [
                   {"id": "unit", "value": "percentunit"}, {"id": "custom.cellOptions", "value": {"type": "gauge", "mode": "basic"}},
                   {"id": "min", "value": 0}, {"id": "max", "value": 1},
                   {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                       {"color": "green", "value": None}, {"color": "orange", "value": 0.75}, {"color": "red", "value": 0.9}]}}]}]))
P.append(panel(g, "table", "Active parts per table", f"""
SELECT concat(database, '.', table) AS tbl, count() AS active_parts, max(level) AS max_level, sum(rows) AS rows,
       sum(bytes_on_disk) AS on_disk, sum(data_uncompressed_bytes) AS uncompressed, max(modification_time) AS last_part
FROM system.parts WHERE active AND {DBS} GROUP BY tbl ORDER BY on_disk DESC""", TABLE, w=12, h=8,
    overrides=[{"matcher": {"id": "byRegexp", "options": "^(on_disk|uncompressed)$"}, "properties": [{"id": "unit", "value": "bytes"}]},
               {"matcher": {"id": "byName", "options": "active_parts"}, "properties": [
                   {"id": "custom.cellOptions", "value": {"type": "color-text"}},
                   {"id": "thresholds", "value": {"mode": "absolute", "steps": [
                       {"color": "green", "value": None}, {"color": "orange", "value": 300}, {"color": "red", "value": 1000}]}}]}]))
P.append(panel(g, "table", "Merges in progress", f"""
SELECT concat(database, '.', table) AS tbl, round(elapsed, 1) AS elapsed_s, round(progress, 3) AS progress,
       num_parts, total_size_bytes_compressed AS size, merge_type
FROM system.merges WHERE {DBS} ORDER BY elapsed DESC""", TABLE, w=12, h=8,
    overrides=[{"matcher": {"id": "byName", "options": "size"}, "properties": [{"id": "unit", "value": "bytes"}]},
               {"matcher": {"id": "byName", "options": "progress"}, "properties": [{"id": "unit", "value": "percentunit"}]}]))
P.append(panel(g, "timeseries", "Query errors per 10 min by user (ops.query_health)", f"""
SELECT toStartOfTenMinutes(event_time) AS t, user, count() AS errors FROM {QH}
WHERE $__timeFilter(event_time) AND exception_code != 0 GROUP BY t, user ORDER BY t""", TS, w=12, h=8, unit="short"))
P.append(panel(g, "timeseries", "Query p95 duration by user (ops.query_health)", f"""
SELECT toStartOfTenMinutes(event_time) AS t, user, quantile(0.95)(query_duration_ms) AS p95_ms FROM {QH}
WHERE $__timeFilter(event_time) AND type = 'QueryFinish' GROUP BY t, user ORDER BY t""", TS, w=12, h=8, unit="ms",
    fieldcfg={"custom": dict(LINE)}))
P.append(panel(g, "table", "Recent query errors (no query text)", f"""
SELECT event_time, user, toString(type) AS type, query_kind, exception_code, errorCodeToName(exception_code) AS error,
       query_duration_ms, databases, tables
FROM {QH} WHERE $__timeFilter(event_time) AND exception_code != 0 ORDER BY event_time DESC LIMIT 100""", TABLE, w=24, h=9))
ingest = dash("lake-ingest-health", "Lake – Ingest health", P, [], ["ops"],
              "Ingest throughput, lag, parts/merges, disk and query errors for the ClickHouse data lake.")

if __name__ == "__main__":
    for name, d in (("lake-siem.json", siem), ("lake-network.json", network), ("lake-ingest-health.json", ingest)):
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2, ensure_ascii=False)
        print("wrote", name, len(d["panels"]), "panels")
