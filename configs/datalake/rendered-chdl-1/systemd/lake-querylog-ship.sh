#!/usr/bin/env bash
# OP #1065 chdl-1: ship new system.query_log rows to syslog (rsyslog -> Graylog .202.12) as compact JSON, tag clickhouse-query-log.
# Credential: /etc/clickhouse-backup/audit-client.xml (audit_ship: SELECT on system.query_log only, HOST LOCAL).
# State: /var/lib/lake-querylog/last_ts (event_time_microseconds of the last shipped row). Query text truncated to 1000 chars.
set -euo pipefail
export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin
S=/var/lib/lake-querylog; install -d -m 700 "$S"; F="$S/last_ts"
exec 9>/run/lake-querylog.lock; flock -n 9 || exit 0
last=$(cat "$F" 2>/dev/null || date -u -d '-5 min' '+%Y-%m-%d %H:%M:%S.000000')
q="SELECT toString(event_time_microseconds) AS ts, user, toString(address) AS client, type, query_kind, databases, tables,
   exception_code, query_duration_ms, read_rows, written_rows, result_rows, query_id, substring(replaceRegexpAll(query, '\\s+', ' '), 1, 1000) AS query
 FROM system.query_log
 WHERE event_time_microseconds > toDateTime64('$last', 6, 'UTC') AND type != 'QueryStart'
   AND user NOT IN ('audit_ship')
 ORDER BY event_time_microseconds LIMIT 5000 FORMAT JSONEachRow"
out=$(clickhouse-client --config-file /etc/clickhouse-backup/audit-client.xml --query "$q")
n=0; newest=""
while IFS= read -r line; do
  [ -n "$line" ] || continue
  logger -t clickhouse-query-log -p local5.info -- "$line"
  newest=$(printf '%s' "$line" | sed -n 's/^{"ts":"\([^"]*\)".*/\1/p'); n=$((n+1))
done <<< "$out"
[ -n "$newest" ] && printf '%s' "$newest" > "$F"
[ "$n" -gt 0 ] && logger -t lake-querylog-ship "shipped $n query_log rows up to $newest" || true
