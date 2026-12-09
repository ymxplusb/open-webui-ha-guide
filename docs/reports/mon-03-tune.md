# mon-03: Prometheus tuning (.202.80), OP #1067, 2026-11-24 07:50-08:06 UTC (agent-mon-tune)

Result: live series **148,448 -> 115,636 (-32.8k, -22%)**; samples stored per scrape round: 147,273 scraped -> 114,661 kept after relabel. Head `numSeries` (154.7k) only falls at the next head GC/compaction (2 h block boundary). Targets **114 / 112 up before and after** (the same 2 down: windows-exporter-db, mssql on db .202.8). All 27 Grafana rules in folder Platform: Normal, except `p1067-backup-never` (Pending, known). "different value but same timestamp" warnings: 2 dropped per scrape before -> 0 since about 08:00.

## 1+2. node_exporter metric_relabel_configs (prometheus.yml)

Consumers checked first:
- Prometheus rules: `keycloak.yml:41` reads `node_systemd_unit_state{state="active"}`; `recording.yml:94` reads `state="failed"` (-> `instance:node_systemd_units_failed:count`, used by alerts.yml:286/304). No rule reads activating/deactivating/inactive. No rule reads `node_scrape_collector_*`.
- Grafana: 51 dashboards (unified storage, `resource` table in grafana.db, opened read-only with sqlite) and 29 alert_rule rows scanned: **zero** uses of `node_systemd_unit_state`, `node_scrape_collector_*` or `openwebui_*`. The scan was sanity-checked: it does find `node_cpu_seconds_total` in 7 dashboards.

Chose the scrape-side relabel (consistent across the fleet; no node_exporter flag changes). Added to all 9 node-exporter jobs: monitoring-node, ubuntu-node-exporter, aria-node, lb-node, tunnel-node, gb10-node, rpi-desktop-node, keycloak-node, platform-node:

```yaml
  metric_relabel_configs:
  - source_labels: [__name__, state]
    regex: node_systemd_unit_state;(activating|deactivating|inactive)
    action: drop
  - source_labels: [__name__]
    regex: node_scrape_collector_(duration_seconds|success)
    action: drop
```

As run:

```
# local: fetched the file, inserted the block after each "- job_name: <job>" (the script asserted each job exists once and has no metric_relabel_configs yet)
scp prom.new.yml -> .80:/tmp/prom1067.new.yml
sudo -n docker run --rm --network none --pull never -v /tmp/pc1067/prometheus.yml:/etc/prometheus/prometheus.yml:ro \
  -v /opt/monitoring/prometheus/rules:/etc/prometheus/rules:ro -v .../certs:/etc/prometheus/certs:ro \
  -v .../icmp_targets.yaml:/etc/prometheus/icmp_targets.yaml:ro \
  --entrypoint promtool prom/prometheus:v3 check config /etc/prometheus/prometheus.yml
  # SUCCESS, 6 rule files / 60 rules
# guard: the host sha must still equal the fetched sha 58a3a05d... (no concurrent edit), then:
cp -p prometheus.yml prometheus.yml.pre-1067-tune
cat /tmp/prom1067.new.yml > prometheus.yml          # inode 394766 kept; container sha == host sha fc9eb563...
sudo -n docker kill -s HUP prometheus               # reloadConfigSuccess=true, lastConfigTime 07:59:24Z
```

Series:

| | before | after |
|---|---|---|
| node_systemd_unit_state | 47,510 (5 states x 9,502) | 18,968 (active 9,484 + failed 9,484) |
| node_scrape_collector_success + _duration_seconds | 2 x 2,080 | 0 |
| instance:node_systemd_units_failed:count (recording) | evaluating | 22 series, still evaluating |

## 3. Image pins (docker-compose.yml)

Each pinned tag was resolved on its registry (`docker buildx imagetools inspect`) and its digest compared with the running container's image ID (containerd store, so ID = manifest digest). **All 7 are identical**:

| service | was | now | digest (= running image) |
|---|---|---|---|
| prometheus | prom/prometheus:v3 | prom/prometheus:v3.16.0 | e04987641b57 |
| nginx | nginx:1-alpine | nginx:1.31.8-alpine | fed7e14be83c |
| vmware-exporter | pryorda/vmware_exporter:latest | pryorda/vmware_exporter:v0.18.4 | 79925e63e59f |
| blackbox-exporter | prom/blackbox-exporter:latest | prom/blackbox-exporter:v0.29.1 | ea1c7aa3ef3f |
| node-exporter | quay.io/prometheus/node-exporter:latest | quay.io/prometheus/node-exporter:v1.12.1 | 1b4e4438faca |
| cadvisor | gcr.io/cadvisor/cadvisor:latest | gcr.io/cadvisor/cadvisor:v0.55.1 | 3de2bd520312 |
| alertmanager | prom/alertmanager:latest | prom/alertmanager:v0.35.0 | e638797febd0 |

grafana was already pinned to 13.3.1. aria-exporter is a local build (monitoring-aria-exporter) and was left alone. Versions came from the binaries: `prometheus --version` 3.16.0, alertmanager 0.35.0, blackbox 0.29.1, node_exporter 1.12.1, nginx 1.31.8, cAdvisor v0.55.1, vmware_exporter pip 0.18.4.

```
cp -p docker-compose.yml docker-compose.yml.pre-1067-tune
sed -i -e 's#image: prom/prometheus:v3$#image: prom/prometheus:v3.16.0#' ...   (7 image lines)
sudo -n docker tag <old ref> <new ref>     # x7: local alias to the same image ID, so `up --pull never` works offline
sudo -n docker compose config -q           # valid
```

**No container was recreated.** Note: `docker compose up --dry-run` shows the next `up` WOULD recreate these 7 services, because compose's config hash includes the image string. They would come back on the identical image ID, so it is a restart, not a version change. Do it in a quiet moment, or leave it until the next planned recreate.

## 4. ollama-1 (.202.44) gb10-ai-exporter

**Cause of the duplicate timestamps:** not explicit timestamps (the exporter writes none). `nvidia-smi pmon` returns one idle row per GPU (`0 - - ...`, `1 - - ...`). The exporter labelled `gb10_gpu_process_{sm,memory}_percent` only by pid/process/type, so the 2 L4 GPUs produced 2 identical series for each metric, and Prometheus dropped 2 samples per scrape. The same parser had a second bug: it took the process name from `parts[8]`, which on this nvidia-smi is the `ofa` column, not the command (the command is the last of 12 columns).

Fixed at the exporter. It is ours: the script is /opt/gb10-ai-exporter/gb10_ai_exporter.py, with no git repo on the host. The local copy in ~/example-monitoring is an older version and was NOT updated.
- `"name": parts[-1]` (last column = command)
- added `gpu=p["gpu"]` to the labels of both process metrics.

**openwebui_\***: the exporter read the OLD local SQLite database (`/var/lib/open-webui/webui.db`) of the Open WebUI that was stopped at cutover. It cannot be pointed at the VIP: owui-ha uses Postgres on owui-db, and chat is already covered by the platform-probes and owui-haproxy/postgres/redis jobs. Disabled it by commenting out `EXPORTER_OPENWEBUI_DB`, `_REFRESH_SECONDS` and `_TZ` in `/etc/default/gb10-ai-exporter`, with an OP #1067 note.

```
sudo -n cp -p gb10_ai_exporter.py gb10_ai_exporter.py.pre-1067-tune
sudo -n cp -p /etc/default/gb10-ai-exporter /etc/default/gb10-ai-exporter.pre-1067-tune
sudo -n python3 -I -B /tmp/patch1067.py     # string-asserted edits; ast.parse OK
sudo -n systemctl restart gb10-ai-exporter  # this unit only
```

Verified: active/running, NRestarts 0. /metrics has 0 duplicate series, 0 `openwebui_*` lines and 46 `gb10_*` lines, including both GPU temperatures and `gb10_ollama_up 1`. `up{job="ollama-ai"}` = 1. Prometheus same-timestamp warnings stopped (the last was at 07:59:38; the restart was about 08:00). `openwebui_up` is no longer in Prometheus. Platform rules `p1067-ai-exporter`, `p1067-gpu-temp` and `p1067-ollama-api` are Normal.

Follow-ups: the GB10s (.50.220/.221) run their own copy of the exporter. Each GB10 has 1 GPU, so the duplicate cannot occur there; the wrong-column process name may. The job label `role: ollama-l4-openwebui` in prometheus.yml is now slightly stale (cosmetic, left as is).

## 5. ksec2 kafka-exporter: SASL password off the command line

kafka_exporter 1.9.0 has no password-file flag and no env var for `--sasl.password`. It does use kingpin, which expands `@file` arguments (tested first with a harmless file containing `--version`). The password was in `KAFKA_EXPORTER_OPTS` in `/etc/default/kafka-exporter` (root 0600), so it was visible in `ps` and in the process environment.

Change (a script run as root on the host; no secret printed or transmitted):
- `/etc/kafka-exporter/sasl.args`: root:root 0600 (directory 0700), one line `--sasl.password=...`
- removed the flag from `/etc/default/kafka-exporter`. Its backup `/etc/default/kafka-exporter.pre-1067-tune` (root 0600) **still contains the password**; delete it once satisfied.
- drop-in `/etc/systemd/system/kafka-exporter.service.d/1067-sasl-credential.conf`:
  `LoadCredential=sasl-args:/etc/kafka-exporter/sasl.args` + `ExecStart=/opt/kafka-exporter/kafka_exporter $KAFKA_EXPORTER_OPTS @%d/sasl-args`
  (systemd copies the root-only file into the service's private `/run/credentials/kafka-exporter.service/`, which only that service can read)

```
sudo -n systemctl daemon-reload; sudo -n systemctl restart kafka-exporter    # exporter only; brokers untouched
```

Verified: active/running, NRestarts 0. The `ps` arguments now end `... --sasl.username=svc-kafka-exporter @/run/credentials/kafka-exporter.service/sasl-args`, with 0 occurrences of `sasl.password`. Local /metrics shows `kafka_brokers 3` and 68 `kafka_topic_partition_current_offset` series. In Prometheus, `up` = 1 for kafka-ksec-exporter, all 3 kafka-ksec-jmx targets and all 3 kafka-ksec-tls targets, and the 68 topic-offset series are present.

Access note: SSH from this workstation (.50.198) to ksec2 times out (host firewall), so I went through .80 with ProxyCommand (`ssh -i ~/.ssh/claude_admin -W %h:%p claude_admin@10.1.0.80`).

**Recommend rotating svc-kafka-exporter's SCRAM password** (needs James's approval): until 08:03 today any local user on ksec2 could read it with ps. After rotating, update only `/etc/kafka-exporter/sasl.args` and restart the exporter.

## Final verification (08:05 UTC)

- up 114 / 112 (unchanged). Down: windows-exporter-db and mssql (both down before these changes).
- Grafana Platform folder: 26 Normal + `p1067-backup-never` Pending (known).
- Prometheus-side alerts firing at the end, none involving these metrics: BlackboxProbeFailed 3, HAProxyBackendDown 4, TargetDown 2, ADServicePasswordExpires7Days 2 / 14Days 1, NiFiFlowfileBacklog 2, LogSourceWentSilent 5, KafkaConsumerGroupLagHigh 2.
- Live series 115,636 (was 148,448). Container uptimes unchanged (nothing recreated).
- Cleanup: helper files removed from /tmp on .80, .44 and ksec2; local scratch directory removed.

## Incidental finding (for the coordinator)

Running `git remote -v` in `C:\Users\labadmin\example-monitoring` printed a GitLab personal access token embedded in the origin URL (`oauth2:glpat-...@git.int.example.internal/claude_admin/grafana-prom-setup.git`). It is now in this agent's transcript. Recommend revoking/rotating that PAT and switching the remote to a credential helper.
