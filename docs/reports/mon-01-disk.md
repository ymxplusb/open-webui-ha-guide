# mon-01: monitoring host .202.80 disk cleanup + expand (OP #1067)

Host: `grafana` 10.1.0.80, Ubuntu 24.04.5, VM `Grafana-Prom` (/example/vm/Administration, host .176.25), disk on vsanDatastore.
Date: 2026-11-24. Agent of coordinator labadmin-7e. prometheus.yml and alert rules were NOT touched. No container restarts, no reboot.

## Result

| | Before | After cleanup | After expand |
|---|---|---|---|
| VM disk (vCenter) | 50 GB | 50 GB | **100 GB** |
| / size | 48 GB | 48 GB | 97 GB |
| / used | 44.7 GB (97%) | 37.3 GB (81%) | 37 GB (**40%**) |
| / free | 1.7 GB | 9.0 GB | **57 GB** |
| inodes | 11% | - | 5% |
| up targets (count / up / down) | 95 / 92 / 3 | - | 95 / 92 / 3 (same 3) |

Down both before and after (already down, not caused by this work): `claude-queue` codex.int (the orchestrator was retired 09-28, so this scrape job is stale), `windows-exporter-db` db.int, `mssql` db.int.

Health after: Prometheus `/-/healthy` = Healthy, `/-/ready` = Ready; Grafana `/api/health` database ok, v13.3.1; all 11 containers up.

## 1. Measurements (read-only)

- Layout: sda 50G -> sda1 1M, sda2 1.8G /boot, **sda3 48.2G last partition** -> PV -> VG `ubuntu-vg` (0 free) -> single LV `ubuntu-lv` = `/`. /var/lib/docker is on `/`. A standard layout, so it was safe to proceed.
- `du -x /`: /var 40G = /var/lib/containerd 18G (image layers, containerd snapshotter) + /var/lib/docker 21G (volumes 18G, containers 3.0G) + /var/log 525M (journal 485M); /usr 3.4G; /root 751M; /opt 528M (/opt/monitoring 8.8M).
- `docker system df`: images 37 (11 active) 18.8 GB, 14.4 GB reclaimable; volumes 18.4 GB; build cache 423 MB.
- Volumes: `monitoring_prom-data` 17.44 GB, `monitoring_graf-data` 739 MB, `monitoring_am-data` 2 kB, plus 6 anonymous orphan volumes (LINKS 0) of about 250 MB in total (left alone).
- **Container json logs: about 3.0 GB, with no rotation configured** (`/etc/docker/daemon.json` is absent and there is no log-opts): nginx 1.56 GB, vmware-exporter 843 MB, microcloud-telegraf 399 MB, blackbox-exporter 292 MB, aria-exporter 29 MB.
- vCenter: VM `Grafana-Prom`, 1 disk `disk-1000-0` 52,428,800 KB on `[vsanDatastore]`; **no snapshots** (the `snapshot.tree` output was empty); vsanDatastore 26,185 GB capacity, 15,601 GB free.

### Prometheus TSDB + growth

- Args: `--storage.tsdb.retention.time=30d`, no size retention, path `/prometheus` = volume `monitoring_prom-data`.
- 19 blocks, oldest 10-25 (so the 30-day window is full), WAL 137 MB.
- Block sizes (each 54 h block, level 4): late Oct about 750-800 MB; mid-Nov 1.2-1.4 GB; latest two **1.68-1.70 GB**. The 18 h blocks are about 568 MB.
- The sample count per 54 h block rose only about 25% (682M -> 876M samples), while the size more than doubled, so bytes per sample went up (series churn or high-cardinality labels; series per block 120k -> 135-150k).
- **Current on-disk growth: about 0.75 GB/day.** At 30d retention the steady state is about **23 GB** (17.4 GB today, because the older, smaller October blocks have not yet aged out), plus about 1.7 GB of compaction headroom. The scrape jobs being added in parallel will push this higher.
- Note: Prometheus does not scrape itself (the `prometheus_tsdb_*` metrics returned empty), so the growth rate comes from block meta.json files, not metrics.

## 2. Cleanup (as run)

```
sudo -n journalctl --vacuum-size=200M          # journal 485M -> 193M
sudo -n apt-get clean
sudo -n docker image prune -f                  # dangling only: 14 images, reclaimed 7.307 GB
sudo -n docker builder prune -f                # 132.6 kB
sudo -n find /var/log -type f -name "*.gz" -mtime +14 -print -delete   # 59 files, ~2 MB
```
Not touched: volumes, TSDB blocks, retention, images used by containers, wtmp/btmp, container logs.

## 3. Expand (as run)

Size chosen: **100 GB**. Used space was 44.7 GB before cleanup, so 2x is about 90 GB, rounded up to 100 GB to cover the TSDB rising to about 23 GB, the unrotated container logs and the new scrape jobs. vSAN has 15.6 TB free.

```
# workstation (govc, creds from ~/.govc-credentials; MSYS_NO_PATHCONV=1 under Git Bash)
govc vm.disk.change -vm.ip 10.1.0.80 -disk.name disk-1000-0 -size 100G   # -> 104,857,600 KB
# host, online
echo 1 | sudo -n tee /sys/class/block/sda/device/rescan    # sda 100G
sudo -n growpart /dev/sda 3                                # 48.2G -> 98.2G
sudo -n pvresize /dev/sda3
sudo -n lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv  # 48.22 -> 98.22 GiB, online resize2fs
```

## 4. For the coordinator to decide (not done)

1. **Docker log rotation (recommended, the root cause of the 3 GB):** add `/etc/docker/daemon.json` with `{"log-driver":"json-file","log-opts":{"max-size":"50m","max-file":"3"}}`. This only applies to containers when they are recreated (`docker compose up -d --force-recreate`), which is a restart. You could instead set `logging:` per service in compose. nginx alone is 1.56 GB.
2. **Unused tagged images, about 6.9 GB** (`docker image prune -a` or a targeted `docker rmi`): grafana 13.3.0 (2.01 GB) and 13.2.4 (1.94 GB), bitnamilegacy/kafka:3.8.1 (1.06 GB), postgres:16 (642 MB), bitnami/jmx-exporter (375 MB), prom/prometheus:latest (372 MB) and v3.13.3 (362 MB), sscaling/jmx-prometheus-exporter (191 MB), python:3.12-slim (179 MB), cadvisor v0.49.1 (115 MB), nginx 1.29/1.27-alpine (168 MB). You might keep grafana 13.3.0 and prometheus v3.13.3 as rollback images. (`monitoring-aria-exporter:latest` IS in use by aria-exporter, so do not remove it.)
3. **Retention:** 30d at about 0.75 GB/day is about 23 GB, which fits comfortably in the 57 GB free. To cap it, add `--storage.tsdb.retention.size=40GB` as a safety net (this needs a Prometheus recreate).
4. 6 orphan anonymous volumes (about 250 MB, LINKS 0).
5. Stale scrape job `claude-queue` (codex .202.75; the orchestrator was retired) is always down. The other agent editing prometheus.yml could remove it.
6. Investigate why bytes per sample doubled since late October (a cardinality check, e.g. `topk(10, count by (__name__)({__name__=~".+"}))` or `promtool tsdb analyze`).

---

# Follow-ups (James approved all 5, #1067), 2026-11-24 07:35-07:50 UTC

Result: root is now **29 GB used / 64 GB free (32%)**. All 10 compose-managed containers plus microcloud-telegraf have rotated logs. Prometheus has `retention.size=40GiB` + `retention.time=30d`. Every target that was up in the baseline stayed up through every recreate. Prometheus /-/healthy OK; Grafana /api/health database ok (13.3.1).

## (1) Docker log rotation

- `/etc/docker/daemon.json` did not exist before. Wrote `{"log-driver":"json-file","log-opts":{"max-size":"50m","max-file":"3"}}`. Validated with `python3 -m json.tool` and `dockerd --validate --config-file` ("configuration OK"). dockerd was **not** restarted.
- **Why compose was edited too:** dockerd does not reload `log-opts` on SIGHUP, so without a dockerd restart, recreated containers would still get the old default (no rotation). The rotation was therefore also set per service in compose. daemon.json covers every container created after the next dockerd restart or reboot.
  - `/opt/monitoring/docker-compose.yml`: added the anchor `x-logging: &default-logging` (json-file, 50m, 3) and `logging: *default-logging` on all 9 services.
  - `/opt/monitoring/microcloud-telegraf/compose.json` (a separate compose project, `-p microcloud-telegraf`): added the same `logging` block.
- Backups: `docker-compose.yml.bak-op1067-logrot-20261124T073518Z`, `microcloud-telegraf/compose.json.bak-op1067-20261124T073518Z`.
- Pre-checks: compose config-hash matched the running containers for all 10 services (no drift), so a recreate applied only my change. The rendered-config diff (`docker compose config` before vs after, changed lines only) showed only the `logging` blocks and the retention flag.
- Recreated one at a time: `docker compose up -d --force-recreate --no-deps --pull never <svc>` (`--pull never` means the same local image, no tag drift). Prometheus was last, with `-t 120` for a clean TSDB shutdown. A target check followed each recreate, plus delayed checks more than 60s later because the longest scrape interval is 60s.
- **Not covered: `adavatar`.** It is a standalone `docker run` container with no compose file, and its log is 4.8 MB. It keeps `LogConfig {}` until it is recreated with its original run arguments, which are unknown. Low risk.

| container | downtime (stop -> ready) | ready check |
|---|---|---|
| node-exporter | 1.1 s | running |
| cadvisor | 31.4 s | until healthcheck = healthy (it serves sooner) |
| blackbox-exporter | 1.0 s | running |
| vmware-exporter | 1.4 s | running |
| aria-exporter | 11.5 s | running (about 10 s is the SIGTERM grace: the python exporter ignores SIGTERM) |
| alertmanager | 1.0 s | running |
| microcloud-telegraf | 0.6 s | running |
| grafana | 11.9 s | /api/health via nginx = database ok |
| nginx | 1.2 s | /api/health via nginx |
| prometheus | 8.5 s | /-/ready (clean shutdown + WAL replay) |

Total container downtime was about 69 s, one container at a time. The monitoring UI was unavailable about 13 s (Grafana + nginx) and Prometheus about 8.5 s (one or two missed scrapes per target, no data loss beyond that gap).

Targets: baseline 95 / 92 up. After each recreate, every baseline-up target was up and the same 3 were down (claude-queue, windows-exporter-db, mssql). The final count is 115 / 112 up. The **+20 targets are the other agent's new jobs** (owui-*, platform-node, platform-probes, chdl-clickhouse, wazuh-vector, ksec1-3), all up.

## (2) Prometheus retention.size

- `- '--storage.tsdb.retention.size=40GB'` was added after `retention.time=30d` in the compose command (it went in the same edit and backup as above). The flags API now shows `retention.size=40GiB`, `retention.time=30d`.
- **prometheus.yml was not touched.** Before the recreate, I ran `promtool check config` on the current on-disk file from a throwaway `prom/prometheus:v3` container (`--network none`, `--pull never`, dir mounted read-only): valid, 6 rule files, 60 rules. The host file sha matched the file the running container saw, and lastConfigTime (06:49:15) was after the file's mtime (06:47:49), so the recreate loaded no unapplied edits.
- Observed: the other agent edited prometheus.yml at 07:41:20 (their backup `prometheus.yml.pre-1067-20261124T074117Z`) and reloaded at 07:41:21, about 40 s after my Prometheus came up (07:40:43). That is when their new jobs appeared; it is unrelated to the recreate.

## (3) Unused tagged images

The plan matched image IDs against all 11 containers (running and stopped). Removed with `docker rmi <ref>` (no `-f`):
python:3.12-slim, postgres:16, grafana/grafana:13.2.4, prom/prometheus:latest, bitnami/jmx-exporter:latest, nginx:1.29-alpine, nginx:1.27-alpine, bitnamilegacy/kafka:3.8.1-debian-12-r0, gcr.io/cadvisor/cadvisor:v0.49.1, sscaling/jmx-prometheus-exporter:latest (10 images, about 4.7 GB).
Kept as rollback images: grafana/grafana:13.3.0 and prom/prometheus:v3.13.3 (2.36 GB, which is now the only "reclaimable" space). Note: python:3.12-slim may be the aria_exporter build base, so a rebuild will pull it again.

## (4) Orphan volumes

All 6 had zero references (`docker ps -a --filter volume=` and mount scan of every container). Each was an anonymous postgres data dir (base/, global/, pg_commit_ts/) created 2026-10-26 04:07-04:47 UTC by throwaway `postgres:16` runs, about 39-45 MB each. Removed with `docker volume rm` (no -f): 0bb8e6bfb9b0, 01e112f7265b, 175799cc6285, a4ca61680476, c177845df844, e028e68d7a2e. Remaining volumes: monitoring_prom-data, monitoring_graf-data, monitoring_am-data.

## (5) Cardinality

Head: 150,736 series, 21,681 label pairs (148k series at the final check).

Top 20 metric names by series (`/api/v1/status/tsdb?limit=20`):

| metric | series |
|---|---|
| node_systemd_unit_state | **46,120** |
| windows_service_state | 3,374 |
| windows_service_start_mode | 2,410 |
| unpoller_dpi_application_present | 2,127 |
| node_scrape_collector_success | 1,988 |
| node_scrape_collector_duration_seconds | 1,988 |
| node_cpu_seconds_total | 1,768 |
| vmware_host_sensor_state | 1,337 |
| unpoller_client_dpi_receive_packets | 1,320 |
| unpoller_client_dpi_transmit_bytes | 1,320 |
| unpoller_client_dpi_receive_bytes | 1,320 |
| unpoller_client_dpi_transmit_packets | 1,320 |
| tak_device_callsign_info | 1,093 |
| tak_device_position_lat | 1,092 |
| tak_device_position_lon | 1,092 |
| node_systemd_socket_accepted_connections_total | 1,063 |
| node_systemd_socket_refused_connections_total | 1,063 |
| node_systemd_socket_current_connections | 1,063 |
| node_systemd_timer_last_trigger_seconds | 879 |
| nifi_amount_items_input | 807 |

Top jobs by head series: ubuntu-node-exporter 43,386; unifipoller 19,456; rpi-desktop-node 14,743; gb10-node 5,849; platform-node 5,683 (rising: 8,968 samples/scrape by the final check as the ksec hosts were added); nific1 4,564; nific2 4,327; docker-cadvisor 4,237; vmware-vcenter 4,215; windows-exporter-bunker 3,691; windows-exporter 3,676; haproxy 3,438; tak-server 3,398; chdl-clickhouse 3,370; tunnel-node 3,242; lb-node 3,231; kafka 2,346; kafka-ksec-jmx 2,064.

Label pairs: `os=ubuntu` 63k, `type=oneshot` 23k, `state=` five values of about 9.27k each (= node_systemd_unit_state, which exports 5 series per unit).

### Why bytes per sample doubled

Block anatomy, from meta.json and on-disk size (each block covers 54 h):

| block (start) | series | samples | chunks | index MB | chunks MB | B/sample | B/chunk |
|---|---|---|---|---|---|---|---|
| 10-25 (01M6076P) | 120k | 739M | 6.18M | 57 | 738 | 1.00 | 119 |
| 11-04 (01M6QKN3) | 124k | 762M | 6.32M | 59 | 691 | 0.91 | 109 |
| 11-08 (01M736EB) | 136k | 787M | 6.59M | 65 | 1,327 | 1.69 | 201 |
| 11-17 (01M7TC0W) | 144k | 874M | 7.32M | 72 | 1,625 | 1.86 | 222 |
| 11-19 (01M805DE) | 136k | 876M | 7.34M | 71 | 1,612 | 1.84 | 220 |

- **This is not cardinality or churn.** The index grew only 57 -> 71 MB and series +13%. Samples per chunk stayed about 120, and the sample count rose only +18%.
- **The growth is in chunk encoding:** each chunk now holds about 2x the bytes for the same number of samples. It started abruptly in the block beginning about 11-08 (0.91 -> 1.69 B/sample) and has stayed there since. Gorilla/XOR compression costs bytes when values or timestamps vary unpredictably from scrape to scrape. Constant or regularly incrementing series cost about 0.1-1 B/sample; noisy floats cost 2-8 B.
- **Coincident changes** (hypotheses, not proven):
  1. **Prometheus binary change.** It now runs 3.16.0 (build 2026-11-05) from the floating `prom/prometheus:v3` tag. The image was created 11-05, so it was pulled and recreated around the 11-08 /mp run. Before that it was pinned to v3.13.3 (the compose had `v3` since 10-12, but the image then present was older). Its logs show a new append path (`scrape_append_v2.go`) and repeated "different value but same timestamp" warnings for `ollama-ai` (10.1.0.44:9835, 2 samples dropped every scrape). That exporter supplies its own timestamps, and explicit or jittery timestamps defeat delta-of-delta timestamp compression.
  2. **New noisy series.** Around 11-08 the Salt baseline rollout added node_exporter to more hosts: ubuntu-node-exporter samples per scrape went 26k (11-05) -> 33k (11-13) -> 43k (now). NiFi metrics roughly doubled (nific1 1.9k -> 3.0k -> 4.5k, high-entropy byte and flowfile counters). But the total sample count rose only 18%, so the new series alone can't explain a 2x jump unless they are much noisier than the series they replaced.
- **To confirm:** run `promtool tsdb analyze` on one block from before and one from after 11-08 (from a read-only throwaway container), or temporarily pin `prom/prometheus:v3.13.3` (the rollback image is kept) for 24 h and compare the 2 h head blocks. One cheap thing to check first is whether scrape-timestamp alignment changed in 3.16 (`--scrape.timestamp-tolerance`).

### Recommendations (scrape configs NOT changed)

1. **node_systemd_unit_state (46k series, 31% of the head):** on node_exporter use `--collector.systemd.unit-include` (or `unit-exclude='.+\.(mount|device|scope|slice)'`), or in Prometheus add a `metric_relabel_configs` that keeps only `state=~"active|failed"`. That drops 3 of the 5 states, about 27k series. Also consider dropping `node_systemd_socket_*` / `node_systemd_timer_*` if no dashboard uses them (about 4k).
2. **node_scrape_collector_{success,duration_seconds}** (about 4k): drop via metric_relabel unless alerts use them.
3. **unpoller DPI** (about 7.4k: `unpoller_dpi_application_present` + `unpoller_client_dpi_*`): if no dashboard uses DPI, set `dpi = false` in unpoller.
4. **Pin Prometheus to an exact version** (e.g. `prom/prometheus:v3.16.0`) instead of the floating `v3`, so a recreate can never silently change the binary. Then run the confirmation test above.
5. **ollama-ai exporter (.202.44:9835)** emits duplicate timestamps; fix the exporter or set `honor_timestamps: false` on that job.
6. **Remove the claude-queue job** (orchestrator retired, always down). This is for the agent editing prometheus.yml.

At about 0.75 GB/day the 40 GB size cap will not trigger (30d is about 23 GB). The cap only bites if the series added today (+20 targets) or a further compression regression roughly double the ingest rate.
