# DL-16: Grafana access to the ClickHouse lake (OP #1065)

Seat: agent-grafana. Coordinator: labadmin-7e. Date: 2026-11-24.
Target: DevNet Grafana 13.3.1 on monitoring `10.1.0.80` (`/opt/monitoring`, compose project `monitoring`, service `grafana`).
Lake: ClickHouse 26.8 on chdl-1. The plugin connects to `lake.int.example.internal` (10.1.0.170), native TLS on port 9440. The certificate is issued by int-EXAMPLE-CA, and its SAN covers chdl-1, lake.int and lake.example.com.
Labels: **[V]** verified by running it. **[G]** guess or not verified.

## Result

| Item | State |
|---|---|
| Plugin `grafana-clickhouse-datasource` | 4.23.4 installed and registered [V] |
| Datasource "ClickHouse Lake" (uid `clickhouse-lake`) | Health check: "Data source is working" [V] |
| Folder "Data Lake" (uid `data-lake`) | Created [V] |
| Dashboards | `/d/lake-siem`, `/d/lake-network`, `/d/lake-ingest-health` [V] |
| Panel queries | 26 panel queries and 2 variable queries run with no SQL error, with variables set to All and to specific values (56 runs, 0 failures) [V] |
| Visual render | **Not verified.** The image renderer is not installed (render API returns HTTP 500), so a human must open each dashboard once [G] |

URLs:
- https://graph.int.example.internal/d/lake-siem
- https://graph.int.example.internal/d/lake-network
- https://graph.int.example.internal/d/lake-ingest-health
- Folder: https://graph.int.example.internal/dashboards/f/data-lake/

Data at build time [V]: the siem, net and metrics tables return 0 visible rows. The parts hold a few rows, but they read as deleted (test rows removed). As a result:
- Every chart shows "No data".
- Count stats show 0.
- Ingest health is populated: disks, parts, lag table and the query_health panels.

## 1. Plugin install

Grafana stores plugins in the `graf-data` volume at `/var/lib/grafana/plugins`. Infinity was installed the same way, and `GF_INSTALL_PLUGINS` is empty. Because the plugin lives in the volume, a plain restart is enough and the compose file is unchanged.

Version choice: 4.23.4 was published 2026-10-30. 4.23.5 was published 2026-11-10, exactly 14 days before this build, so it was skipped to keep a clear margin. Grafana dependency is `>=11.6.0`.

```bash
# version ages (from any workstation)
curl -s -A generic-client https://grafana.com/api/plugins/grafana-clickhouse-datasource/versions | jq -r '.items[:6][] | "\(.version) \(.createdAt)"'

ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.80
df -h /                       # 1.7 GB free (97% used) before install; plugin is 42 MB
sudo docker exec grafana grafana cli plugins install grafana-clickhouse-datasource 4.23.4
sudo docker restart grafana   # restart only, NOT a recreate
sudo docker exec grafana wget -qO- http://localhost:3000/api/health
sudo docker logs --since 2m grafana 2>&1 | grep 'pluginId=grafana-clickhouse-datasource'
```

Downtime [V]: Grafana was unavailable from 07:13:43 to 07:13:57 UTC on 2026-11-24 (about 14 s). Only the grafana container was restarted.

Note: the monitoring host root filesystem is 97% used (about 1.7 GB free). This needs a separate ticket.

## 2. Datasource

### Protocol: native TLS 9440, not HTTPS 8443

- 9440 is the plugin's default protocol, it is compressed, and it is the best-tested path in the plugin.
- ufw on chdl-1 already allows .80, and the TLS handshake with hostname verification against int-EXAMPLE-CA passed on both ports [V].
- Either port works. 8443 stays the fallback: set `protocol: http` and `port: 8443`, and nothing else changes.
- This differs from the earlier design template `access/grafana-datasource.yaml.tmpl` (8443 / `svc_lake_grafana`). That template is superseded by `configs/datalake/grafana/datasource-clickhouse-lake.yaml.tmpl`.

### TLS

- `secure: true`, `tlsSkipVerify: false`, `tlsAuthWithCACert: true`.
- `tlsCACert` holds the int-EXAMPLE-CA certificate only, taken from the bundle already mounted in the container (`/opt/monitoring/grafana/oidc-ca-bundle.crt`, which is `/etc/grafana/oidc-ca-bundle.crt` inside the container).
- int-EXAMPLE-CA sha256 fingerprint: `8A:8C:AC:AA:DB:84:28:9A:95:A0:46:F4:8B:18:B5:6D:18:AC:C9:FC:57:17:AD:1C:53:A5:34:43:C5:1E:67:E9`. It expires 2030-10-21.

```bash
# CA check (from .80)
echo | openssl s_client -connect lake.int.example.internal:9440 -servername lake.int.example.internal \
  -verify_hostname lake.int.example.internal -CAfile /opt/monitoring/grafana/oidc-ca-bundle.crt 2>/dev/null | grep 'Verify return'
# extract only the int-EXAMPLE-CA cert from the bundle -> int-EXAMPLE-CA.pem (public cert, not a secret)
```

### Credentials

- The grafana_ro password comes from Vault `creds/apps/clickhouse/chdl-1`, field `grafana_ro` (KV v2).
- The Grafana API call used the local admin from Vault `creds/apps/grafana/devnet` (`admin_user` / `admin_password`). The Grafana MCP service account cannot set secrets.
- Both values were read inside a script and sent straight to the API. No secret was printed or written to a file.

API call as run, with secrets shown as placeholders:

```http
POST https://graph.int.example.internal/api/datasources
Authorization: Basic <grafana admin_user:admin_password from Vault creds/apps/grafana/devnet>
Content-Type: application/json

{"name":"ClickHouse Lake","uid":"clickhouse-lake","type":"grafana-clickhouse-datasource","access":"proxy",
 "jsonData":{"host":"lake.int.example.internal","port":9440,"protocol":"native","secure":true,
   "username":"grafana_ro","defaultDatabase":"siem","tlsSkipVerify":false,"tlsAuthWithCACert":true,"tlsAuth":false,
   "dialTimeout":"10","queryTimeout":"25"},
 "secureJsonData":{"password":"<Vault creds/apps/clickhouse/chdl-1 grafana_ro>","tlsCACert":"<int-EXAMPLE-CA PEM>"}}
```

- To update, send `PUT /api/datasources/uid/clickhouse-lake` with the same body.
- Health check: `GET /api/datasources/uid/clickhouse-lake/health`, expected result `{"message":"Data source is working","status":"OK"}` [V].

### Two pitfalls found and fixed

1. **readonly=1 breaks every query.** The plugin always sends `max_execution_time`, even when `queryTimeout` is unset. Under profile `grafana_limits` with `readonly=1`, every query failed with `code 164: Cannot modify 'max_execution_time' setting in readonly mode`. The health check still passed, because it does not send that setting.
   - Fix, applied by the ClickHouse seat: `grafana_limits` now has `readonly = 2`, `max_execution_time = 30 MAX 30`, and `max_memory_usage = 2 GiB CONST`. INSERT and DDL were proven to still be denied.
   - After a ClickHouse profile change, re-save the datasource (the PUT above). The plugin keeps pooled sessions that still carry the old profile.
2. **The default query timeout is too high.** With `queryTimeout` unset, the plugin sends 60 s, which breaks the cap: `code 452: Setting max_execution_time shouldn't be greater than 30`. Fix: set `queryTimeout: "25"`.

### Grants grafana_ro depends on (applied by the ClickHouse seat)

- SELECT on the `siem.*`, `net.*` and `metrics.*` tables.
- SELECT on `system.parts`, `system.merges` and `system.disks`.
- SELECT on `ops.query_health`. This is a view over `system.query_log` without query text. Raw `system.query_log` is deliberately **not** granted.
- The user is host-restricted to 10.1.0.80.

## 3. Folder and dashboards

```http
POST /api/folders            {"uid":"data-lake","title":"Data Lake"}
POST /api/dashboards/db      {"dashboard": <lake-*.json>, "folderUid":"data-lake", "overwrite":true}
```

Files are in `configs/datalake/grafana/`:
- `build_lake_dashboards.py`: the generator. It contains no secrets and references the datasource by uid only.
- `lake-siem.json`, `lake-network.json`, `lake-ingest-health.json`: exported live from Grafana after import, with `id` removed and `version` set to 0. Import them as shown above.
- `datasource-clickhouse-lake.yaml.tmpl`: the provisioning equivalent, with placeholders.

Git Bash note: set `MSYS_NO_PATHCONV=1`, or `/api/...` arguments get rewritten to `C:/Program Files/Git/api/...`.

### Dashboard contents

Every panel sets `pluginVersion`, and every target sets `pluginVersion` 4.23.4. Targets use Format 0 for time series and 1 for table.

**Lake – SIEM** (`siem.ocsf_events` Distributed, rollup `siem.alerts_rule_hour`)
- Variables:
  - `source`: query on the rollup, multi-select, All = `'__all__'` sentinel.
  - `severity`: OCSF severity_id 0-6, multi-select, All = `0,1,2,3,4,5,6`.
  - `bucket`: 10 minutes, 1 hour (default) or 1 day.
- Stat panels: events, High+ events, distinct agents, distinct rules.
- Events per bucket by OCSF severity.
- Wazuh alerts per bucket by `raw.rule.level`.
- Events per hour by source (rollup; not filtered by severity, because the rollup has no severity column).
- Top rules (rollup counts, joined to the raw description and max level).
- Top agents (`actor` = Wazuh agent.name).
- Latest high-severity events: OCSF severity >= High, or Wazuh level >= 10.

**Lake – Network** (rollups `net.host_bytes_hour`, `metrics.unpoller_hour`; raw `net.flows`, `metrics.unpoller_samples`)
- Variable: `site`.
- NetFlow bytes and packets per hour (rollup).
- Top source talkers (rollup).
- Top destinations and top conversations (raw `net.flows`, because the rollups have no dst column).
- UniFi client total rx/tx rate: hourly average per client, summed.
- Top clients: pseudonymised `c-…` ids.
- Device CPU: 5-minute samples, `percentunit`.

**Lake – Ingest health**
- Rows per table per 10 min:
  - `ocsf_events` is bucketed by `ingested_at`.
  - flows and unpoller have no ingest column, so they are bucketed by event time.
- Newest event and lag per table, fixed 24 h window, colour thresholds at 15 and 60 min.
- Disks (used ratio gauge).
- Active parts per table (orange at 300 parts, red at 1000).
- Merges in progress.
- From `ops.query_health`: query errors per 10 min by user, p95 query duration by user, and a recent-errors table with no query text.

### No-data behaviour
- When all lake tables are empty, every query returns 0 rows or a 0 count with no error [V].
- Variables with no values fall back to the All sentinel, so the SQL stays valid [V].

## 4. Verification as run

- A script read each dashboard back from Grafana (`GET /api/dashboards/uid/<uid>`).
- It substituted the variables in two sets:
  - all: `'__all__'`, `0..6`, `1 HOUR`
  - specific: `'wazuh_alerts'` / `'home'`, `3,4,5`, `10 MINUTE`
- It posted each panel query and each variable query to `POST /api/ds/query` with range now-7d to now.
- Result: 56 of 56 runs OK, 0 SQL errors [V].
- Not done: a visual render check. Earlier API-built Grafana 13 panels have shown "No data" on load even when the query worked. Ask James to open the three dashboards once, especially the bargauge and table panels with cell-option overrides.

## 5. Follow-ups
- [G] Human render check of the 3 dashboards (no image renderer on .80).
- Monitoring host `/` is at 97%. Free space before the next plugin or image pull.
- When the NiFi Kafka-to-ClickHouse branches start, re-check that the Wazuh field mapping matches the panels: `actor` = agent.name, `raw.rule.level`, `raw.rule.description`, `severity_id` mapping, and `source` = `wazuh_alerts`.
- Plugin 4.23.5 or later can be taken after normal cooling. Update with `grafana cli plugins update` and restart only the container.

Scratch cleanup: the private scratch dir `scratch/agent-grafana` was removed. Nothing was left on remote hosts.
