# Part "Operations after the cutover", sections 60-67. OP #1074 (guide completion), coordinator labadmin-7e, seat agent-s42.
# Exec'd by gen3.py like s22_datalake.py (section/step/p/w/table/code already in scope). The integrator wires and numbers it.
# Sources: out/mon-01-disk.md, mon-02-coverage.md, mon-03-tune.md, mon-04-rotation.md, mon-05-secrets-hygiene.md,
# out/p3-ops-decisions.md, out/p5-cutover.md, out/dl-15-lake-publish.md, OP #1071 / #1073, plus read-only inspection on
# 2026-11-24 08:55-09:15 UTC of owui-a, owui-db, chdl-1, wazuh-1, ollama-1, ksec2, .202.80 and the Grafana API.
# Exported (scrubbed) into configs/monitoring/: docker-compose.yml, prometheus/{prometheus,blackbox}.yml, grafana/grafana.ini,
# grafana-alerts/*.json, dashboards/*.json.
# CROSS-REFERENCES FOR THE INTEGRATOR: 63.1 supersedes the two "server" lines and "timeout check 5s" of step 9.10;
# 64 points at 5.6 / 17.3 (nothing duplicated); 61 adds PPSM rows that belong beside section 3; 67.2 extends 36.5.

# ------------------------------------------------------------------ 60
section('s60', '60', 'Monitoring host: disk, log rotation, retention, pins, relabel rules',
        'The DevNet monitoring host (lab: <code>grafana</code> 10.1.0.80, Ubuntu 24.04, Docker compose project <code>/opt/monitoring</code>: Prometheus, Grafana, Alertmanager, blackbox, node-exporter, cAdvisor, vmware/aria exporters, nginx) was at 97 % disk on cutover day. These steps are what was done to it afterwards (OP #1067). Exported copies of the live files, with secrets replaced by placeholders: <code>configs/monitoring/docker-compose.yml</code>, <code>configs/monitoring/prometheus/prometheus.yml</code>, <code>configs/monitoring/prometheus/blackbox.yml</code>, <code>configs/monitoring/grafana/grafana.ini</code>.')
step('60.1', 'Measure before you touch anything (read-only)',
     'You need the disk layout (is the root LV the last partition, so it can grow online?), what is really using space, and the Prometheus growth rate, before you pick a size.',
     [r"""
lsblk; sudo pvs; sudo vgs; sudo lvs; df -h /; df -i /
sudo du -xh --max-depth=2 / 2>/dev/null | sort -h | tail -20
sudo docker system df; sudo docker volume ls
sudo sh -c 'du -ch /var/lib/docker/containers/*/*-json.log | tail -1'        # container logs (no rotation = grows forever)
sudo docker inspect prometheus --format '{{json .Args}}'                     # retention flags
sudo docker run --rm -v monitoring_prom-data:/p:ro --network none --entrypoint sh prom/prometheus:v3.16.0 \
  -c 'for m in /p/*/meta.json; do d=$(dirname $m); echo "$(du -sm $d | cut -f1) MB $(grep -o "\"minTime\":[0-9]*" $m)"; done'
govc snapshot.tree -vm.ip 10.1.0.80        # must be empty: vSphere refuses to grow a disk that has snapshots
"""],
     check='Lab (before): 50 GB disk, sda3 last partition &rarr; single LV <code>ubuntu-vg/ubuntu-lv</code> = <code>/</code>, 44.7 GB used (97 %). Container json logs about 3.0 GB with <b>no rotation</b> (<code>/etc/docker/daemon.json</code> absent). TSDB 17.4 GB, 30d retention only, growing about 0.75 GB/day (steady state about 23 GB). No snapshots.',
     nv=False)
step('60.2', 'Clean up safely, then grow the disk online',
     'Only remove what nothing references: dangling images, build cache, old rotated logs, journal over 200 MB. Then grow the VMDK, the partition, the PV and the LV with the filesystem, all online, no reboot.',
     [('1. cleanup (on .80)', r"""
sudo journalctl --vacuum-size=200M
sudo apt-get clean
sudo docker image prune -f                    # dangling only (no -a)
sudo docker builder prune -f
sudo find /var/log -type f -name '*.gz' -mtime +14 -print -delete
# unused TAGGED images: list them against EVERY container (running and stopped) first, then remove one by one WITHOUT -f
sudo docker ps -a --format '{{.Image}}' | sort -u
sudo docker rmi <image:tag>                  # keep one rollback image per core service (lab: grafana 13.3.0, prometheus v3.13.3)
"""), ('2. grow (admin workstation, then .80)', r"""
export MSYS_NO_PATHCONV=1; source ~/.govc-credentials
govc vm.disk.change -vm.ip 10.1.0.80 -disk.name disk-1000-0 -size 100G
# on .80:
echo 1 | sudo tee /sys/class/block/sda/device/rescan
sudo growpart /dev/sda 3
sudo pvresize /dev/sda3
sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv      # -r = online resize2fs
df -h /
""")],
     check='Lab: image prune reclaimed 7.3 GB, journal 485 &rarr; 193 MB; disk 50 &rarr; 100 GB (104,857,600 KB), <code>/</code> 97 GB with 37 GB used (40 %). After the follow-ups (60.3, unused tagged images, 6 orphan anonymous volumes from throwaway postgres runs) <b>29 GB used / 64 GB free</b>. Prometheus <code>/-/ready</code> and Grafana <code>/api/health</code> OK; the same 95 targets were up before and after.',
     nv=False,
     note='Orphan anonymous volumes: remove only after <code>docker ps -a --filter volume=&lt;name&gt;</code> is empty and no container mounts them; use <code>docker volume rm</code> without <code>-f</code>.')
step('60.3', 'Docker log rotation: daemon.json AND per-service logging in compose',
     'Container json logs had no size limit (nginx alone 1.56 GB). <code>daemon.json</code> only applies to containers created after the next <b>dockerd restart</b> (dockerd does not reload log-opts on SIGHUP), so the same limits also go into each compose service; then recreate the services one at a time.',
     [('/etc/docker/daemon.json  (root:root 0644)', r"""
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "50m", "max-file": "3" }
}
"""), ('top of /opt/monitoring/docker-compose.yml, then "logging: *default-logging" on every service', r"""
x-logging: &default-logging
  driver: json-file
  options:
    max-size: "50m"
    max-file: "3"
"""), ('validate, then recreate one service at a time (same image, no pull)', r"""
python3 -m json.tool /etc/docker/daemon.json >/dev/null && sudo dockerd --validate --config-file /etc/docker/daemon.json
cd /opt/monitoring && sudo cp -p docker-compose.yml docker-compose.yml.pre-logrot-$(date -u +%Y%m%dT%H%M%SZ)
sudo docker compose config -q
for s in node-exporter cadvisor blackbox-exporter vmware-exporter aria-exporter alertmanager grafana nginx; do
  sudo docker compose up -d --force-recreate --no-deps --pull never "$s"; sleep 20        # check targets between each
done
sudo docker compose up -d --force-recreate --no-deps --pull never -t 120 prometheus        # last; clean TSDB shutdown
sudo docker inspect --format '{{.Name}} {{json .HostConfig.LogConfig}}' $(sudo docker ps -q)
"""), ('separate compose projects get the same block', r"""
# lab: /opt/monitoring/microcloud-telegraf/compose.json (project -p microcloud-telegraf) -> "logging": {"driver":"json-file","options":{"max-size":"50m","max-file":"3"}}
"""), ],
     check='Lab: <code>dockerd --validate</code> = <code>configuration OK</code>; every compose container shows <code>{"Type":"json-file","Config":{"max-file":"3","max-size":"50m"}}</code>. Downtime per container 0.6-31 s (cadvisor slowest), about 69 s in total; monitoring UI unavailable about 13 s, Prometheus about 8.5 s (one or two missed scrapes). Every baseline-up target stayed up.',
     nv=False,
     note='Before a recreate, confirm the compose config hash matches the running container (<code>docker inspect -f \'{{index .Config.Labels "com.docker.compose.config-hash"}}\'</code> vs <code>docker compose config --hash \'*\'</code>), otherwise the recreate also applies somebody else\'s unapplied edit. Not covered: a standalone <code>docker run</code> container (lab: <code>adavatar</code>) keeps no rotation until it is recreated with its original arguments.')
step('60.4', 'Prometheus retention: time AND size',
     'Time alone (30d) lets a cardinality jump fill the disk. A size cap is the safety net; Prometheus deletes the oldest blocks first when either limit is hit.',
     [('prometheus service command in docker-compose.yml', r"""
    command:
      - '--config.file=/etc/prometheus/prometheus.yml'
      - '--storage.tsdb.path=/prometheus'
      - '--storage.tsdb.retention.time=30d'
      - '--storage.tsdb.retention.size=40GB'
      - '--web.external-url=https://prom.example.com'
"""), r"""
sudo docker compose up -d --force-recreate --no-deps --pull never -t 120 prometheus
curl -s http://127.0.0.1:9090/api/v1/status/flags | jq -r '.data["storage.tsdb.retention.size"], .data["storage.tsdb.retention.time"]'
# (run inside the docker network if 9090 is not published: sudo docker exec prometheus wget -qO- http://localhost:9090/api/v1/status/flags)
"""],
     check='Lab: flags show <code>40GiB</code> and <code>30d</code>; <code>/-/ready</code> after about 8.5 s (WAL replay).',
     nv=False)
step('60.5', 'Pin every image to an exact version',
     'A floating tag (<code>v3</code>, <code>latest</code>) silently changed the Prometheus binary at a routine recreate (3.13.3 &rarr; 3.16.0), which coincided with a 2x jump in bytes per sample. Pin the version that is running now, so a recreate restarts the same image.',
     [r"""
# for each service: the running version, and the registry digest of the exact tag
sudo docker exec prometheus prometheus --version | head -1
sudo docker buildx imagetools inspect prom/prometheus:v3.16.0 | grep Digest
sudo docker inspect --format '{{.Image}}' prometheus           # containerd store: image ID = manifest digest; must match
# edit docker-compose.yml (lab result):
#   prom/prometheus:v3.16.0             nginx:1.31.8-alpine              pryorda/vmware_exporter:v0.18.4
#   prom/blackbox-exporter:v0.29.1      quay.io/prometheus/node-exporter:v1.12.1
#   gcr.io/cadvisor/cadvisor:v0.55.1    prom/alertmanager:v0.35.0        grafana/grafana:13.3.1 (already pinned)
sudo docker tag prom/prometheus:v3 prom/prometheus:v3.16.0      # local alias to the SAME image id, so "up --pull never" works offline
sudo docker compose config -q
"""],
     check='Lab: all 7 pinned tags resolve to the digest of the image already running (e.g. prometheus <code>e04987641b57</code>). Nothing was recreated: <code>docker compose up --dry-run</code> lists the 7 as "would recreate" (the image string is part of the config hash); they come back on the identical image id at the next planned recreate.',
     nv=False)
step('60.6', 'Drop node_exporter series nothing reads (metric_relabel_configs)',
     '<code>node_systemd_unit_state</code> exports 5 series per unit (46k series, 31 % of the head). Only <code>active</code> and <code>failed</code> are read by any rule; <code>node_scrape_collector_*</code> is read by nothing. Check every consumer first (rule files and every Grafana dashboard and alert rule), then drop at scrape time on every node-exporter job.',
     [('consumer check (read-only)', r"""
grep -rn 'node_systemd_unit_state\|node_scrape_collector_' /opt/monitoring/prometheus/rules/
# Grafana: search dashboards/alert rules for the metric names (API, or a read-only copy of grafana.db)
"""), ('add to EVERY node-exporter job in prometheus.yml (lab: monitoring-node, ubuntu-node-exporter, aria-node, lb-node, tunnel-node, gb10-node, rpi-desktop-node, keycloak-node, platform-node)', r"""
  metric_relabel_configs:
  - source_labels: [__name__, state]
    regex: node_systemd_unit_state;(activating|deactivating|inactive)
    action: drop
  - source_labels: [__name__]
    regex: node_scrape_collector_(duration_seconds|success)
    action: drop
""")],
     check='Lab: live series 148,448 &rarr; 115,636 (-22 %); <code>node_systemd_unit_state</code> 47,510 &rarr; 18,968 (active + failed only); the recording rule <code>instance:node_systemd_units_failed:count</code> still evaluates. Targets unchanged. Apply with 60.7.',
     nv=False,
     note='Other candidates measured but not changed: unpoller DPI series (about 7.4k; <code>dpi = false</code> in unpoller if no dashboard uses them) and <code>node_systemd_socket_*</code> / <code>node_systemd_timer_*</code> (about 4k).')
step('60.7', 'Edit prometheus.yml and blackbox.yml safely: keep the inode, validate, then HUP',
     'Both files are <b>single-file bind mounts</b>. Docker binds the inode, so any tool that replaces the file (<code>sed -i</code>, most editors, <code>mv</code>) leaves the container reading the OLD file while the host shows the new one. Write in place with <code>cat new &gt; file</code>. Prometheus here has no <code>--web.enable-lifecycle</code>, so reload with SIGHUP (a config reload, not a restart).',
     [r"""
cd /opt/monitoring/prometheus
sha256sum prometheus.yml > /tmp/before.sha                       # guard against a concurrent edit
cp -p prometheus.yml prometheus.yml.pre-<ticket>-$(date -u +%Y%m%dT%H%M%SZ)
# build the new file elsewhere (/tmp/prom.new.yml), then validate it with the SAME image, no network:
sudo docker run --rm --network none --pull never \
  -v /tmp/prom.new.yml:/etc/prometheus/prometheus.yml:ro -v $PWD/rules:/etc/prometheus/rules:ro \
  -v $PWD/certs:/etc/prometheus/certs:ro -v $PWD/icmp_targets.yaml:/etc/prometheus/icmp_targets.yaml:ro \
  --entrypoint promtool prom/prometheus:v3.16.0 check config /etc/prometheus/prometheus.yml
sha256sum -c /tmp/before.sha && cat /tmp/prom.new.yml > prometheus.yml          # in place: inode unchanged
stat -c %i prometheus.yml; sudo docker exec prometheus stat -c %i /etc/prometheus/prometheus.yml   # same number
sudo docker exec prometheus sha256sum /etc/prometheus/prometheus.yml; sha256sum prometheus.yml    # same hash
sudo docker kill -s HUP prometheus
sudo docker logs --since 1m prometheus 2>&1 | grep -i 'Completed loading of configuration file'
# blackbox: validate with --config.check, write in place the same way, then
sudo docker run --rm --network none --pull never -v /tmp/bb.new.yml:/c.yml:ro prom/blackbox-exporter:v0.29.1 --config.file=/c.yml --config.check
sudo docker kill -s HUP blackbox-exporter
"""],
     check='Lab: <code>SUCCESS</code> (6 rule files, 60 rules); inode 394766 on the host and in the container; <code>Completed loading of configuration file</code>; <code>prometheus_config_last_reload_successful 1</code>. Repeat this for every later edit (61.10, 60.6).',
     nv=False)
end()

# ------------------------------------------------------------------ 61
section('s61', '61', 'Monitoring coverage: exporters, scrape jobs and firewall rows',
        'Before OP #1067 nothing watched the chat VIP, haproxy, keepalived, Postgres, Redis, ClickHouse, Vector or the backups, and ollama-1, wazuh-1 and ksec1-3 had no node_exporter. Every new listener binds to the host\'s own address (never 0.0.0.0, never the VIP) and ufw admits only the Prometheus host. Result: 20 new targets in 7 jobs, all <code>up == 1</code>; 9 blackbox probes, all <code>probe_success == 1</code>.')
table(['#', 'Source', 'Destination', 'Port', 'Protocol / purpose', 'Host control'], [
    ['M1', 'PROM_IP (.202.80)', 'owui-a .166, owui-b .167', '8405/tcp', 'HTTP, haproxy built-in Prometheus exporter', 'ufw allow PROM_IP &rarr; 8405'],
    ['M2', 'PROM_IP', 'owui-a/b and VIP .169', '443/tcp', 'HTTPS blackbox <code>/health</code> (Host/SNI chat.int or chat.example.com), cert expiry', 'existing USER_NETS rule'],
    ['M3', 'PROM_IP', 'owui-db .168', '9187/tcp', 'HTTP, postgres_exporter', 'ufw allow PROM_IP &rarr; 9187'],
    ['M4', 'PROM_IP', 'owui-db .168', '9121/tcp', 'HTTP, redis_exporter', 'ufw allow PROM_IP &rarr; 9121'],
    ['M5', 'PROM_IP', 'ollama-1 .44', '8443/tcp', 'HTTPS blackbox, <code>/healthz</code> and <code>/ollama/</code> only (nginx location allow), cert expiry', 'ufw allow PROM_IP &rarr; 8443 + nginx allow'],
    ['M6', 'PROM_IP', 'ollama-1 .44', '11434/tcp', 'HTTP blackbox <code>/api/tags</code> (non-empty model list)', 'existing 10.1.5.0/16 rule'],
    ['M7', 'PROM_IP', 'ollama-1, wazuh-1, ksec1-3', '9100/tcp', 'HTTP, node_exporter', 'ufw allow PROM_IP &rarr; 9100 on each'],
    ['M8', 'PROM_IP', 'chdl-1 .170', '9363/tcp', 'HTTP, ClickHouse native Prometheus endpoint (incl. embedded Keeper)', 'ufw allow PROM_IP &rarr; 9363'],
    ['M9', 'PROM_IP', 'chdl-1 .170', '8443/tcp', 'HTTPS blackbox <code>/ping</code> as lake.int and lake.example.com, cert expiry', 'existing rule (#1065)'],
    ['M10', 'PROM_IP', 'wazuh-1 .160', '9598/tcp', 'HTTP, Vector <code>prometheus_exporter</code> sink', 'ufw allow PROM_IP &rarr; 9598'],
])
p('All rows are plain HTTP except M2, M5 and M9, inside the server VLAN, metrics only, no data. Local only (no network flow): haproxy stats 127.0.0.1:8404, keepalived and backup state through the node_exporter textfile directory. Removed: PROM_IP &rarr; codex .202.75 <code>/queue/metrics</code> (retired job <code>claude-queue</code>). <b>Integrator:</b> these rows belong beside the PPSM table in section 3 (and 35 for the lake hosts).')
step('61.1', 'owui-a and owui-b: haproxy\'s built-in Prometheus exporter on :8405',
     'Ubuntu\'s haproxy 2.8 has the <code>prometheus-exporter</code> service compiled in. Bind it to the node address and serve <code>/metrics</code> only. A <code>reload</code> is seamless (no dropped connections).',
     [('append to /etc/haproxy/haproxy.cfg on A (on B use 10.1.0.167)', r"""
# OP #1067: built-in Prometheus exporter for the DevNet monitoring host only (ufw: 8405 from 10.1.0.80).
# Bound to the node address (never the VIP, never 0.0.0.0). Serves /metrics only.
frontend prometheus_1067
    bind 10.1.0.166:8405
    mode http
    no log
    http-request use-service prometheus-exporter if { path /metrics }
    http-request deny
"""), r"""
sudo cp -p /etc/haproxy/haproxy.cfg /etc/haproxy/haproxy.cfg.pre-<ticket>-$(date -u +%Y%m%dT%H%M%SZ)
sudo haproxy -c -f /etc/haproxy/haproxy.cfg && sudo systemctl reload haproxy
sudo ufw allow from 10.1.0.80 to any port 8405 proto tcp comment 'Prometheus haproxy exporter (#1067)'
curl -s http://10.1.0.166:8405/metrics | grep -c '^haproxy_server_status'      # from PROM_IP
"""],
     check='Verified (owui-a, read-only 2026-11-24 09:08Z): the frontend is in the live file, <code>Configuration file is valid</code>, ufw row <code>8405/tcp ALLOW IN 10.1.0.80</code>. Prometheus: <code>haproxy_server_status{proxy="owui_back",state="UP"}</code> = 1 for both backends on both nodes at build.',
     nv=False,
     note='<code>haproxy -c</code> prints a harmless warning about <code>no log</code> ("log format ignored ... no log address").')
step('61.2', 'owui-a and owui-b: keepalived VIP state for node_exporter (textfile timer)',
     'keepalived has no metrics endpoint. A 15 s timer writes whether this node holds the VIP and whether keepalived runs; the "holder count is not 1" alert (0 = nobody, 2 = split brain) is built on it. keepalived itself is not touched.',
     [('/usr/local/sbin/keepalived-vip-textfile.sh  (root:root 0755)', r"""
#!/bin/sh
# OP #1067: writes keepalived_master{vip} 1/0 (this node holds the VIP) and keepalived_up 1/0 for node_exporter.
VIP=10.1.0.169
DIR=/var/lib/prometheus/node-exporter
held=0; ip -4 -o addr show | grep -q " inet ${VIP}/" && held=1
up=0; systemctl is-active --quiet keepalived && up=1
tmp="$DIR/.keepalived.prom.$$"
{
  echo "# HELP keepalived_master 1 if this node currently holds the keepalived VIP."
  echo "# TYPE keepalived_master gauge"
  echo "keepalived_master{vip=\"$VIP\",node=\"$(hostname -s)\"} $held"
  echo "# HELP keepalived_up 1 if keepalived.service is active."
  echo "# TYPE keepalived_up gauge"
  echo "keepalived_up{node=\"$(hostname -s)\"} $up"
} > "$tmp" && chmod 0644 "$tmp" && mv "$tmp" "$DIR/keepalived.prom"
"""), ('/etc/systemd/system/keepalived-vip-textfile.service and .timer  (root:root 0644)', r"""
[Unit]
Description=OP #1067 keepalived VIP state for node_exporter textfile collector
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/keepalived-vip-textfile.sh

[Unit]
Description=OP #1067 keepalived VIP state every 15 s
[Timer]
OnBootSec=30s
OnUnitActiveSec=15s
AccuracySec=1s
[Install]
WantedBy=timers.target
"""), r"""
sudo systemctl daemon-reload && sudo systemctl enable --now keepalived-vip-textfile.timer
cat /var/lib/prometheus/node-exporter/keepalived.prom
"""],
     check='Verified (owui-a, read-only): script and units exactly as above. At build: owui-a <code>keepalived_master 1</code>, owui-b <code>0</code>; <code>sum(keepalived_master{vip="10.1.0.169"})</code> = 1.',
     nv=False,
     note='The textfile directory is the Ubuntu <code>prometheus-node-exporter</code> default (<code>/var/lib/prometheus/node-exporter</code>). Write to a temp file and <code>mv</code>, so node_exporter never reads half a file.')
step('61.3', 'owui-db: least-privilege monitoring logins (Postgres role pgmon, Redis ACL user)',
     'The exporters must not use the app or superuser passwords. Two new secrets go into the secret manager first, then onto the host through stdin only.',
     [('secret manager (lab: Vault creds/apps/openwebui/ha-db, new fields; check-and-set on the current version)', r"""
pg_monitor_user=pgmon            pg_monitor_password=<generated, hex 32>
redis_monitor_user=redis_exporter redis_monitor_password=<generated, hex 32>
"""), ('Postgres (SQL on stdin, run as the postgres OS user in the container; password comes from the secret file, never argv)', r"""
CREATE ROLE pgmon LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 3 PASSWORD '<pg_monitor_password>';
GRANT pg_monitor TO pgmon;
-- run:  <script that reads the secret from stdin> | sudo docker exec -i -u postgres owui-postgres psql -X -v ON_ERROR_STOP=1
"""), ('Redis: the redis_exporter user is a <code>user</code> line in a config include, so it exists from the first second of every Redis start. /srv/owui-db/redis-users.acl.conf  (999:999 0600; mounted read-only by step 7.5)', r"""
# OP #1096 - persistent redis_exporter ACL user (loaded via --include; default user still uses requirepass).
# Password is the SHA-256 of /srv/owui-monitor/redis_exporter.acl.pass (no plaintext here).
user redis_exporter on #<sha256 hex of redis_monitor_password> resetkeys resetchannels -@all +info +ping +config|get +slowlog|get +slowlog|len +latency|latest +latency|histogram +client|setname +client|info +cluster|info +dbsize +select +memory|stats
"""), ('write the pass file and the include (secret on stdin only; the hash is computed on the host and never printed), then recreate Redis', r"""
sudo install -d -m 0750 /srv/owui-monitor /srv/owui-monitor/secrets && sudo chmod 0755 /srv/owui-monitor/secrets
<secret manager: redis_monitor_password> | sudo install -m 0600 -o root -g root /dev/stdin /srv/owui-monitor/redis_exporter.acl.pass
sudo python3 - <<'PY'
import hashlib, os
pw = open('/srv/owui-monitor/redis_exporter.acl.pass').read().rstrip('\r\n')
h = hashlib.sha256(pw.encode()).hexdigest()
body = ("# OP #1096 - persistent redis_exporter ACL user (loaded via --include; default user still uses requirepass).\n"
        "# Password is the SHA-256 of /srv/owui-monitor/redis_exporter.acl.pass (no plaintext here).\n"
        "user redis_exporter on #" + h + " resetkeys resetchannels -@all +info +ping +config|get +slowlog|get "
        "+slowlog|len +latency|latest +latency|histogram +client|setname +client|info +cluster|info +dbsize +select +memory|stats\n")
p = '/srv/owui-db/redis-users.acl.conf'
fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); os.write(fd, body.encode()); os.close(fd)
os.chown(p, 999, 999); os.chmod(p, 0o600); print('written')
PY
sudo bash -c 'cd /srv/owui-db && docker compose up -d --no-deps redis'      # one restart: chat websockets blip, Open WebUI reconnects
sudo docker exec owui-redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli --no-auth-warning -h 127.0.0.1 ACL USERS'   # default, redis_exporter
"""), ],
     check='Lab: Vault <code>ha-db</code> v2 &rarr; v3 with all earlier fields unchanged; role <code>pgmon</code> NOSUPERUSER, CONNECTION LIMIT 3, member of <code>pg_monitor</code>; Redis <code>AUTH redis_exporter</code> + <code>PING</code> + <code>INFO</code> OK. OP #1096 (2026-11-24 22:32Z): include written from the existing pass file (hash equal to the live ACL hash, compared without printing), compose recreated, then restarted a second time with the old timer stopped: <code>redis_up 1</code> on the exporter\'s <code>/metrics</code> at Redis uptime 12 s and 5 s, Prometheus <code>min_over_time(redis_up[10m])</code> = 1; <code>ACL LIST</code> identical to before; both nodes <code>/ready</code> 200, websocket upgrade 101, haproxy both backends UP, no NOAUTH/WRONGPASS in either journal.',
     nv=False,
     note='Windows admin box: send secrets as <b>binary</b> stdin, or a trailing <code>\\r</code> becomes part of the password. <b>Why an include and not an aclfile:</b> <code>aclfile</code> cannot be combined with <code>user</code> lines in the config and would move the default user\'s password out of <code>secrets.env</code> into a second copy that <code>/pu</code> rotations must remember; <code>user</code> lines in an included file coexist with <code>requirepass</code> (tested on 7.4.11), so the app password path is unchanged. <code>ACL SAVE</code> returns an error by design (no aclfile). <b>Rotating redis_monitor_password:</b> rewrite the pass file and <code>secrets/redis.env</code>, re-run the python block, recreate <code>redis</code> then <code>redis-exporter</code>. <b>Retired:</b> the #1067 timer <code>owui-redis-monitor-acl.timer</code> (re-ran <code>ACL SETUSER</code> every 2 min, so <code>redis_up</code> was 0 for up to 2 min after any Redis recreate) was disabled by #1096; its script and units are kept on owui-db for reference.')
step('61.4', 'owui-db: postgres_exporter and redis_exporter (own compose project)',
     'A separate compose project keeps the database stack untouched. Host network, read-only containers, listening on the DB VM\'s address only; images at least two weeks old, pinned by digest.',
     [('/srv/owui-monitor/compose.yaml  (root:root 0600)', r"""
# OP #1067 - monitoring exporters for owui-db (separate compose project; the owui-db stack itself is untouched).
# network_mode host + explicit listen address 10.1.0.168; ufw allows 9187/9121 from 10.1.0.80 only.
name: owui-monitor
services:
  postgres-exporter:
    # v0.20.1, Docker Hub tag pushed 2026-07-08
    image: prometheuscommunity/postgres-exporter:v0.20.1@sha256:ac5ec343104fae0e2d84a27bb8d69b38430a11910c5382cad85d478d2bab713e
    container_name: owui-postgres-exporter
    network_mode: host
    restart: unless-stopped
    read_only: true
    environment:
      DATA_SOURCE_URI: "127.0.0.1:5432/postgres?sslmode=disable"
      DATA_SOURCE_USER: pgmon
      DATA_SOURCE_PASS_FILE: /run/secrets-local/pg.pass
    command: ["--web.listen-address=10.1.0.168:9187"]
    volumes: ["./secrets/pg.pass:/run/secrets-local/pg.pass:ro"]
    logging: {driver: json-file, options: {max-size: "10m", max-file: "3"}}
  redis-exporter:
    # v1.96.0, Docker Hub tag pushed 2026-10-24
    image: oliver006/redis_exporter:v1.96.0@sha256:3d57b9eb142a62ffc600063606a41cd471cd53d81bed10be5b56b3a8918f2c26
    container_name: owui-redis-exporter
    network_mode: host
    restart: unless-stopped
    read_only: true
    command: ["--redis.addr=redis://127.0.0.1:6379", "--redis.user=redis_exporter", "--web.listen-address=10.1.0.168:9121"]
    env_file: [./secrets/redis.env]       # REDIS_PASSWORD for ACL user redis_exporter (password-file only applies to /scrape targets)
    logging: {driver: json-file, options: {max-size: "10m", max-file: "3"}}
"""), ('secret files (values on stdin only) and start', r"""
<pg_monitor_password>    | sudo install -m 0400 -o 65534 -g 65534 /dev/stdin /srv/owui-monitor/secrets/pg.pass     # exporter runs as nobody
<redis_monitor_password> | sudo sh -c 'umask 077; { printf "REDIS_PASSWORD="; cat; } > /srv/owui-monitor/secrets/redis.env; chmod 0400 /srv/owui-monitor/secrets/redis.env'
cd /srv/owui-monitor && sudo docker compose up -d
sudo ufw allow from 10.1.0.80 to any port 9187 proto tcp comment 'Prometheus postgres_exporter (#1067)'
sudo ufw allow from 10.1.0.80 to any port 9121 proto tcp comment 'Prometheus redis_exporter (#1067)'
curl -s http://10.1.0.168:9187/metrics | grep '^pg_up'; curl -s http://10.1.0.168:9121/metrics | grep -E '^redis_up|^redis_exporter_last_scrape_error'
"""), ],
     check='Verified (read-only 09:10Z): compose file as above; <code>pg.pass</code> <code>-r-------- nobody</code>, <code>redis.env</code> <code>-r-------- root</code>; both containers up about an hour; ufw rows for 9187 and 9121 from .80. At build: <code>pg_up 1</code> (17 backends on openwebui), <code>redis_up 1</code>, <code>redis_exporter_last_scrape_error 0</code>.',
     nv=False,
     note='<b>Gotcha:</b> redis_exporter\'s <code>--redis.password-file</code> returned NOAUTH: in v1.96 it only applies to multi-target <code>/scrape</code> requests. Use <code>REDIS_PASSWORD</code> from an env file.')
step('61.5', 'owui-db and chdl-1: backup freshness for node_exporter (textfile timer)',
     'A backup that silently stops is the failure nobody notices. Every 5 minutes this records, per backup unit, whether the last finished run succeeded and when the last success was (persisted, so it survives a reboot).',
     [('/usr/local/sbin/backup-units-textfile.sh  (root:root 0755)', r"""
#!/bin/bash
# OP #1067: for each backup oneshot unit, record the last SUCCESSFUL exit time (persisted across reboots in
# /var/lib/backup-textfile) and export it for node_exporter's textfile collector.
DIR=/var/lib/prometheus/node-exporter; STATE=/var/lib/backup-textfile
tmp="$DIR/.backup_units.prom.$$"
{
echo "# HELP backup_last_success_timestamp_seconds Unix time the backup unit last exited successfully."
echo "# TYPE backup_last_success_timestamp_seconds gauge"
echo "# HELP backup_last_run_success 1 if the most recent finished run succeeded, 0 if it failed."
echo "# TYPE backup_last_run_success gauge"
echo "# HELP backup_unit_installed 1 for each monitored backup unit."
echo "# TYPE backup_unit_installed gauge"
for u in "$@"; do
  eval "$(systemctl show "$u.service" -p Result -p ExecMainStatus -p ExecMainExitTimestamp -p ActiveState | sed -E 's/^([A-Za-z]+)=(.*)$/\1="\2"/')"
  echo "backup_unit_installed{unit=\"$u\"} 1"
  if [ -n "$ExecMainExitTimestamp" ] && [ "$ActiveState" != "activating" ]; then
    ts=$(date -d "$ExecMainExitTimestamp" +%s 2>/dev/null || echo 0)
    if [ "$Result" = "success" ] && [ "$ExecMainStatus" = "0" ]; then
      echo "$ts" > "$STATE/$u.last_success"; echo "backup_last_run_success{unit=\"$u\"} 1"
    else
      echo "backup_last_run_success{unit=\"$u\"} 0"
    fi
  fi
  if [ -s "$STATE/$u.last_success" ]; then echo "backup_last_success_timestamp_seconds{unit=\"$u\"} $(cat "$STATE/$u.last_success")"; fi
done
true
} > "$tmp" && chmod 0644 "$tmp" && mv "$tmp" "$DIR/backup_units.prom"
"""), ('/etc/systemd/system/backup-units-textfile.service and .timer  (root:root 0644)', r"""
[Unit]
Description=OP #1067 backup unit freshness for node_exporter textfile collector
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/backup-units-textfile.sh owui-pg-backup owui-uploads-backup
#          chdl-1: ExecStart=/usr/local/sbin/backup-units-textfile.sh lake-backup

[Unit]
Description=OP #1067 backup unit freshness every 5 min
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
"""), r"""
sudo install -d -m 0755 /var/lib/backup-textfile
sudo systemctl daemon-reload && sudo systemctl enable --now backup-units-textfile.timer
cat /var/lib/prometheus/node-exporter/backup_units.prom
"""],
     check='Verified (read-only 09:10Z, owui-db and chdl-1): files as above. Before the first nightly run only <code>backup_unit_installed{unit=...} 1</code> exists (alert <code>p1067-backup-never</code> sits in Pending by design); after the first run you must also see <code>backup_last_run_success 1</code> and a <code>backup_last_success_timestamp_seconds</code>.',
     nv=False,
     note='The backup units themselves (16.1, 27.2) are not modified.')
step('61.6', 'chdl-1: ClickHouse native Prometheus endpoint on :9363 (covers the embedded Keeper)',
     'ClickHouse serves its own metrics; no exporter needed. The config file is hot-reloaded, listeners included, so no restart.',
     [('/etc/clickhouse-server/config.d/30-prometheus.xml  (root:clickhouse 0640)', r"""
<!-- OP #1067: native Prometheus endpoint for the DevNet monitoring host (ufw: 9363 from 10.1.0.80 only).
     Listens on the existing listen_host entries (127.0.0.1, 10.1.0.170). Plain HTTP, metrics only, no data. -->
<clickhouse>
  <prometheus>
    <endpoint>/metrics</endpoint>
    <port>9363</port>
    <metrics>true</metrics>
    <events>true</events>
    <asynchronous_metrics>true</asynchronous_metrics>
    <errors>true</errors>
  </prometheus>
</clickhouse>
"""), r"""
sudo ufw allow from 10.1.0.80 to any port 9363 proto tcp comment 'Prometheus clickhouse metrics (#1067)'
sleep 10; curl -s http://10.1.0.170:9363/metrics | grep -cE '^ClickHouse(Metrics_ZooKeeperSession|Metrics_ReadonlyReplica)'
"""],
     check='Verified (read-only): file and mode as above, ufw row present. At build: port up within seconds, about 3.4k series, <code>ClickHouseMetrics_ZooKeeperSession 1</code>, <code>ReadonlyReplica 0</code>.',
     nv=False)
step('61.7', 'wazuh-1: Vector self-metrics on :9598 and node_exporter',
     'The Wazuh &rarr; KSEC shipper must be watched (buffer filling = Kafka not draining). <code>systemctl reload vector</code> runs the unit\'s validate + HUP, so the Kafka sink is not interrupted.',
     [('add to /etc/vector/vector.yaml (backup first)', r"""
sources:
  vector_internal_1067:            # OP #1067: Vector self-metrics for Prometheus on .202.80
    type: internal_metrics
    scrape_interval_secs: 15
sinks:
  prometheus_1067:                 # OP #1067: scraped by 10.1.0.80 only (ufw 9598); bound to the host address
    type: prometheus_exporter
    inputs: [vector_internal_1067]
    address: "10.1.0.160:9598"
"""), r"""
sudo -u vector vector validate --no-environment /etc/vector/vector.yaml && sudo systemctl reload vector
sudo ufw allow from 10.1.0.80 to any port 9598 proto tcp comment 'Prometheus vector metrics (#1067)'
# node_exporter (same on ollama-1 and ksec1-3, 61.8 / 61.9):
sudo apt-get install -y --no-install-recommends prometheus-node-exporter        # 1.7.0-1ubuntu0.3 (Ubuntu archive)
sudo ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter (#1067)'
"""],
     check='Verified (read-only): both blocks in the live <code>vector.yaml</code>. At build <code>vector_component_sent_events_total{component_id="ksec"}</code> kept counting across the reload; <code>up{job="wazuh-vector"}</code> = 1.',
     nv=False)
step('61.8', 'ollama-1: node_exporter and a probe path into the sidecar ingress',
     'Prometheus may probe only <code>/healthz</code> and <code>/ollama/</code>; every other location (tools, terminals) keeps the owui-a/owui-b-only allow list.',
     [('/etc/nginx/sites-available/owui-sidecars (inside the :8443 server block)', r"""
    # OP #1067: Prometheus blackbox (.202.80) may probe ONLY /ollama/ and /healthz; everything else keeps the
    #           server-level owui-a/owui-b allowlist. ufw 8443 from .80 was added for this.
    location = /healthz {
        access_log off;
        default_type text/plain;
        return 200 "ok\n";
    }
    location /ollama/ {
        allow 10.1.0.166;          # owui-a
        allow 10.1.0.167;          # owui-b
        allow 10.1.0.80;           # OP #1067 Prometheus blackbox probe
        deny all;
        # ... existing proxy settings unchanged
    }
"""), r"""
sudo cp -p /etc/nginx/sites-available/owui-sidecars /root/owui-sidecars.pre-<ticket>-$(date -u +%Y%m%dT%H%M%SZ)   # backup OUTSIDE the nginx dirs
sudo nginx -t && sudo systemctl reload nginx
sudo ufw allow from 10.1.0.80 to any port 8443 proto tcp comment 'Prometheus blackbox -> sidecar ingress /healthz,/ollama only (#1067)'
# node_exporter as in 61.7
# from .80: /healthz and /ollama/api/version must be 200, any other path 403
for u in healthz ollama/api/version burp/ wazuh/ term/coding/; do curl -s -o /dev/null -w "$u %{http_code}\n" --cacert <int-EXAMPLE-CA> https://owui-sidecars.int.example.internal:8443/$u; done
"""],
     check='Verified (read-only): locations and ufw rows as above. At build from .80: <code>/healthz</code> 200, <code>/ollama/api/version</code> 200, <code>/burp/ /wazuh/ /term/coding/</code> 403; from owui-a <code>/ollama/api/version</code> still 200.',
     nv=False,
     note='Keep the nginx backup outside <code>/etc/nginx</code>: a copy in <code>sites-enabled</code> or <code>conf.d</code> would be loaded as a second server. Also on this host (OP #1067 tune): the gb10-ai-exporter process metrics got a <code>gpu</code> label (two L4s produced duplicate series, Prometheus dropped 2 samples per scrape), the process name now comes from the last nvidia-smi column, and its <code>openwebui_*</code> metrics (reading the retired SQLite install) were switched off in <code>/etc/default/gb10-ai-exporter</code>.')
step('61.9', 'ksec1-3: node_exporter (for the disk alert)',
     'The brokers had JMX and TLS probes but no host metrics. Same package and ufw row as 61.7. The workstation cannot reach the brokers directly (host firewall); go through a DevNet jump host.',
     [r"""
ssh -o "ProxyCommand=ssh -i ~/.ssh/claude_admin -W %h:%p claude_admin@10.1.0.80" -i ~/.ssh/claude_admin claude_admin@10.1.0.121
sudo apt-get install -y --no-install-recommends prometheus-node-exporter
sudo ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter (#1067)'
# repeat on .122 and .123
"""],
     check='At build: <code>up{job="platform-node",cluster="jarvis-sec"}</code> = 1 for ksec1, ksec2 and ksec3.',
     nv=False)
step('61.10', 'Monitoring host: blackbox modules and the new scrape jobs',
     'The blackbox modules pin Host and SNI, so a node IP or the VIP is probed as the real vhost. Chain verification is off in this container (int-EXAMPLE-CA is not mounted), but <code>probe_ssl_earliest_cert_expiry</code> is still read, which is what the 21-day certificate alert uses. Apply both files with 60.7.',
     [('add to /opt/monitoring/blackbox/blackbox.yml (modules:)', r"""
  http_2xx_chat_int:
    prober: http
    timeout: 10s
    http:
      preferred_ip_protocol: "ip4"
      follow_redirects: false
      valid_status_codes: [200]
      headers:
        Host: chat.int.example.internal
      tls_config:
        server_name: chat.int.example.internal
        insecure_skip_verify: true
  # http_2xx_chat_public and http_2xx_lake_public: identical with chat.example.com / lake.example.com
  http_ollama_tags:
    prober: http
    timeout: 10s
    http:
      preferred_ip_protocol: "ip4"
      valid_status_codes: [200]
      fail_if_body_not_matches_regexp: ['"models"\s*:\s*\[\s*\{']
"""), ('add to /opt/monitoring/prometheus/prometheus.yml (before alerting:). Full file: configs/monitoring/prometheus/prometheus.yml', r"""
- job_name: platform-probes
  metrics_path: /probe
  scrape_interval: 30s
  scrape_timeout: 15s
  static_configs:
  - targets: [https://chat.int.example.internal/health]
    labels: {module: http_2xx, stack: owui-ha, probe: chat-int-vip}
  - targets: [https://10.1.0.169/health]
    labels: {module: http_2xx_chat_public, stack: owui-ha, probe: chat-public-vip}
  - targets: [https://10.1.0.166/health]
    labels: {module: http_2xx_chat_int, stack: owui-ha, probe: node-nginx, node: owui-a}
  - targets: [https://10.1.0.167/health]
    labels: {module: http_2xx_chat_int, stack: owui-ha, probe: node-nginx, node: owui-b}
  - targets: [https://owui-sidecars.int.example.internal:8443/healthz]
    labels: {module: http_2xx, stack: ollama, host: ollama-1, probe: sidecar-ingress}
  - targets: [https://owui-sidecars.int.example.internal:8443/ollama/api/version]
    labels: {module: http_2xx, stack: ollama, host: ollama-1, probe: sidecar-ollama}
  - targets: [http://10.1.0.44:11434/api/tags]
    labels: {module: http_ollama_tags, stack: ollama, host: ollama-1, probe: ollama-api}
  - targets: [https://lake.int.example.internal:8443/ping]
    labels: {module: http_2xx, stack: datalake, probe: lake-int}
  - targets: [https://10.1.0.170:8443/ping]
    labels: {module: http_2xx_lake_public, stack: datalake, probe: lake-public-lan}
  relabel_configs:
  - source_labels: [module]
    target_label: __param_module
  - source_labels: [__address__]
    target_label: __param_target
  - source_labels: [__param_target]
    target_label: instance
  - target_label: __address__
    replacement: blackbox-exporter:9115
- job_name: owui-haproxy
  scrape_interval: 15s
  static_configs:
  - targets: [10.1.0.166:8405]
    labels: {stack: owui-ha, node: owui-a}
  - targets: [10.1.0.167:8405]
    labels: {stack: owui-ha, node: owui-b}
- job_name: owui-db-postgres
  scrape_interval: 30s
  scrape_timeout: 20s
  static_configs:
  - targets: [10.1.0.168:9187]
    labels: {stack: owui-ha, node: owui-db}
- job_name: owui-db-redis
  scrape_interval: 30s
  static_configs:
  - targets: [10.1.0.168:9121]
    labels: {stack: owui-ha, node: owui-db}
- job_name: platform-node
  metric_relabel_configs:            # same two drop rules as 60.6
  - source_labels: [__name__, state]
    regex: node_systemd_unit_state;(activating|deactivating|inactive)
    action: drop
  - source_labels: [__name__]
    regex: node_scrape_collector_(duration_seconds|success)
    action: drop
  scrape_interval: 30s
  static_configs:
  - targets: [ollama-1.int.example.internal:9100]
    labels: {os: ubuntu, stack: ollama, host: ollama-1}
  - targets: [wazuh-1.int.example.internal:9100]
    labels: {os: ubuntu, stack: datalake, host: wazuh-1}
  - targets: [ksec1.int.example.internal:9100]
    labels: {os: ubuntu, stack: datalake, host: ksec1, cluster: jarvis-sec}
  - targets: [ksec2.int.example.internal:9100]
    labels: {os: ubuntu, stack: datalake, host: ksec2, cluster: jarvis-sec}
  - targets: [ksec3.int.example.internal:9100]
    labels: {os: ubuntu, stack: datalake, host: ksec3, cluster: jarvis-sec}
- job_name: chdl-clickhouse
  scrape_interval: 30s
  scrape_timeout: 20s
  static_configs:
  - targets: [10.1.0.170:9363]
    labels: {stack: datalake, node: chdl-1}
- job_name: wazuh-vector
  scrape_interval: 30s
  static_configs:
  - targets: [10.1.0.160:9598]
    labels: {stack: datalake, node: wazuh-1}
"""), r"""
# owui-a/b/db and chdl-1 node_exporters are in the existing ubuntu-node-exporter job (added at build, 5.7)
curl -s 'http://127.0.0.1:9090/api/v1/targets?state=active' | jq -r '.data.activeTargets[] | select(.labels.stack!=null) | "\(.labels.job) \(.health)"' | sort | uniq -c
"""],
     check='Verified (read-only export of the live files 09:05Z, matches the blocks above). At build: platform-probes 9, owui-haproxy 2, owui-db-postgres 1, owui-db-redis 1, platform-node 5, chdl-clickhouse 1, wazuh-vector 1, all <code>up</code>; <code>probe_success 1</code> on all 9 probes. The retired <code>claude-queue</code> job was removed in the same edit.',
     nv=False)
end()

# ------------------------------------------------------------------ 62
section('s62', '62', 'Grafana: e-mail, contact point, routes, alert rules and dashboards',
        'All rules live in Grafana-managed alerting (folder <b>Platform</b>, uid <code>platform</code>; plus two vSAN latency rules in folder example Systems). The older Prometheus rule files (<code>alerts.yml</code> etc.) still go to Alertmanager and are unchanged. Exports (scrubbed, read-only via the provisioning API on 2026-11-24): <code>configs/monitoring/grafana-alerts/</code> and <code>configs/monitoring/dashboards/</code>.')
step('62.1', 'Grafana sends mail through the internal relay, with TLS verified',
     'The relay (lab: smtp.int.example.internal, .202.75) authorizes by source IP and offers no AUTH; its certificate is from the internal CA. Grafana\'s <code>[smtp]</code> has no CA-file option, so the container gets <code>SSL_CERT_FILE</code> pointing at a bundle of the container\'s public roots plus int-EXAMPLE-CA (outbound trust only grows; verification stays on). An env change needs a recreate of the grafana container (about 10 s).',
     [('/opt/monitoring/grafana/grafana.ini  (root:root 0640) - append', r"""
[smtp]
; relay smtp.int (.202.75) relays by source IP, no AUTH. TLS verified via SSL_CERT_FILE (compose) = public roots + int-EXAMPLE-CA.
enabled = true
host = smtp.int.example.internal:587
user =
password =
skip_verify = false
startTLS_policy = MandatoryStartTLS
from_address = DoNotReply@example.com
from_name = Grafana DevNet
ehlo_identity = graph.int.example.internal
"""), ('grafana service in docker-compose.yml', r"""
    environment:
      - SSL_CERT_FILE=/etc/grafana/oidc-ca-bundle.crt   # container roots + int-EXAMPLE-CA
    volumes:
      - ./grafana/oidc-ca-bundle.crt:/etc/grafana/oidc-ca-bundle.crt:ro
"""), r"""
# the bundle must contain every system root of the container plus int-EXAMPLE-CA (lab: 118 + 1 = 119)
sudo docker exec grafana sh -c 'grep -c BEGIN /etc/ssl/certs/ca-certificates.crt'; grep -c BEGIN /opt/monitoring/grafana/oidc-ca-bundle.crt
cd /opt/monitoring && sudo docker compose up -d --no-deps grafana
sudo docker exec grafana wget -qO- http://localhost:3000/api/health
"""],
     check='Lab: recreate 03:35:42Z, down about 10 s, <code>/api/health</code> database ok (13.3.1). The test mail appears in the relay log <code>/var/log/mail.log</code> as <code>client=...[10.1.0.80]</code>, <code>from=&lt;DoNotReply@example.com&gt;</code>, <code>status=sent (250 2.6.0 ...)</code>. A 250 from the upstream is not inbox delivery: check the recipient\'s Junk folder once.',
     nv=False)
step('62.2', 'Contact point and notification policy routes',
     'The root policy stays on the built-in <code>empty</code> receiver, so only rules that carry the agreed labels notify anyone. Routes match on <code>op</code> plus <code>stack</code> or <code>host</code>.',
     [('API (Grafana admin; lab: Grafana MCP or Basic auth from Vault creds/apps/grafana/devnet). Exports: configs/monitoring/grafana-alerts/contact-points.json, notification-policies.json', r"""
POST /api/v1/provisioning/contact-points
{"name":"James email","type":"email","settings":{"addresses":"<ALERT_EMAIL>","singleEmail":false}}      # lab uid fg58aukm8kpvke

PUT /api/v1/provisioning/policies          (send the WHOLE tree; read it first with GET and add to it)
{"receiver":"empty","group_by":["grafana_folder","alertname"],
 "routes":[
  {"receiver":"James email","object_matchers":[["host","=","owui-db"],["op","=","1055"]]},
  {"receiver":"James email","object_matchers":[["host","=","chdl-1"],["op","=","1065"]]},
  {"receiver":"James email","object_matchers":[["op","=","1067"],["stack","=~","owui-ha|datalake|ollama|platform"]],
   "group_by":["grafana_folder","alertname","stack"],"group_wait":"30s","group_interval":"5m","repeat_interval":"4h"}]}
GET /api/v1/provisioning/policies          # read back
"""), ],
     check='Verified (read-only 09:00Z): one contact point <code>James email</code> (email), root receiver <code>empty</code> and exactly the three child routes above. The <code>op=1065, host=chdl-1</code> route was added because the chdl-1 latency rule matched no route and notified nobody.',
     nv=False,
     note='The data-lake rules of group <code>datalake-1065-dl14</code> carry <code>op=1065</code> with <code>stack=datalake</code> and no <code>host</code>, so no route matches them; they notify only through their own <code>notification_settings.receiver</code> ("James email"). Keep that in mind when changing routes.')
step('62.3', 'Alert rules: what exists, and how to export them read-only',
     'Rules are data in Grafana, not files on disk. Export them after every change so a rebuild can re-import exactly what ran.',
     [r"""
GET /api/v1/provisioning/alert-rules                                          # list (uid, folder, group, title)
GET /api/v1/provisioning/alert-rules/export?folderUid=platform&format=json    # -> configs/monitoring/grafana-alerts/platform-folder-rules.json
GET /api/v1/provisioning/alert-rules/export?folderUid=<example Systems uid>&format=json   # -> example-systems-disk-latency-rules.json
GET /api/v1/provisioning/policies/export?format=json                          # -> notification-policies.json
GET /api/v1/provisioning/contact-points/export?format=json                    # -> contact-points.json (address replaced by <ALERT_EMAIL>)
# scrub before committing: no address, token, password or webhook URL may stay in the files
"""],
     check='Exported 2026-11-24 09:15Z: folder Platform = 5 groups, <b>30 rules</b> (<code>owui-ha-1067</code> 9, <code>datalake-1067</code> 9, <code>ollama-1067</code> 4, <code>platform-1067</code> 5, <code>datalake-1065-dl14</code> 3); example Systems = 2 rules (<code>eg588shhm251cc</code> owui-db and <code>fg58uzxhay8zkc</code> chdl-1 vSAN write latency &gt; 20 ms). Data source uid in every rule: <code>P1809F7CD0C75ACF3</code> (Prometheus). The storage rules of folder <code>storage</code> (OP #1069) are not part of this guide.',
     nv=False)
table(['Group', 'Rule uid', 'Fires when', 'For', 'Severity'], [
    ['owui-ha-1067', 'p1067-chat-vip-down', 'HTTPS /health through VIP .169 fails (chat.int or public name)', '2m', 'critical'],
    ['owui-ha-1067', 'p1067-haproxy-both-down', 'a node\'s haproxy sees no backend UP (/ready)', '1m', 'critical'],
    ['owui-ha-1067', 'p1067-haproxy-one-down', 'one backend not UP', '5m', 'warning'],
    ['owui-ha-1067', 'p1067-vip-holder', 'sum(keepalived_master) outside 0.5..1.5 (nobody or split brain)', '1m', 'critical'],
    ['owui-ha-1067', 'p1067-keepalived-down', 'keepalived_up &lt; 1 on a node', '2m', 'warning'],
    ['owui-ha-1067', 'p1067-node-nginx-down', 'https://node/health (Host chat.int) fails', '3m', 'warning'],
    ['owui-ha-1067', 'p1067-postgres-down / p1067-redis-down', 'pg_up / redis_up 0 or missing', '1m', 'critical'],
    ['owui-ha-1067', 'p1067-nfs-missing', '/srv/owui-uploads (nfs) not mounted on A or B', '2m', 'critical'],
    ['datalake-1067', 'p1067-ch-down, -ch-readonly, -ch-keeper, -ch-parts', 'ClickHouse down; read-only replica; no Keeper session; &gt; 300 parts/partition', '2m / 5m / 3m / 15m', 'critical (parts: warning)'],
    ['datalake-1067', 'p1067-kafka-lake-lag', 'lake-nifi-(siem|net|metrics) lag &gt; 1000 and growing', '30m', 'warning'],
    ['datalake-1067', 'p1067-nifi-queue', 'lake-security-v1 &gt; 10 000 queued', '15m', 'warning'],
    ['datalake-1067', 'p1067-vector-down, -vector-buffer, -vector-errors', 'Vector down; ksec buffer &gt; 50 %; sink errors', '3m / 10m / 10m', 'critical / warning'],
    ['datalake-1065-dl14', 'p1065-nifi-hold, p1065-dlq-growth, p1065-source-stall', 'HOLD queue not empty; DLQ received records; source topic not growing 20 min', '10m / 1m / 5m', 'warning'],
    ['ollama-1067', 'p1067-ollama-api, -sidecar-ingress, -gpu-temp, -ai-exporter', 'no models / ingress down / GPU &gt; 85 C / exporter down', '3m / 3m / 10m / 5m', 'critical / warning'],
    ['platform-1067', 'p1067-disk-85', 'any real filesystem &gt; 85 % on the 11 platform hosts', '10m', 'warning'],
    ['platform-1067', 'p1067-cert-21d', 'probe_ssl_earliest_cert_expiry &lt; 21 days (chat.int, chat public, sidecars, lake.int, lake public)', '1h', 'warning'],
    ['platform-1067', 'p1067-backup-stale, -backup-failed, -backup-never', 'no success for 26 h; last run failed; never succeeded for 26 h', '5m / 5m / 1d2h', 'warning'],
])
step('62.4', 'Re-import the alert rules on a rebuilt Grafana',
     'The export format is the provisioning file format. Either drop it into Grafana\'s alerting provisioning directory (rules become read-only in the UI) or post each rule through the API (editable). The lab created them through the API.',
     [('option A: file provisioning', r"""
sudo install -d -m 0755 /opt/monitoring/grafana/provisioning/alerting
sudo install -m 0644 configs/monitoring/grafana-alerts/platform-folder-rules.json /opt/monitoring/grafana/provisioning/alerting/platform-rules.json
# contact-points.json: replace <ALERT_EMAIL> first; notification-policies.json as is
sudo docker restart grafana            # provisioning is read at start
"""), ('option B: API, one rule at a time (keeps the uid, editable)', r"""
POST /api/folders {"uid":"platform","title":"Platform"}
# for each rule in the export: add "folderUID":"platform","ruleGroup":"<group name>" and POST it
POST /api/v1/provisioning/alert-rules          (header X-Disable-Provenance: true keeps it editable in the UI)
PUT  /api/v1/provisioning/folder/platform/rule-groups/<group>   {"interval":60}   # 1m evaluation like the lab
"""), ],
     check='<code>GET /api/prometheus/grafana/api/v1/rules?folder_uid=platform</code> lists every rule with <code>health=ok</code> and no <code>lastError</code>; then run 62.6.',
     note='The Prometheus data source uid must be the same (<code>P1809F7CD0C75ACF3</code> in the lab), or search-and-replace it in the export before import.')
step('62.5', 'Dashboards: export and re-import',
     'Four dashboards: <code>platform-chat-lake</code> ("Platform - Chat &amp; Lake health", folder Platform, 26 panels) and the three lake dashboards of 31.3. The export is the exact running JSON with <code>id</code> cleared, wrapped for the import API.',
     [('export (read-only)', r"""
GET /api/dashboards/uid/platform-chat-lake     -> configs/monitoring/dashboards/platform-chat-lake.json
GET /api/dashboards/uid/lake-siem              -> configs/monitoring/dashboards/lake-siem.json
GET /api/dashboards/uid/lake-network           -> configs/monitoring/dashboards/lake-network.json
GET /api/dashboards/uid/lake-ingest-health     -> configs/monitoring/dashboards/lake-ingest-health.json
# each file = {"dashboard": <json with id=null>, "folderUid": "<platform|data-lake>", "overwrite": true}
"""), ('import', r"""
export MSYS_NO_PATHCONV=1          # Git Bash would rewrite /api/... paths
POST /api/folders {"uid":"platform","title":"Platform"}      # and {"uid":"data-lake","title":"Data Lake"} (31.3)
POST /api/dashboards/db  <file>    # once per file; the lake dashboards need data source uid clickhouse-lake (31.2)
""")],
     check='Export done 2026-11-24 09:15Z (version 1 of each; 26 / 10 / 8 / 8 panels). After an import, open https://graph.int.example.internal/d/platform-chat-lake: every panel shows data (no image renderer on .80, so look in a browser).',
     nv=True,
     comment='Export proven (agent-s42); the import path has not been run on a rebuilt Grafana.')
step('62.6', 'Prove the routing with a temporary always-firing rule',
     'Grafana\'s Alertmanager refuses externally posted alerts (400), and the receiver test does not prove the route. A throwaway rule with the route\'s labels exercises the real path.',
     [r"""
POST /api/v1/provisioning/alert-rules
  folder Platform, group zz-routing-test, title "routing test - please ignore", expr vector(1), for 0s,
  labels {op: "1067", stack: "platform", severity: "info"}
# wait 1-2 min: Grafana AM shows the group with receiver "James email"; the relay log on the SMTP host shows status=sent
DELETE /api/v1/provisioning/alert-rules/<uid>       # the recipient also gets a "resolved" mail
"""],
     check='Lab 07:50Z: alert group <code>{alertname="OP1067 routing test - please ignore", grafana_folder="Platform", stack="platform"}</code> &rarr; receiver James email; relay log <code>client=prom.int.example.internal[10.1.0.80]</code> ... <code>status=sent</code> at 07:50:57Z; rule deleted afterwards.',
     nv=False)
end()

# ------------------------------------------------------------------ 63
section('s63', '63', 'HAProxy failover tuning (OP #1073)',
        '<b>Supersedes in step 9.10:</b> the line <code>timeout check 5s</code> in <code>defaults</code> (now overridden per backend) and the two <code>server ... check inter 3s fall 3 rise 2</code> lines in <code>backend owui_back</code>, and <code>timeout connect 5s</code> in <code>defaults</code> (now <code>2s</code>). Everything else in 9.10 is unchanged. With the old values a hard power-off of a node took about 13 s to drain (Drill C, 15.6).')
step('63.1', 'Faster health checks and passive error detection in backend owui_back',
     'Probe every 1 s (500 ms while a server is changing state, 2 s while down), mark down after 2 failed checks and up only after 3 passes; a 2 s check timeout; and 2 consecutive connection errors on <b>live traffic</b> mark a server down at once (<code>observe layer4</code>), without waiting for the next check.',
     [('/etc/haproxy/haproxy.cfg on A and B, section defaults: change the timeout connect line (was 5s) to', r"""
    timeout connect 2s  # OP #1073: LAN backends; a powered-off node fails over after 2 s, not 5 s
"""), ('/etc/haproxy/haproxy.cfg on A and B: replace the two server lines of backend owui_back with', r"""
    # OP #1073 (2026-11-24): faster failover. Was inter 3s fall 3 + timeout check 5s (~13 s measured on a hard power-off).
    # Now: probe every 1s (500ms while changing state), down after 2 failures, up after 3 passes, check timeout 2s,
    # and 2 consecutive connection errors on live traffic mark a server down immediately (observe layer4).
    timeout check 2s
    default-server inter 1s fastinter 500ms downinter 2s fall 2 rise 3 observe layer4 error-limit 2 on-error mark-down
    server owui-a 10.1.0.166:8080 cookie owui-a check
    server owui-b 10.1.0.167:8080 cookie owui-b check
"""), ('apply: one node at a time, reload (never restart)', r"""
sudo cp -p /etc/haproxy/haproxy.cfg /etc/haproxy/haproxy.cfg.pre-1073
# edit (lab: a small script that asserts the two old lines exist exactly once and writes haproxy.cfg.new)
sudo haproxy -c -f /etc/haproxy/haproxy.cfg.new && sudo install -m 0644 -o root -g root /etc/haproxy/haproxy.cfg.new /etc/haproxy/haproxy.cfg
sudo systemctl reload haproxy
echo "show servers state owui_back" | sudo socat stdio /run/haproxy/admin.sock     # both servers state 2 (UP)
"""), ('kill test (VIP watcher from 5.6 step 2 on an observer host, then on the node NOT holding the VIP)', r"""
sudo docker kill open-webui            # or: systemctl kill -s KILL open-webui
journalctl -u haproxy -f | grep -E 'is (DOWN|UP)'      # on the VIP holder
sudo systemctl start open-webui        # then wait for /ready
""")],
     check='Verified (owui-a live file re-read read-only 2026-11-24 during integration: the <code>timeout connect 2s</code> line in <code>defaults</code> and exactly the backend block above; <code>timeout check 5s</code> stays in <code>defaults</code> and is overridden by the per-backend <code>timeout check 2s</code>; <code>Configuration file is valid</code>). Kill test 2026-11-24 after the reload at 08:59:43Z: Open WebUI on owui-b killed while the VIP was probed every 0.5 s: <b>0 of 120 requests failed</b>. haproxy on owui-a: <code>owui-b is DOWN, reason: Layer4 connection problem, "Connection refused", check duration 1ms</code> (09:00:27Z and, on a second run, 09:04:56Z) and <code>is UP, Layer7 check passed, code 200</code> 41 s / 27 s later (restart + /ready + 3 passes).',
     nv=False,
     note='The <code>/ready</code> check and cookie stickiness from 9.10 are unchanged. <code>fall 2</code> at <code>inter 1s</code> also means two slow <code>/ready</code> answers (over 2 s, e.g. a node under heavy load) take a node out; watch the 62.3 haproxy alerts after the change.')
step('63.2', 'Measure the hard power-off case again (Drill C with the new values)',
     'The kill test proves the passive and the active check on a refused connection. A powered-off node gives no RST: haproxy must time out instead (Layer4 timeout after <code>timeout check 2s</code>, twice). Expected drain: about 3-5 s instead of about 13 s.',
     [r"""
# as 15.6: VIP watcher on the observer, then hard power-off of the node that does NOT hold the VIP
govc vm.power -off -force owui-b
journalctl -u haproxy | grep 'owui-b is DOWN'        # on owui-a: "Layer4 timeout, check duration: 1002ms"
govc vm.power -on owui-b                              # then wait for /ready and "is UP"
"""],
     check='Verified 2026-11-24: hard vSphere power-off of owui-b at <b>09:06:55Z</b> with probes pinned to owui-b (sticky cookie) every 0.25 s through the VIP: <b>1 of 160 requests failed</b>; the worst single-request stall was about 3-6 s (with the old values: about 13 s of failures, Drill C in 15.6). owui-a logged <code>owui-b is DOWN, reason: Layer4 timeout, check duration: 1002ms</code> at 09:07:00Z. owui-b was powered on again and rejoined haproxy <code>UP</code> at <b>09:14:39Z</b>.',
     nv=False)
end()

# ------------------------------------------------------------------ 64
section('s64', '64', 'OS patching of the HA nodes (cross-reference)',
        'Already complete in <b>step 5.6</b> (needrestart <code>$nrconf{restart} = \'l\'</code> list-only in <code>/etc/needrestart/conf.d/90-owui.conf</code>; staggered, non-persistent <code>apt-daily-upgrade.timer</code> drop-ins owui-a 03:30, owui-b 04:30, owui-db 05:30 America/Denver with <code>RandomizedDelaySec=0</code> and <code>Persistent=false</code>; the Perl check that prints <code>mode=l</code>; the VIP watcher; order B, A, DB) and repeated as the routine procedure in <b>step 17.3</b>. Nothing was changed after the cutover, so nothing is repeated here. The same two drop-ins apply to chdl-1 with its own time slot (23.4). The monthly patch run must still patch A and B one at a time and never while a drill (67.6) is running.')
end()

# ------------------------------------------------------------------ 65
section('s65', '65', 'Security hygiene done after the cutover',
        'Four classes of leak were found while building the monitoring and fixed the same day (OP #1067, approved by James). Each is written as the rule to follow on a rebuild, then how it was done. No secret value appears in any step; checks compare 12-character sha256 fingerprints or use <code>grep -F -f &lt;root-only tmpfs file&gt;</code> that prints paths only.')
step('65.1', 'No tokens in git remote URLs: use a credential helper',
     'A token in <code>https://oauth2:glpat-...@host/...</code> is printed by every <code>git remote -v</code> and copied into every transcript. Store the URL without a token and let a helper fetch the credential from the secret manager at push time.',
     [r"""
git remote -v | grep -E '//[^/]*@' && echo "TOKEN IN URL"          # find
# sweep the box: every .git/config, .git-credentials, .netrc for 'glpat-' (print paths only)
git remote set-url origin https://git.int.example.internal/<group>/<project>.git
git config credential.helper ""                                     # reset inherited helpers for this repo
git config --add credential.helper "!python3 <path>/gl_api.py"      # lab helper: reads Vault creds/apps/gitlab/devnet#api_key
GIT_TRACE=1 git push --dry-run origin HEAD:refs/heads/authprobe     # proves the helper authenticates; nothing is pushed
# then revoke the exposed token (admin API; the self-revoke endpoint returned 404 on GitLab 19.5.8):
DELETE /api/v4/personal_access_tokens/<id>          -> 204 ; GET .../<id> shows revoked=true
"""],
     check='Lab: PAT id 3 (<code>claude_admin</code>, scope api) found in one repo config, consumers checked (Vault, all CI variables at instance/group/project level, local configs: none), remote switched, dry-run push authenticated through the helper, token revoked (<code>revoked=true</code>, 0 active PATs for the user). A second repo held an already-revoked root token and was cleaned the same way; 0 <code>glpat-</code> strings remain.',
     nv=False)
step('65.2', 'No secrets on command lines: LoadCredential plus an @file argument',
     'Anything in argv is readable by every local user through <code>ps</code>, lands in the journal, and is stored by EDR process inventories. kafka_exporter 1.9.0 has no password-file flag, but its argument parser (kingpin) expands <code>@file</code>; systemd <code>LoadCredential</code> copies a root-only file into a directory only that service can read.',
     [('/etc/kafka-exporter/sasl.args  (root:root 0600, directory 0700) - one line, written from stdin', r"""
--sasl.password=<secret: Vault secret/kafka-sasl/svc-kafka-exporter#password>
"""), ('/etc/systemd/system/kafka-exporter.service.d/1067-sasl-credential.conf  (root:root 0644)', r"""
# OP #1067: keep the SASL password off the command line (ps). kingpin expands @file into arguments;
# systemd copies the root-only file into the service's private credentials dir (%d).
[Service]
LoadCredential=sasl-args:/etc/kafka-exporter/sasl.args
ExecStart=
ExecStart=/opt/kafka-exporter/kafka_exporter $KAFKA_EXPORTER_OPTS @%d/sasl-args
"""), r"""
# remove --sasl.password=... from KAFKA_EXPORTER_OPTS in /etc/default/kafka-exporter; shred any backup that still holds it
sudo systemctl daemon-reload && sudo systemctl restart kafka-exporter
ps -o args= -C kafka_exporter | grep -c sasl.password          # 0
curl -s http://localhost:9308/metrics | grep '^kafka_brokers'  # 3
"""],
     check='Verified (ksec2, read-only 09:12Z): drop-in as above, <code>/etc/kafka-exporter</code> root 700, <code>sasl.args</code> root 600, <code>/etc/default/kafka-exporter</code> holds no credential. At the change: argv ends <code>--sasl.username=svc-kafka-exporter @/run/credentials/kafka-exporter.service/sasl-args</code>, <code>kafka_brokers 3</code>, 68 topic-offset series.',
     nv=False,
     note='Use the same pattern for any daemon that only takes a secret as a flag. The standby exporters on ksec1 and ksec3 use the same pattern since OP #1088: same drop-in and <code>sasl.args</code> (sha256 equal to ksec2’s and to Vault v3), the dead password removed from <code>/etc/default/kafka-exporter</code>, units left disabled and stopped. A 15 s test run of each (transient unit, same files) reported <code>kafka_brokers 3</code>. Vault versions 1 and 2 of <code>secret/kafka-sasl/svc-kafka-exporter</code> are destroyed; only v3 is readable.')
step('65.3', 'Rotate a SCRAM password on KSEC (procedure)',
     'Order matters: prove the test harness with the current password, write the new value to the secret manager first, change the broker credential, update the one consumer, then prove old refused and new accepted. No broker restart.',
     [r"""
# 0. control: auth test with the CURRENT password (proves the harness before anything changes)
# 1. secret manager: new 40-char [A-Za-z0-9] value, check-and-set on the current version, keep the other fields
vault kv put -cas=<current version> secret/kafka-sasl/<user> password=- ...           # value from stdin
# 2. ksec1, admin client rendered from Vault secret/kafka-sasl/kafka-admin into /run/<dir>/admin.properties (root 0600, tmpfs)
/opt/kafka/4.4.0/bin/kafka-configs.sh --bootstrap-server ksec1.int.example.internal:9094 --command-config /run/<dir>/admin.properties \
  --alter --entity-type users --entity-name <user> --add-config 'SCRAM-SHA-512=[iterations=8192,password=<from stdin, in the script>]'
#    (--add-config-file failed on 4.4.0; the --add-config argv is visible for a moment: run it only with process inventory off, 65.6)
/opt/kafka/4.4.0/bin/kafka-configs.sh ... --describe --entity-type users --entity-name <user>     # SCRAM-SHA-512=iterations=8192
# 3. consumer: rewrite its credential file atomically (mktemp in the same dir, 0600), restart that one service
# 4. OLD password once -> SaslAuthenticationException ; NEW password -> topics listed
# 5. shred /run/<dir>; destroy the old secret version if no history is wanted:
vault kv destroy -versions=<old> secret/kafka-sasl/<user>
"""],
     check='Lab (svc-kafka-exporter, Kafka 4.4.0): Vault v2 &rarr; v3 (fingerprint matched), broker <code>Completed updating config</code>, exporter restarted only, old password <b>refused</b> (<code>invalid credentials with SASL mechanism SCRAM-SHA-512</code>), new accepted; Prometheus <code>up{job="kafka-ksec-exporter"}</code> 1; Vault v2 destroyed.',
     nv=False,
     note='<b>Gotcha:</b> Python text-mode stdin on Windows turns <code>\\n</code> into <code>\\r\\n</code>; the first render put a CR into the JAAS line ("JAAS config entry not terminated by semi-colon"). The control test caught it before any change. Use binary stdin and strip <code>\\r</code> in the scripts (<code>${PW%$\'\\r\'}</code>).')
step('65.4', 'No plaintext cluster.secrets on the brokers',
     'The KSEC installer left <code>/home/claude_admin/kafka-deploy/cluster.secrets</code> (keystore, truststore, admin and four service passwords) on all three brokers. Every value was already in Vault; the only reader is the one-time installer. It was removed after a consumer check.',
     [r"""
# per broker: confirm every key's value is in the secret manager (hash compare, prints MATCH/NOT-IN-VAULT only)
# confirm no reader: systemd units/EnvironmentFiles, cron, grep -rlF cluster.secrets /etc /opt /usr/local /srv, lsof
F=/home/claude_admin/kafka-deploy/cluster.secrets; sudo lsof "$F" && exit 1; sudo shred -u "$F"; ls -l "$F"
"""],
     check='Lab: all 7 keys matched Vault (<code>secret/kafka-sasl/{keystore,kafka-admin,svc-broker,svc-nifi-kafka,svc-topic-manager,svc-kafka-exporter}</code>); file shredded on ksec1-3 ("No such file or directory"). <code>/opt/kafka/4.4.0/config/kraft/server.properties</code> (kafka 0640) keeps its 3 ssl passwords because the broker reads it.',
     nv=False)
step('65.5', 'On a broker rebuild: render cluster.secrets from the secret manager into tmpfs, then shred it',
     '<code>Setup-kafka-saslssl.sh</code> still expects the file. Give it one for the duration of the install only.',
     [r"""
sudo install -d -m 0700 -o claude_admin /run/kafka-build
# write /run/kafka-build/cluster.secrets (0600) from the secret manager, one KEY=value per line, values on stdin only:
#   KEYSTORE_PASSWORD, TRUSTSTORE_PASSWORD  <- secret/kafka-sasl/keystore#keystore_pw, #truststore_pw
#   SCRAM_ADMIN_PASSWORD                    <- secret/kafka-sasl/kafka-admin#password
#   SCRAM_PW_svc_broker / _svc_nifi_kafka / _svc_topic_manager / _svc_kafka_exporter <- secret/kafka-sasl/<svc-...>#password
ln -sf /run/kafka-build/cluster.secrets ~/kafka-deploy/cluster.secrets
./Setup-kafka-saslssl.sh ...
shred -u /run/kafka-build/cluster.secrets; rm -f ~/kafka-deploy/cluster.secrets
"""],
     check='After the install no file under <code>/home</code>, <code>/root</code> or <code>/opt/kafka</code> other than the broker\'s own <code>server.properties</code> contains a secret value (<code>grep -rlsF -f &lt;values file in tmpfs&gt;</code> prints nothing).',
     nv=True,
     comment='Not exercised: no broker rebuild since the file was removed.')
step('65.6', 'Wazuh: no process inventory fleet-wide (syscollector processes=no)',
     'syscollector stores the full argv of every process, so any secret ever passed on a command line ends up in the Wazuh manager and indexer. Nothing in the ruleset or vulnerability detection uses process data. Set it in the shared group config (full blocks, so the result does not depend on merge order) and on the manager.',
     [('/var/ossec/etc/shared/default/agent.conf (same for every other group, lab: Ubuntu)  (wazuh:wazuh 0660)', r"""
<agent_config os="Linux">
    <wodle name="syscollector">
      <disabled>no</disabled>
      <interval>1h</interval>
      <scan_on_start>yes</scan_on_start>
      <hardware>yes</hardware>
      <os>yes</os>
      <network>yes</network>
      <packages>yes</packages>
      <ports all="yes">yes</ports>
      <processes>no</processes>
      <users>yes</users>
      <groups>yes</groups>
      <services>yes</services>
      <browser_extensions>yes</browser_extensions>
      <synchronization>
        <max_eps>10</max_eps>
      </synchronization>
    </wodle>
</agent_config>

<agent_config os="Windows">
    <!-- identical block plus <hotfixes>yes</hotfixes> -->
</agent_config>
"""), ('manager', r"""
# backups OUTSIDE shared/<group>/ (anything in that dir is distributed to agents in merged.mg)
sudo /var/ossec/bin/verify-agent-conf -f /var/ossec/etc/shared/default/agent.conf     # OK (warning: hotfixes is Windows-only)
sudo sed -n '/<wodle name="syscollector">/,/<\/wodle>/p' /var/ossec/etc/ossec.conf     # set <processes>no</processes>
sudo /var/ossec/bin/wazuh-analysisd -t && sudo systemctl restart wazuh-manager
# agents restart their wazuh-agent service once when they receive merged.mg (auto_restart default); hosts do not reboot
GET /agents?select=group_config_status        # all synced
GET /agents/<id>/config/wmodules/wmodules     # processes: "no"
"""), ],
     check='Verified (wazuh-1 read-only 09:13Z): the shared <code>default/agent.conf</code> holds both blocks with <code>&lt;processes&gt;no&lt;/processes&gt;</code>; manager <code>ossec.conf</code> line 93 <code>&lt;processes&gt;no&lt;/processes&gt;</code>. At the change: 54 agents synced, live config <code>processes: "no"</code> on ubuntu, rhel and windows samples; wazuh-alerts kept growing; Vector &rarr; KSEC kept counting.',
     nv=False,
     note='Consequence: the dashboard view IT Hygiene &gt; Processes is empty fleet-wide (intended).')
step('65.7', 'Purging a value that already leaked (Wazuh stores, journald) and the vacuum gotcha',
     'Rotating makes a leaked value useless; purging removes the copies. Find every copy by value (never print it), then clean each store with its own tool.',
     [r"""
# hold the old value only in a root 0600 tmpfs file (/run/<dir>/old); every search prints paths or counts only
sudo grep -rlsaF -f /run/<dir>/old /var/ossec /var/lib/wazuh-indexer /var/log /etc /var/lib/vector /tmp
# Wazuh: per-agent DB rows clear when agents restart with processes=no; vacuum the DB that still holds free pages
sudo /var/ossec/bin/wazuh-db ... ; echo 'agent <id> vacuum' | <wazuh-db socket client>
# indexer: DELETE wazuh-states-inventory-processes-<manager>  (re-created empty by the connector)
# connector queue /var/ossec/queue/indexer/db/wazuh-states-inventory-processes-<manager>/: stop manager, shred, start
# journald on the affected host:
sudo journalctl --rotate
sudo journalctl -D /var/log/journal/<machine-id>/ --vacuum-time=<minutes since the leak>min
for f in /var/log/journal/*/*.journal; do sudo journalctl --file "$f" -o export | grep -caF -f /run/<dir>/old; done   # 0 everywhere
shred -u /run/<dir>/old
"""],
     check='Lab: indexer index of 13,976 docs deleted and re-created empty; wazuh-db 0 process rows across 55 agent DBs; wazuh-1 and ksec2 re-sweeps 0 files; every remaining ksec2 journal file 0 matches (decompressed export; a raw grep misses compressed fields).',
     nv=False,
     note='<b>Gotcha:</b> <code>--vacuum-time</code> judges an archived journal file by its <b>first</b> entry, not its last. The file that <code>--rotate</code> just closed started before the cutoff, so it was deleted too: ksec2\'s local journal now starts at 08:41:45Z and the 08:03-08:41 entries (including the change\'s own sudo records) are gone locally. Copies already forwarded (Wazuh, Graylog) are unaffected. If you need the recent entries, export them first. A stale old machine-id directory is not removed by vacuum and needs <code>rm</code>. Not purged: Graylog copies of the old command line.')
step('65.8', 'Monitoring host: the Aria exporter password lives in a root 0600 env file, not in docker-compose.yml (OP #1076)',
     'The compose file is 0644 and gets copied into backups and exports, so no secret belongs in it. The <code>aria-exporter</code> service reads <code>ARIA_PASSWORD</code> from an <code>env_file</code> that only root can read. This moves the value; it does not rotate it.',
     [r"""
cd /opt/monitoring && sudo cp -p docker-compose.yml docker-compose.yml.pre-1076 && sudo chmod 0600 docker-compose.yml.pre-1076   # the backup still holds the value
sudo install -d -m 0700 -o root -g root /opt/monitoring/secrets
# write the value from the secret manager straight into the file (stdin, never argv, never echoed):
#   <secret: creds/apps/aria/svc-aria-exporter#password> | sudo sh -c 'umask 077; { echo "# aria-exporter (OP #1076)"; printf "ARIA_PASSWORD='"'"'%s'"'"'\n" "$(cat)"; } > /opt/monitoring/secrets/aria-exporter.env'
# single quotes: compose env files take a single-quoted value literally (the lab value contains '#', which would start a comment unquoted)
""", ('/opt/monitoring/secrets/aria-exporter.env  (root:root 0600)', r"""
# aria-exporter (OP #1076)
ARIA_PASSWORD='<secret: creds/apps/aria/svc-aria-exporter#password>'
"""), ('aria-exporter service in /opt/monitoring/docker-compose.yml (the ARIA_PASSWORD line is removed from environment:)', r"""
  aria-exporter:
    build: ./aria_exporter
    container_name: aria-exporter
    logging: *default-logging
    restart: unless-stopped
    env_file:
      - ./secrets/aria-exporter.env   # ARIA_PASSWORD, root 0600 (Vault creds/apps/aria/svc-aria-exporter#password)
    environment:
      - ARIA_HOST=https://10.1.0.11
      - ARIA_USERNAME=svc-aria-exporter
      - ARIA_VERIFY_SSL=false
      - SCRAPE_INTERVAL=30
"""), r"""
cd /opt/monitoring && sudo docker compose config --quiet && echo CONFIG_OK
# prove the resolved value is unchanged without printing it (compare with the secret manager's hash):
sudo docker compose config --format json | python3 -c 'import sys,json,hashlib;v=json.load(sys.stdin)["services"]["aria-exporter"]["environment"]["ARIA_PASSWORD"];print(hashlib.sha256(v.encode()).hexdigest()[:16])'
sudo docker compose up -d --no-deps --force-recreate aria-exporter   # plain "up -d" is a no-op: the resolved config is identical
sudo docker logs aria-exporter 2>&1 | grep -v -i password | tail -3       # expect "Aria session authenticated"
sudo docker exec prometheus wget -qO- 'http://localhost:9090/api/v1/query?query=up%7Bjob%3D~%22.*aria.*%22%7D'
"""],
     check='Lab 2026-11-24: <code>docker compose config --quiet</code> passed; resolved value, container env and Vault <code>creds/apps/aria/svc-aria-exporter</code> v3 <code>password</code> share one sha256 prefix; after the force-recreate the log shows "Aria session authenticated", <code>up{job="aria-loginsight"}</code> and <code>up{job="aria-node"}</code> = 1, target <code>http://aria-exporter:9123/metrics</code> healthy, <code>aria_loginsight_scrape_age_seconds</code> 24.9. <code>secrets/</code> root 0700, the env file root 0600. Only aria-exporter was recreated. <code>prometheus.yml</code> (a single-file bind mount) was not touched.',
     note='Run compose with <code>sudo</code>: the env file is root-only, the same as <code>grafana.env</code>. <b>Still open (lab):</b> six older 0644 compose backups in <code>/opt/monitoring</code> (<code>.bak-2026-10-24</code>, <code>.bak-mp-float-20261012</code>, <code>.bak-op1067-logrot-*</code>, <code>.bak-op470</code>, <code>.before-smtp-op1055-*</code>, <code>.pre-1067-tune</code>) still contain an <code>ARIA_PASSWORD=</code> line. Make them 0600 or remove them.')
end()

# ------------------------------------------------------------------ 66
section('s66', '66', 'Inventory records: Registry, UniFi and DNS (checklist)',
        'Every record created for the chat HA stack and the lake, with the tool used. Check each line after a rebuild; a missing record is how an address gets handed out twice.')
table(['Where', 'Record', 'Value', 'How (lab)', 'State 2026-11-24 09:10Z'], [
    ['Codex Registry', 'systems 444 / 445 / 446', 'owui-a .166, owui-b .167, owui-db .168 (+ accounts 821-832)', '<code>codex_registry.py upsert systems --skill deploy-vm</code> (5.1, out/p2-henry-vms.md 6.7)', 'present, active'],
    ['Codex Registry', 'systems <b>447</b> <code>chat-vip</code>', 'kind other, category VIP, ip .169, fqdn chat.int.example.internal, hosted_on 444', 'upsert (queued for <code>notes</code>) then <code>registry.cli queue decide &lt;id&gt; --approve</code> on the Registry host; <code>fqdn</code> set after the DNS cutover', 'present, fqdn set'],
    ['Codex Registry', 'systems 453 <code>chdl-1</code>', '.170 (+ accounts 837-840)', 'upsert (23.x)', 'present, active'],
    ['Codex Registry', 'systems 390 <code>ollama-1</code>', 'role updated: sidecar ingress + ops-broker for the HA chat', 'upsert', 'present'],
    ['UniFi (DevNet net id 916bffb7-...)', 'fixed IP clients', 'VM-owui-a .166 (02:00:00:81:c4:0d), VM-owui-b .167 (02:00:00:81:35:14), VM-owui-db .168 (02:00:00:81:45:b5), chdl-1 .170', 'rest/user update: <code>use_fixedip</code>, <code>fixed_ip</code>, <code>network_id</code>, <code>name</code>; local API key Vault <code>creds/network/unifi#local_api_key</code>', 'set (out/p3-ops-decisions.md, dl-11)'],
    ['UniFi', 'client note on owui-a / owui-b', '"keepalived VRRP MASTER / BACKUP for Chat VIP 10.1.0.169"', 'note field only (no fake client for a VIP)', 'set'],
    ['UniFi (UDM static DNS)', 'chat.example.com', 'A 10.1.0.169 (record <CF_DNS_RECORD_ID>; was .44)', 'udm_api.py PUT at cutover (14.6)', 'resolves .169'],
    ['UniFi (UDM static DNS)', 'lake.example.com', 'A 10.1.0.170 (record 9aa6a0e7)', 'udm_api.py POST (33.2)', 'resolves .170'],
    ['AD DNS (DC1, replicated to DC2)', 'chat.int.example.internal', 'A 10.1.0.169 (was .44)', '<code>Set-DnsServerResourceRecord</code> at cutover, then clear caches on both DCs (14.6)', 'resolves .169'],
    ['AD DNS', 'owui-a/b/db.int, chdl-1.int (+PTR)', '.166/.167/.168/.170', '<code>Add-DnsServerResourceRecordA -CreatePtr</code> (5.3 / 23.5)', 'A + PTR present'],
    ['AD DNS', 'owui-sidecars.int, lake.int', 'A .44, A .170', '5.8, 33.1', 'present'],
    ['AD DNS', 'PTR for VIP .169', 'chat.int.example.internal (optional, 2e)', '<code>Add-DnsServerResourceRecordPtr</code>', '<b>not created</b> (NXDOMAIN)'],
])
step('66.1', 'Read-only check of every record',
     'Run after a rebuild and before any IP change. Query the DCs only after the UDM answers: a DC that asks too early caches a negative answer (seen for lake.example.com; fixed with the cache clear from 14.6).',
     [r"""
for h in chat-vip owui-a owui-b owui-db chdl-1 ollama-1; do python ~/.claude/bin/codex_registry.py get systems hostname=$h; done
for n in chat.int owui-sidecars.int lake.int chdl-1.int owui-a.int owui-b.int owui-db.int; do nslookup $n.example.com 10.1.0.5; done
for n in chat.example.com lake.example.com; do nslookup -type=A $n 10.1.2.1; done     # UDM (LAN resolver)
for ip in 166 167 168 169 170; do nslookup 10.1.0.$ip 10.1.0.5; done                   # PTRs
# UniFi: rest/user for each MAC -> use_fixedip True, fixed_ip, network_id = DevNet (read before and after any write)
"""],
     check='Verified 2026-11-24 09:10Z: Registry 447 chat-vip .169 fqdn chat.int.example.internal, 444/445/446/453/390 as in the table; chat.int &rarr; .169, owui-sidecars.int &rarr; .44, lake.int and chdl-1.int &rarr; .170, owui-a/b/db &rarr; .166/.167/.168; UDM chat.example.com &rarr; .169, lake.example.com &rarr; .170; PTR .166 owui-a, .170 chdl-1, .169 none.',
     nv=False,
     note='Both UDM split records are A-only: IPv6-preferring LAN clients get Cloudflare\'s AAAA and go through the tunnel instead (it still works). Add an AAAA override if that matters at your site.')
end()

# ------------------------------------------------------------------ 67
section('s67', '67', 'Day-2 operations runbook',
        'The recurring jobs, each as a short procedure that points at the detailed steps. Every job gets a ticket; every job that touches A or B runs with the VIP watcher (5.6 step 2) on an observer host.')
table(['Job', 'When', 'Procedure', 'Outage'], [
    ['Open WebUI upgrade', 'monthly vendor release, tag &ge; 2 weeks old', '67.1 (17.1-17.2)', 'short full outage (migrations)'],
    ['OS patching A, B, DB', 'unattended nightly (staggered) + monthly run', '5.6 / 17.3', 'none for A/B; about 24 s for the DB VM'],
    ['ClickHouse patch upgrade', 'per LTS patch (next: OP #1071, 2026-11-26)', '67.2 (36.5)', 'lake inserts paused, data buffered in KSEC'],
    ['Certificate renewal', '30 days before expiry (alert at 21 days)', '67.3 (4.6)', 'none (reload)'],
    ['New tool server', 'on request', '67.4', 'none'],
    ['New lake source', 'on request', '67.5 (36.1)', 'none'],
    ['Failover drills', 'quarterly and after any HA change', '67.6 (15.4-15.7, 63)', 'seconds, planned'],
    ['Restore drills', 'monthly and after every upgrade', '67.7 (16.3, 27.4)', 'none (scratch DB)'],
])
step('67.1', 'Upgrade Open WebUI: stop B, upgrade A, wait for /ready, then B',
     'Rules 2 and 3 (section 1): only A migrates, never two versions against one database. 17.1-17.2 hold the exact commands; this is the checklist around them.',
     [r"""
1. Ticket; read the release notes for migrations; tag pushed >= 2 weeks ago; pull + record the digest on A and B (17.1)
2. DB VM: systemctl start owui-pg-backup.service; LAST_STATUS status=ok and off-host verified (16.1)
3. Silence the owui-ha alerts for the window (Grafana silence on stack=owui-ha), start the VIP watcher
4. B: systemctl stop open-webui                     -> haproxy marks owui-b DOWN within ~2 s (63.1)
5. A and B: OWUI_IMAGE in /root/owui-ha.vars = new digest; re-render compose (9.5)
6. A: systemctl restart open-webui; until /ready = 200; curl /api/version     (users see an outage until here)
7. B: systemctl start open-webui; until /ready = 200; both backends UP in haproxy stats
8. 15.1-15.3 (sign-in both names, chat on every backend, tools, RAG, upload across nodes); remove the silence
9. Rollback = 18.2 (restore the pre-upgrade dump; reverting the image alone does not undo a migration)
"""],
     check='Both nodes report the new version; <code>alembic_version</code> advanced once; no IntegrityError in B\'s log; the 62.3 owui-ha rules return to Normal.',
     nv=True,
     comment='Same as 17.1/17.2, which are also NV: no new Open WebUI release has been applied in the lab yet.')
step('67.2', 'ClickHouse patch upgrade on chdl-1 (OP #1071 plan: 26.8.36.3 -> 26.8.45.6, Thursday 2026-11-26)',
     'A patch inside the 26.8 LTS line. KSEC buffers the lake while the NiFi sinks are stopped, so nothing is lost; one restart.',
     [r"""
1. Release >= 2 weeks old; read the changelog between the two versions
2. Fresh backup and verify it: systemctl start lake-backup.service; LAST_STATUS ok; off-host copy on TrueNAS2 read back (27.2)
3. Stop the NiFi sink branches of lake-security-v1 (ConsumeKafka -> PutClickHouse); sources keep publishing to KSEC
4. apt-mark unhold clickhouse-server clickhouse-client clickhouse-common-static
   apt-get install -y clickhouse-server=26.8.45.6 clickhouse-client=26.8.45.6 clickhouse-common-static=26.8.45.6   # (+ clickhouse-keeper if installed as a package)
   apt-mark hold clickhouse-server clickhouse-client clickhouse-common-static
   systemctl restart clickhouse-server
5. SELECT version();                                                      -- 26.8.45.6
   SELECT count() FROM system.replicas WHERE is_readonly;                  -- 0  (Keeper session OK)
   schema and users unchanged; an AD user signs in (25.2); grafana_ro and mcp_ro queries work
6. Start the sink branches; lake-nifi-* lag drains; DLQ 0 new; HOLD queues 0 (alerts p1065-*)
7. Grafana lake dashboards render; MCP list_databases/run_query from owui-a and owui-b (32.4)
8. Scratch restore test on the new version (27.4); update this guide's version pins (24.1)
"""],
     check='All checks in 5-8 pass; <code>p1067-ch-*</code>, <code>p1067-kafka-lake-lag</code> and <code>p1065-*</code> rules Normal; <code>apt-mark showhold</code> lists the three packages again.',
     nv=True,
     comment='Planned (OP #1071), not yet run.')
step('67.3', 'Certificate renewal (chat.int, chat public, sidecar ingress, lake)',
     'The 21-day alert (<code>p1067-cert-21d</code>) is the trigger; renew at 30 days. The front-end certificates must be identical on A and B because the VIP can land on either.',
     [r"""
1. New key + CSR on the host that uses it (4.1); never overwrite the live key: write to <name>.key.new
2. Sign on the internal CA with the SAN flag check (4.2); verify cert vs CSR public key
3. App nodes: install the same key + cert on B first (4.3), nginx -t && systemctl reload nginx, check B by its own IP with SNI;
   then A. Sidecar ingress (4.5) and lake (23.6, ClickHouse reloads certificates without restart) the same way
4. From PROM_IP: probe_ssl_earliest_cert_expiry for the probe now shows the new date; alert returns to Normal
5. Revoke the old certificate on the CA (certutil -revoke <serial> 4) once nothing serves it
"""],
     check='<code>openssl s_client -connect &lt;each node IP&gt;:443 -servername &lt;name&gt; | openssl x509 -noout -enddate -serial</code> shows the new certificate on A and B; the tunnel still verifies it (public site 200).',
     nv=True,
     comment='No renewal has been due yet (same as 4.6).')
step('67.4', 'Add a tool server behind the :8443 sidecar ingress',
     'Pattern used for every sidecar (8.1, lab examples /wazuh/, /ghidra/, /kali/, /clickhouse/ in 32.3): the service listens on 127.0.0.1 on the MCP VM, nginx publishes one location, the server-level allow list admits only owui-a and owui-b, and the bearer (if any) lives in the secret manager.',
     [r"""
1. Service on the MCP VM bound to 127.0.0.1:<port>, pinned image/version, secrets from the secret manager into a root 0600 env file
2. /etc/nginx/sites-available/owui-sidecars: backup OUTSIDE /etc/nginx, then add
     location /<name>/ {
         proxy_set_header Host 127.0.0.1:<port>;     # if the server enforces a loopback Host allow list
         proxy_set_header Origin "";
         proxy_read_timeout 120s;
         proxy_pass http://127.0.0.1:<port>/;
     }
   (no allow line needed: the server-level allow 10.1.0.166/.167; deny all applies)
3. nginx -t && systemctl reload nginx      # reload only: other sidecars keep serving; master PID unchanged
4. From owui-a AND owui-b: every existing location answers as in 12.1; the new one answers (401 without its bearer)
5. Open WebUI admin: add the connection (type, URL https://owui-sidecars.int.example.internal:8443/<name>/..., auth, access grants)
   - it lives in the shared DB, so both nodes see it; an OAuth MCP connection needs a restart of BOTH nodes (rule 4)
6. Prove a tool call from inside the open-webui container on A and on B (12.3)
7. REMOTE allow lists: if the new tool calls back into a service that filters by source IP (lab: Grafana .80 and SonarQube MCP),
   that service must allow BOTH node IPs .166 and .167 (13.13); a 403 from one node only = a missing allow entry
8. PPSM row (section 3), the guide file index, and copy the vhost to configs/ollama1/ (hashes must match)
"""],
     check='The tool lists and runs from both nodes; the other sidecars and the chat vhost answered the same before and after the reload.',
     nv=True,
     comment='Generic form of the proven 32.3/32.4 procedure.')
step('67.5', 'Add a lake source',
     'Full procedure in 36.1 (KSEC topic + SCRAM user + ACLs, ClickHouse DDL + grants, NiFi branch, proof). What the monitoring adds:',
     [r"""
1. 36.1 steps 1-6
2. Producer principal's secret: Vault creds/apps/kafka-ksec/datalake/<principal>; never on a command line (65.2)
3. If the new topic is a source topic, add it to the regex of rule p1065-source-stall (62.3) unless it may legitimately pause
4. A new consumer group lake-nifi-<name>: add it to rule p1067-kafka-lake-lag (regex lake-nifi-(siem|net|metrics|<name>))
5. Dashboard lake-ingest-health: the "rows per table" and "newest event" panels pick new tables up only if their queries list them
6. Re-export the changed rules and dashboards (62.3, 62.5)
"""],
     check='The new topic grows, its consumer lag stays near 0, rows arrive in ClickHouse, and the changed rules are Normal with the new series visible in their queries.',
     nv=True)
step('67.6', 'Failover drills (quarterly and after any HA change)',
     'Proves the drain and VIP move still work with the current haproxy/keepalived values. Run in a quiet window with the VIP watcher on an observer host, one drill at a time, and never during patching.',
     [r"""
Drill A (15.4)  kill Open WebUI on one node mid-answer       expect: 0 failed requests (63.1 kill test: 0/120)
Drill B (15.5)  stop keepalived on the VIP holder             expect: VIP on the peer within seconds, at most a request or two fail
Drill C (15.6)  hard power-off of a node                      expect: drain in ~3-5 s with 63.1 values (63.2)
Drill D (15.7)  DB VM reboot                                  expect: ~24 s full outage, both nodes ready within seconds of the DB
After each: both backends UP (haproxy stats), keepalived_master sum = 1, Grafana owui-ha rules Normal, a mail arrived for the critical ones
"""],
     check='Lab results to compare against: Drill A after 63.1: 0 of 120 failed; patch failover of owui-a: 2 of 878 failed (5.6); Drill D: about 24 s, 45 of 1111 failed (5.6, 15.7).',
     nv=False)
step('67.7', 'Restore drills (monthly and after every upgrade)',
     'A backup is only real once restored. Both restore tests restore into scratch targets and never touch production.',
     [r"""
chat:  16.3 restore-test.sh on owui-db  (latest owui-pg dump -> scratch database, row counts vs MANIFEST, pgvector index usable, drop scratch)
lake:  27.4 on chdl-1                   (latest lake backup -> scratch database, counts per table, drop scratch)
off-host: pull one archive back from TrueNAS2 with the READ-ONLY key and check its sha256 against SHA256SUMS
record: ticket note with the archive name, counts and duration; backup alerts (62.3 platform-1067) Normal
"""],
     check='Each restore reports the same row counts as the backup\'s manifest; off-host sha256 matches; <code>backup_last_success_timestamp_seconds</code> younger than 26 h for owui-pg-backup, owui-uploads-backup and lake-backup.',
     nv=False,
     note='Proven at build: 16.3 (scratch restore with the temporary canary) and 27.4. The monthly cadence itself is a process rule, not a timer.')
end()
