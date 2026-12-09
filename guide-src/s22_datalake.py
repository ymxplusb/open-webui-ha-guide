# Part "Data lake (ClickHouse + KSEC Kafka + NiFi)", sections 21-36. OpenProject #1065 (split from #1055). Exec'd by gen3.py
# just before the appendix (section 20), so the appendix stays last.
# Written 2026-11-24 for coordinator labadmin-7e from: briefs/dl-10-decisions.md, out/dl-rick-sources.md, out/dl-rick-design.md,
# out/dl-12-kafka.md, out/dl-13-nifi.md, configs/datalake/** (kafka, nifi incl. jolt + groovy, sql, config.d, users.d, access, vector).
# nv=False ONLY where an out/ report records the real run and its verification (today: section 28, KSEC, from out/dl-12-kafka.md).
# Also used (arrived while writing): out/dl-15-lake-publish.md (sections 33, 35), out/dl-16-grafana.md (31, 25), configs/datalake/grafana/*,
# configs/datalake/nifi/build-lake-security-v1.py (30).
# nv=False: 28.x (dl-12), 31.1-31.3 (dl-16), 33.1-33.5 (dl-15 + coordinator completion).
# 2026-11-24 seat t1y: sections 29-30 rewritten from out/dl-14-sources-nifi.md (nv=False except 29.4, rotation at 00:00 UTC).
# 2026-11-24 seat t1y: sections 23-27 and 32 rewritten from out/dl-11-chdl1.md (commands as run), nv=False where proven; 26.1b = MV DEFINER fix.

_DL_OUT = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'out')
_DL_REPORTS = [n for n in ('dl-11-chdl1.md', 'dl-12-kafka.md', 'dl-13-nifi.md', 'dl-14-sources-nifi.md',
                           'dl-15-lake-publish.md', 'dl-16-grafana.md') if _os.path.exists(_os.path.join(_DL_OUT, n))]

# ------------------------------------------------------------------ 21
section('s21', '21', 'Data lake: architecture and data flow',
        'This part adds a security data lake next to the chat service: one ClickHouse server (<code>chdl-1</code>) fed through the secured Kafka cluster <b>KSEC</b> and the existing NiFi cluster. Phase 1 is <b>security first</b>: Wazuh alerts, the Graylog security streams (Windows, Ubuntu, UniFi), UDM NetFlow and a small allowlist of UniFi metrics. It shares no host, database or DNS name with the Open WebUI stack in sections 0-20; the only shared component is the tool-host TLS ingress (8443), which gains one location for the ClickHouse MCP server (section 32).')
w('<div class="callout"><b>Status of this part (2026-11-24, OpenProject #1065).</b> '
  '<b>Built and verified in the lab:</b> chdl-1, ClickHouse, LDAP/RBAC, schema, backups with the TrueNAS2 off-host copy and restore, and query_log shipping (sections 23-27, 06:10-07:35 UTC, out/dl-11-chdl1.md; rollup views switched to DEFINER after the first NiFi inserts, 26.1b); the KSEC topics, SCRAM users and ACLs (section 28, 06:39-06:55 UTC); the Grafana plugin, data source and dashboards (section 31); the MCP server and its admin-only Open WebUI tool (section 32, out/dl-11-chdl1.md); the UDM LAN record, the tunnel-connector firewall rules, the tunnel route and CNAME, and the Cloudflare Access application for lake.example.com (section 33). '
  '<b>Built and running since 2026-11-24 06:59-07:46 UTC:</b> Vector on wazuh-1 and the NiFi group lake-security-v1, all three sources and all three ClickHouse sinks (sections 29-30, out/dl-14-sources-nifi.md). Wazuh log rotation (29.4) is still open. '
  '<b>Open:</b> the Access OTP prompt from a non-bypassed network (33.4). '
  '<b>Everything else is tagged <span class="nv">Not yet verified in lab</span></b>: it comes from the design (out/dl-rick-design.md, out/dl-rick-sources.md, out/dl-13-nifi.md) and the config files under <code>configs/datalake/</code>; where those files conflict with each other or with ClickHouse behaviour, the step says so. '
  'Source reports present when this part was generated: <code>' + ', '.join(_DL_REPORTS) + '</code>.</div>')
w(r'''<pre class="diagram">
 SOURCES                              TRANSPORT (KSEC, SASL_SSL 9094, SCRAM-SHA-512)          NORMALIZE              STORE / QUERY
 wazuh-1 .202.160                     ksec1-3 .202.121-.123  Kafka 4.4.0 KRaft, RF3, minISR2  nific1 .105 / nific2 .106  chdl-1 .202.170
   alerts.json --Vector-- svc-lake-wazuh --> lake.wazuh.alerts.v1   --+                     NiFi 2.12                 ClickHouse 26.8 LTS
 Graylog .202.12 (API pull by NiFi)                                    |                     group lake-security-v1    + Keeper (1 member)
   Windows / Ubuntu / Unifi Steam -- svc-lake-graylog --> lake.graylog.events.v1 --+--consume (svc-lake-nifi,       HTTPS 8443 JSONEachRow
   UDM NETFLOW STREAM ------------- svc-lake-graylog --> lake.unifi.flows.v1    --+   groups lake-nifi-*)  --Jolt--> siem.* net.* metrics.*
 Prometheus .202.80 (unpoller, pull by NiFi)                           |              --ValidateJson-->      ReplicatedMergeTree _local
   4 allowlisted metrics ---------- svc-lake-unifi --> lake.unifi.metrics.v1  --+              --InvokeHTTP-->       + Distributed (cluster lake)
                                                     lake.nifi.dlq.v1 (bad records, svc-lake-nifi)                   + hourly/daily rollup MVs
 READERS:  Grafana .202.80 (grafana_ro, native TLS 9440)   MCP on ollama-1 .44 via :8443/clickhouse/ (mcp_ro, read-only, admin-only in Open WebUI)
           People: Play UI https://lake.int.example.internal:8443/play (AD LDAP: CH-Lake-Admins / Analysts / ReadOnly)
                   https://lake.example.com (Cloudflare tunnel + Access: WAN bypass or e-mail OTP, then ClickHouse login)
 BACKUP:   chdl-1 BACKUP (zip) to local disk --rsync, rrsync write-only key--> TrueNAS2 .202.4 tank/lake-backups (read back with the read-only key)
</pre>''')
table(['Component', 'Where', 'Role', 'Identity it uses'], [
    ['Vector 0.61 (file source, Kafka sink)', 'wazuh-1 .202.160', 'Tails <code>/var/ossec/logs/alerts/alerts.json</code> only, forward from EOF; value = original Wazuh JSON, key = alert id', '<code>svc-lake-wazuh</code> (KSEC)'],
    ['NiFi group <code>lake-security-v1</code>', 'nific1 .105, nific2 .106 (NiFi 2.12.0; nific3 .107 is ZooKeeper only)', 'Pulls Graylog + Prometheus, publishes to KSEC; consumes KSEC, normalizes, inserts into ClickHouse', '<code>svc-lake-graylog</code>, <code>svc-lake-unifi</code>, <code>svc-lake-nifi</code> (KSEC); <code>ingest_nifi</code> (ClickHouse)'],
    ['KSEC', 'ksec1-3 .202.121-.123', 'Durable, authenticated, encrypted transport and short replay buffer (24 h - 7 d)', 'kafka-admin (operators only)'],
    ['ClickHouse server + embedded Keeper', 'chdl-1 .202.170', 'Storage, TTL retention, rollups, RBAC, LDAP to AD', 'local <code>lake_bootstrap</code> / <code>lake_admin</code> (loopback); <code>backup_job</code>, <code>audit_ship</code> (local jobs); AD users via LDAPS'],
    ['Grafana 13.3.1 + ClickHouse plugin 4.23.4', 'monitoring .202.80', 'Dashboards (native TLS 9440)', '<code>grafana_ro</code>'],
    ['mcp-clickhouse v0.7.0', 'ollama-1 .202.44 loopback :8000, exposed at <code>:8443/clickhouse</code>', 'Read-only SQL for Open WebUI admins', '<code>mcp_ro</code>'],
])
w('<h3 class="sub">Operating rules for the lake</h3>')
w('''<ol class="rules">
<li><b>Create topics before publishers.</b> KSEC auto-create is off. A <code>PublishKafka</code> started against a missing topic fails every record; never auto-terminate its <code>failure</code> relationship (a past auto-terminate lost ~102 events).</li>
<li><b>Insert into <code>*_local</code> tables, query the Distributed tables.</b> The rollup materialized views hang off the <code>_local</code> tables. Queries through <code>siem.ocsf_events</code>, <code>net.flows</code> and so on keep working unchanged when a second replica is added.</li>
<li><b>At-least-once, not exactly-once.</b> NiFi commits Kafka offsets when a record enters its queue, before ClickHouse accepts it, and the Graylog and Prometheus pulls re-pull a window that was not fully acknowledged. Every row carries a stable <code>event_id</code> / <code>sample_id</code>; reconcile duplicates before using counts as audit numbers.</li>
<li><b>No failure path is auto-terminated</b> anywhere in <code>lake-security-v1</code>. Bad records go to a visible quarantine queue and then to <code>lake.nifi.dlq.v1</code>.</li>
<li><b>Never touch existing NiFi groups</b> (including <code>sentinel</code>), the Wazuh manager, Filebeat or the Wazuh indexer, or Graylog outputs. The lake only reads from them.</li>
<li><b>No PII labels from UniFi.</b> MAC, IP, client name and OUI labels are never copied; clients become a keyed pseudonym (HMAC with a secret salt).</li>
<li><b>Secrets only on stdin or in sensitive NiFi parameters</b>, never in a file in source control, a command line, a URL or provenance.</li>
<li><b>Schema is code.</b> DDL and RBAC live in <code>configs/datalake/sql/</code> (GitLab); a change is a new numbered file, applied the same way on every replica.</li>
</ol>''')
end()

# ------------------------------------------------------------------ 22
section('s22', '22', 'Data lake: sizing and retention decisions',
        'James\'s decisions of 2026-11-24 (briefs/dl-10-decisions.md) on top of the measured source volumes (out/dl-rick-sources.md, read-only measurements 2026-11-24 ~04:50-05:00 UTC).')
table(['Decision', 'Value', 'Why / note'], [
    ['Scope, phase 1', 'Wazuh alerts; Graylog <code>Windows Stream</code>, <code>Ubuntu Stream</code>, <code>Unifi Steam</code> [sic]; <code>UDM NETFLOW STREAM</code>; 4 unpoller metrics', 'Security first. <b>Not</b> in scope: Wazuh archives (not enabled), Graylog VMware (~6 M msgs/day) and Default streams, Dell iDRAC.'],
    ['chdl-1 VM', '10.1.0.170, 8 vCPU / 32 GB RAM, 80 GB system + <b>750 GB data</b> VMDK on vsanDatastore, start on esxi-2, folder Database', 'The design draft proposed 12 vCPU / 64 GiB / 2 TiB for the full Graylog firehose; the narrowed scope fits 750 GB.'],
    ['Cluster layout', 'cluster <code>lake</code>, 1 shard, 1 replica; ReplicatedMergeTree + Distributed; Keeper embedded, 1 member', 'A second replica later is "new node + same DDL" (section 34). The single node and single Keeper are one failure domain today.'],
    ['Transport', 'KSEC (Kafka 4.4.0 KRaft, SASL_SSL, RF3 / min ISR 2)', 'SIEM data must be authenticated and encrypted in transit; the plaintext Jarvis cluster stays for its current workloads.'],
    ['ClickHouse version', '26.8.36.3 LTS (tagged 2026-10-26)', 'More than two weeks old at build; pinned and held.'],
])
w('<h3 class="sub">Retention</h3>')
table(['Data', 'ClickHouse table (insert / query)', 'ClickHouse TTL', 'KSEC topic retention'], [
    ['Wazuh alerts + Graylog security events', '<code>siem.ocsf_events_local</code> / <code>siem.ocsf_events</code>', '365 days raw', '72 h or 2 GiB per partition'],
    ['UDM NetFlow', '<code>net.flows_local</code> / <code>net.flows</code>', '180 days raw', '24 h or 512 MiB per partition'],
    ['UniFi metric samples (5 min)', '<code>metrics.unpoller_samples_local</code> / <code>metrics.unpoller_samples</code>', '90 days raw', '72 h or 512 MiB per partition'],
    ['Rollups: alerts per rule per hour, bytes per host per hour, top talkers per day, metrics per hour', '<code>siem.alerts_rule_hour</code>, <code>net.host_bytes_hour</code>, <code>net.top_talkers_day</code>, <code>metrics.unpoller_hour</code>', '1095 days (3 years)', 'n/a'],
    ['Bad records', 'n/a', 'n/a', '<code>lake.nifi.dlq.v1</code> 7 days'],
    ['<code>system.query_log</code>, <code>system.part_log</code>', 'system', '14 days', 'n/a'],
])
w('<h3 class="sub">Measured volumes and the disk budget</h3>')
table(['Source', 'Measured (2026-11-23/24)', 'Planning estimate in ClickHouse'], [
    ['Wazuh alerts', '645,609 alerts / 919 MB raw on 2026-11-23 (index 645,639 docs / 344.8 MB); growing ~50 k/day per day', '~0.65 M rows/day; 0.08-0.12 GB/day at 8-12x compression; 365 d = 28-42 GB (or 119-486 GB at a pessimistic 0.5-2 KiB per row)'],
    ['Graylog security streams', 'Unifi Steam 1,088,113; Windows 122,719; Ubuntu 105,290 messages / 24 h (sample sizes 796 / 1,969 / 969 B)', '~1.3 M rows/day, ~1.2 GB raw/day; 365 d roughly 35-55 GB compressed'],
    ['UDM NetFlow', '4,028 messages / 24 h (1,545 B average)', '&lt; 1 GB for 180 d at today\'s rate; grows by orders of magnitude if full flow export is enabled'],
    ['UniFi metrics', '19,474 active unpoller series at 30 s; phase 1 takes 4 allowlisted gauges at 5 min', 'a few hundred series x 288 samples/day; small. The full series set would be ~56 M rows/day: do not do that without a new decision.'],
])
p('<b>Gate before enabling the 365-day retention:</b> after 24 hours of real ingest, read compressed bytes per table from <code>system.parts</code> and project 365 d SIEM + 180 d flows + 90 d samples + 3 y rollups. The projection must stay under <b>~560 GB</b> (75 % of the 750 GB disk; the rest is merge and growth headroom). Over that: add disk or shrink scope with James\'s decision. KSEC worst case per broker is ~18.4 GiB (all 15 partitions at their caps), under 40 % of the 93 GB free on each broker.')
code(r"""
SELECT database, table, formatReadableSize(sum(data_compressed_bytes)) AS on_disk,
       sum(rows) AS rows, round(sum(data_compressed_bytes) / greatest(sum(rows), 1)) AS bytes_per_row
FROM system.parts WHERE active AND database IN ('siem','net','metrics')
GROUP BY database, table ORDER BY sum(data_compressed_bytes) DESC;
""", 'disk budget query (run after 24 h of real ingest)')
end()

# ------------------------------------------------------------------ 23
# Sections 23-27 rewritten 2026-11-24 by seat t1y from the real build (out/dl-11-chdl1.md, OP #1065): commands as run, secrets as <placeholders>.
section('s23', '23', 'Data lake: build chdl-1 (VM, data disk, baseline, certificate)',
        'Build it like the three Open WebUI VMs in section 5 (address checks 2.1, clone 5.1, guest customization 5.3, root filesystem 5.4, time 5.5, patch policy 5.6, fleet baseline 5.7). <b>Only the differences are listed here.</b> Built and verified 2026-11-24 06:10-07:35 UTC (seat t1y, out/dl-11-chdl1.md). Variables: <code>CHDL_HOST=chdl-1</code>, <code>CHDL_IP=10.1.0.170</code>, <code>LAKE_INT_FQDN=lake.int.example.internal</code>, <code>LAKE_PUBLIC_FQDN=lake.example.com</code>.')
step('23.1', 'Recheck the address immediately before the build',
     'The design run found .170 free, but that made it a candidate, not a reservation: DevNet DHCP spans .6-.254. Run the same four checks as 2.1, plus vCenter guest IPs in every power state.',
     [r"""
python ~/.claude/bin/codex_registry.py find systems '{"ip":"10.1.0.170"}'          # []
nslookup chdl-1.int.example.internal 10.1.0.5; nslookup 10.1.0.170 10.1.0.5   # NXDOMAIN both
nslookup lake.int.example.internal 10.1.0.5                                         # NXDOMAIN
ping -n 2 10.1.0.170; arp -a | grep 202.170                                         # no reply, no ARP entry
export MSYS_NO_PATHCONV=1; source ~/.govc-credentials
govc find / -type m -guest.ipAddress 10.1.0.170; govc vm.info chdl-1                # both empty
"""],
     check='All empty or NXDOMAIN, while a control (ollama-1 / .202.44) resolves. After the build, give chdl-1 a UniFi fixed IP (as run: UDM <code>rest/user</code> PUT with <code>use_fixedip=true</code>, <code>fixed_ip=10.1.0.170</code>, name <code>VM-chdl-1</code>).',
     nv=False)
step('23.2', 'Clone with a separate data disk on vSAN',
     'The data gets its own VMDK. The OS disk can then be rebuilt or grown on its own, and ClickHouse I/O is kept separate.',
     [('Git Bash on the admin workstation', r"""
export MSYS_NO_PATHCONV=1; source ~/.govc-credentials
govc vm.clone -vm=Ubuntu_24.04_Server -ds=vsanDatastore -folder=/example/vm/Database -host=/example/host/LabCluster/10.1.1.26 \
  -pool=/example/host/LabCluster/Resources -net='DevNet Data' -c=8 -m=32768 -on=false chdl-1
govc vm.disk.change -vm=chdl-1 -disk.label="Hard disk 1" -size=80G          # before first boot and before any snapshot
govc vm.disk.create -vm=chdl-1 -name=chdl-1/chdl-1-data -size=750G -ds=vsanDatastore
govc vm.customize -vm=chdl-1 -name=chdl-1 -domain=int.example.internal -ip=10.1.0.170 -netmask=255.255.255.0 \
  -gateway=10.1.0.1 -dns-server=10.1.0.5
govc vm.power -on chdl-1; govc vm.ip -wait=5m chdl-1
govc vm.info chdl-1 | grep -E 'Host:|IP address'
"""), ('on chdl-1: grow the root LV (5.4) and add DC2 + the search domain to netplan (the customization writes .5 only)', r"""
growpart /dev/sda 3; pvresize /dev/sda3; lvextend -l +100%FREE /dev/ubuntu-vg/ubuntu-lv; resize2fs /dev/ubuntu-vg/ubuntu-lv
vgs --units g -o vg_name,vg_size,vg_free; df -hT /                                       # vg_free 0, / 76G
cp -a /etc/netplan/99-netcfg-vmware.yaml /root/99-netcfg-vmware.yaml.pre-1065
# nameservers: addresses [10.1.0.5, 10.1.0.16], search [int.example.internal]
netplan apply; resolvectl status | grep -E 'DNS Servers|DNS Domain'
""")],
     check='vm-15548 in <code>/example/vm/Database</code>, IP .170. Disks are 80 GB and 750 GB. Root VG free is 0. Both DCs and the search domain show in resolvectl. <b>Placement as built:</b> DRS powered it on on <b>esxi-6 (.176.30)</b>, not esxi-2. esxi-2 would have gone from 68 % to ~93 % memory, so it was left there (coordinator agreed). esxi-6 also hosts ollama-1 (GPU passthrough: shut it down first for any esxi-6 maintenance mode) and owui-db. <b>vSAN:</b> the read-only placement query found <b>at least 8 chdl-1 components on esxi-7 (.176.31)</b>: 2 on root, 3 on the data disk, 2 on VM home, plus one more on Intel SSDSC2BP48 <code>naa.55cd2e404b6f845e</code>. That is the same accepted risk as owui-db: monitor, do not fix. The latency alert is in 23.4.',
     note='A DRS host rule does not keep vSAN components off esxi-7. If the placement becomes unacceptable, James decides between a storage policy that excludes those disk groups and faster storage.',
     nv=False)
step('23.3', 'Format and mount the data disk at /var/lib/clickhouse (before installing ClickHouse)',
     'XFS handles ClickHouse\'s large parallel merges well. <code>noatime</code> avoids a metadata write on every read. Mounting first means the package creates its directories on the data disk.',
     [('on chdl-1, as root', r"""
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT          # sdb 750G, no filesystem
test -z "$(lsblk -no FSTYPE /dev/sdb)" || { echo "disk already has a filesystem - stop"; exit 1; }
mkfs.xfs -L chdata /dev/sdb
install -d -m 0755 /var/lib/clickhouse
echo "UUID=$(blkid -s UUID -o value /dev/sdb) /var/lib/clickhouse xfs defaults,noatime 0 2" >> /etc/fstab
systemctl daemon-reload; mount /var/lib/clickhouse
findmnt -no SOURCE,FSTYPE,OPTIONS /var/lib/clickhouse; df -h /var/lib/clickhouse
""")],
     check='As built: <code>/dev/sdb xfs rw,noatime,…</code>, 750G (15G used after the install), mounted by UUID in fstab.',
     nv=False)
step('23.4', 'Patch policy and baseline: same as 5.6 and 5.7, with two differences',
     'On a fresh VM, unattended-upgrades started on first boot. needrestart then restarted <code>salt-minion</code> in the middle of the first baseline apply, and the canary job failed with "Minion did not return" (job 5233). Set needrestart to list-only and stagger the upgrade timer <b>before</b> the Salt press.',
     [('on chdl-1, as root', r"""
cat > /etc/needrestart/conf.d/90-list-only.conf <<'EOF'
# OP #1065: list only - never auto-restart services after upgrades (ClickHouse/Keeper/salt-minion restarts are planned).
$nrconf{restart} = "l";
EOF
install -d /etc/systemd/system/apt-daily-upgrade.timer.d
cat > /etc/systemd/system/apt-daily-upgrade.timer.d/10-stagger.conf <<'EOF'
[Timer]
OnCalendar=
OnCalendar=*-*-* 04:40
RandomizedDelaySec=20m
Persistent=true
EOF
systemctl daemon-reload; systemctl list-timers apt-daily-upgrade.timer --no-pager      # chdl-1 runs in Etc/UTC
"""), ('baseline as 5.7 with hostname chdl-1 / 10.1.0.170: the differences in what was run', r"""
DC1:  dns-ad-owui.ps1 chdl-1 10.1.0.170 (OTP on stdin)      -> A + PTR, computer CN=CHDL-1,OU=Ubuntu
chdl-1: join-ad.sh chdl-1 (OTP on stdin)                         -> adcli testjoin, AES, getent, allow/deny checks
chdl-1: enroll-ubuntu.sh chdl-1; SALT: salt-key -f chdl-1 (fingerprint equals the minion's) ; salt-key -a chdl-1 ; per-minion pillar (devnet)
GitLab project 57 (salt-system-baseline): pipeline 2637 at 4174adb
  deploy-canary TARGET_MINIONS=chdl-1      job 5238 (retry of 5233): 30/30 ok, 7 changed
  deploy-production TARGET_MINIONS=chdl-1  job 5234: 30/30 ok, 0 changed    <- second apply, zero change
  deploy-wazuh-canary TARGET_MINIONS=chdl-1 job 5235: 5/5 ok               -> Wazuh agent 054 Active
chdl-1: node_exporter; ufw 9100 from .80 ; nessus account (snoopy login + sudo rc 0)
monitoring .80: prometheus.yml += chdl-1:9100 (backup .pre-1065-<ts>), then see the note
Registry: systems chdl-1 -> 453 ; accounts claude_admin, codex_admin (agent), james (local), labadmin (ad)
"""), ('disk-latency alert (Grafana, as for owui-db)', r"""
rule fg58uzxhay8zkc  "chdl-1 disk write latency > 20 ms"  folder example Systems, group lake-1065, for 10m, receiver James email
expr: rate(node_disk_write_time_seconds_total{instance=~"chdl-1.*",device=~"sd[ab]"}[5m]) / rate(node_disk_writes_completed_total{...}[5m]) * 1000 > 20
""")],
     check='All of 5.7 passed: two applies with the second at 0 changed, Wazuh Active, Graylog probe arrived, Prometheus target up, scanner login and sudo OK, all four SSH identities OK. Write latency at build was sda 1.4 ms and sdb 3.9 ms.',
     note='<b>Planned patch window, as run 2026-11-24 07:52-07:56 UTC:</b> (1) told the NiFi owner to expect ~1-2 min of insert retries; (2) <code>systemctl start lake-backup.service</code> made a fresh verified backup (8.1 MB, off-host OK); (3) <code>apt-get upgrade</code> then <code>apt-get dist-upgrade</code> (simulated first: kernel only, nothing removed), both with <code>NEEDRESTART_MODE=l</code>. That applied 19 packages including kernel 6.8.0-151. The held ClickHouse packages stayed at 26.8.36.3, although 26.8.45.6 is offered: a ClickHouse upgrade is its own decision, after a backup and a two-week age check. (4) Reboot at 07:54:37; SSH was back at 07:55:15 and the first insert landed by 07:55. (5) Checks on chdl-1: version, 0 of 7 replicas read-only, replication queue 0, Keeper answers, count = uniqExact on every table, inserts at 0 errors, the 443 REDIRECT and all timers active. On the NiFi side: 11 ConnectException bulletins at 07:55:07-09, all retried through the penalised retry loop; DLQ 0 and the 4xx holds 0. <b>Prometheus gotcha:</b> <code>prometheus.yml</code> on .80 is a <b>single-file bind mount</b>. <code>sed -i</code> writes a new inode that the container never sees, and <code>promtool</code> inside the container validates the OLD file. Edit in place (or accept the new inode), check the host file with a throwaway <code>prom/prometheus</code> container running <code>promtool check config</code>, then <code>docker restart prometheus</code>. A reload is not enough.',
     nv=False)
step('23.5', 'DNS for the human name',
     'People and the tunnel use <code>lake.int</code>; services use <code>chdl-1.int</code>. When a second replica arrives, <code>lake.int</code> can move to a load balancer without touching clients that should stay pinned to one node. The A record has no PTR (the PTR stays chdl-1).',
     [('on DC1 (script copied over and run with -File; a one-line PowerShell over SSH failed on cmd quoting)', r"""
Add-DnsServerResourceRecordA -ZoneName int.example.internal -Name lake -IPv4Address 10.1.0.170
Resolve-DnsName lake.int.example.internal -Server 10.1.0.5; Resolve-DnsName lake.int.example.internal -Server 10.1.0.16
"""), ],
     check='lake.int and chdl-1.int both answer 10.1.0.170 from DC1 and DC2. If a workstation curl returns 000 right afterwards, it is caching the earlier NXDOMAIN: run <code>ipconfig /flushdns</code>.',
     nv=False)
step('23.6', 'Certificate with three SANs from the internal CA',
     'One certificate covers three names: the service name, the internal human name and the public name. The tunnel connects with SNI <code>lake.int</code>; the public name is included so the origin stays valid if the route is ever switched to it. Same method as 4.1-4.2. The key is generated on chdl-1 and never leaves it.',
     [('on chdl-1, as root', r"""
install -d -m 0750 -o root -g root /etc/clickhouse-server/tls
umask 077; openssl req -new -newkey rsa:2048 -nodes -keyout /etc/clickhouse-server/tls/server.key -out /root/chdl-1.csr \
  -subj "/CN=chdl-1.int.example.internal" \
  -addext "subjectAltName=DNS:chdl-1.int.example.internal,DNS:lake.int.example.internal,DNS:lake.example.com"
"""), ('on the CA (.202.6): sign-chdl.ps1 (checks EDITF_ATTRIBUTESUBJECTALTNAME2 first; removed afterwards)', r"""
certreq -submit -f -config 'CA\int-EXAMPLE-CA' -attrib "SAN:dns=chdl-1.int.example.internal&dns=lake.int.example.internal&dns=lake.example.com" C:\Temp\chdl-1-1065.csr C:\Temp\chdl-1-1065.cer
certutil -resubmit 249
certreq -f -config 'CA\int-EXAMPLE-CA' -retrieve 249 C:\Temp\chdl-1-1065.cer
"""), ('back on chdl-1', r"""
install -m 0644 chdl-1.crt /etc/clickhouse-server/tls/server.crt
install -m 0644 /usr/local/share/ca-certificates/clrootca.crt /etc/clickhouse-server/tls/int-EXAMPLE-CA.pem   # int-EXAMPLE-CA root
openssl x509 -in /etc/clickhouse-server/tls/server.crt -noout -subject -issuer -enddate -ext subjectAltName
diff <(openssl x509 -in /etc/clickhouse-server/tls/server.crt -pubkey -noout) <(openssl req -in /root/chdl-1.csr -pubkey -noout) && echo match
openssl verify -CAfile /etc/clickhouse-server/tls/int-EXAMPLE-CA.pem /etc/clickhouse-server/tls/server.crt
""")],
     check='As built: <b>RequestId 249</b>, issuer int-EXAMPLE-CA, exactly the three SANs, valid to 2027-11-24. <code>verify: OK</code>, key and certificate match, and Windows strict revocation checking (HTTP CDP) passes. Add the expiry to the cert-expiry monitoring (4.6).',
     nv=False)
end()

# ------------------------------------------------------------------ 24
section('s24', '24', 'Data lake: ClickHouse install, pin, configuration, Keeper and TLS',
        'Deployed files (no secrets): <code>configs/datalake/rendered-chdl-1/config.d/10-lake.xml</code>, <code>20-ldap.xml</code>, <code>client/10-tls.xml</code>, <code>users.d/10-bootstrap.xml.shape</code>. The <code>*.tmpl</code> files under <code>configs/datalake/</code> lacked four things that the server needed. The rendered files are the reference. <b>Only TLS listens on the network:</b> HTTPS 8443, native TLS 9440, interserver HTTPS 9010. Plaintext 8123, 9000, 9004 (MySQL) and 9005 (PostgreSQL) are removed.')
step('24.1', 'Install ClickHouse 26.8.36.3 LTS from the official apt repository, pinned and held',
     'The LTS channel only gets fixes. The exact version is pinned so an apt run can never change the server underneath the data.',
     [('on chdl-1, as root', r"""
curl -fsSL 'https://packages.clickhouse.com/rpm/lts/repodata/repomd.xml.key' | gpg --dearmor -o /usr/share/keyrings/clickhouse-keyring.gpg
gpg --show-keys /usr/share/keyrings/clickhouse-keyring.gpg            # 3A9EA119 ... 2B48D754
echo "deb [signed-by=/usr/share/keyrings/clickhouse-keyring.gpg arch=$(dpkg --print-architecture)] https://packages.clickhouse.com/deb lts main" \
  > /etc/apt/sources.list.d/clickhouse.list
apt-get update; apt-cache madison clickhouse-server | grep 26.8.36.3
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod 755 /usr/sbin/policy-rc.d       # do not start with the stock config
DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l apt-get install -y \
  clickhouse-common-static=26.8.36.3 clickhouse-server=26.8.36.3 clickhouse-client=26.8.36.3
rm -f /usr/sbin/policy-rc.d
apt-mark hold clickhouse-server clickhouse-client clickhouse-common-static
""")],
     check='<code>clickhouse-server --version</code> prints 26.8.36.3. <code>apt-mark showhold</code> lists the three packages, plus salt-common and salt-minion from the baseline. <code>/var/lib/clickhouse</code> is owned by clickhouse and sits on the XFS mount.',
     note='The stock <code>default</code> user has an empty password. 24.3 replaces it before the first network-facing start.',
     nv=False)
step('24.2', 'Install the server configuration (ports, TLS, interserver, Keeper, cluster, macros, logs, backup disk)',
     'One file holds every server-level choice. <b>Four differences from the template</b>, all needed: (a) <code>&lt;backups&gt;</code> allowlist, without which BACKUP is refused; (b) MySQL and PostgreSQL compatibility ports removed, because they are on by default and would listen in plaintext on the DevNet address; (c) <b><code>interserver_https_port</code> 9010 plus <code>interserver_http_host</code></b>; (d) <code>remote_servers replace="1"</code>, which drops the stock demo clusters. <b>Lesson for (c):</b> the build first removed <code>interserver_http_port</code> with no replacement. On the first insert, all 7 replicated tables went <code>is_readonly=1</code> and the insert hung until the async-insert timeout (120 s). A replicated table needs an interserver endpoint even with a single replica. 9010 stays closed in ufw until section 34.',
     [('/etc/clickhouse-server/config.d/10-lake.xml  (root:clickhouse 0640), as deployed', r"""
<clickhouse>
  <listen_host>127.0.0.1</listen_host>
  <listen_host>10.1.0.170</listen_host>
  <http_port remove="1"/>
  <tcp_port remove="1"/>
  <mysql_port remove="1"/>
  <postgresql_port remove="1"/>
  <interserver_http_port remove="1"/>
  <interserver_https_port>9010</interserver_https_port>
  <interserver_http_host>chdl-1.int.example.internal</interserver_http_host>
  <https_port>8443</https_port>
  <tcp_port_secure>9440</tcp_port_secure>
  <openSSL>
    <server><certificateFile>/etc/clickhouse-server/tls/server.crt</certificateFile><privateKeyFile>/etc/clickhouse-server/tls/server.key</privateKeyFile>
      <caConfig>/etc/clickhouse-server/tls/int-EXAMPLE-CA.pem</caConfig><verificationMode>none</verificationMode><loadDefaultCAFile>false</loadDefaultCAFile>
      <disableProtocols>sslv2,sslv3,tlsv1,tlsv1_1</disableProtocols><preferServerCiphers>true</preferServerCiphers></server>
    <client><caConfig>/etc/clickhouse-server/tls/int-EXAMPLE-CA.pem</caConfig><verificationMode>strict</verificationMode><loadDefaultCAFile>false</loadDefaultCAFile>
      <disableProtocols>sslv2,sslv3,tlsv1,tlsv1_1</disableProtocols></client>
  </openSSL>
  <keeper_server>
    <tcp_port>9181</tcp_port><server_id>1</server_id>
    <log_storage_path>/var/lib/clickhouse/coordination/log</log_storage_path>
    <snapshot_storage_path>/var/lib/clickhouse/coordination/snapshots</snapshot_storage_path>
    <coordination_settings><operation_timeout_ms>10000</operation_timeout_ms><session_timeout_ms>30000</session_timeout_ms></coordination_settings>
    <raft_configuration><server><id>1</id><hostname>chdl-1.int.example.internal</hostname><port>9234</port></server></raft_configuration>
  </keeper_server>
  <zookeeper><node><host>127.0.0.1</host><port>9181</port></node></zookeeper>
  <remote_servers replace="1">
    <lake><shard><internal_replication>true</internal_replication><replica><host>chdl-1.int.example.internal</host><port>9440</port><secure>1</secure></replica></shard></lake>
  </remote_servers>
  <macros><shard>01</shard><replica>chdl-1</replica></macros>
  <query_log><database>system</database><table>query_log</table><ttl>event_date + INTERVAL 14 DAY</ttl></query_log>
  <part_log><database>system</database><table>part_log</table><ttl>event_date + INTERVAL 14 DAY</ttl></part_log>
  <storage_configuration><disks><backup_local><type>local</type><path>/srv/clickhouse-backups/</path></backup_local></disks></storage_configuration>
  <backups><allowed_disk>backup_local</allowed_disk><allowed_path>/srv/clickhouse-backups/</allowed_path></backups>
</clickhouse>
"""), ('permissions and client trust', r"""
chown -R root:clickhouse /etc/clickhouse-server/tls; chmod 0750 /etc/clickhouse-server/tls
chown clickhouse:clickhouse /etc/clickhouse-server/tls/server.key; chmod 0400 /etc/clickhouse-server/tls/server.key
install -d -m 0750 -o clickhouse -g clickhouse /srv/clickhouse-backups
grep -nE '@[A-Z_]+@|CHDL_|_SHA256_HEX|AD_DN|DOMAIN\\' /etc/clickhouse-server/config.d/*.xml /etc/clickhouse-server/users.d/*.xml && echo "UNRENDERED TOKEN - stop"
# /etc/clickhouse-client/config.d/10-tls.xml (root 0644): the CLI verifies the server against int-EXAMPLE-CA
#   <clickhouse><openSSL><client><caConfig>/etc/clickhouse-server/tls/int-EXAMPLE-CA.pem</caConfig><verificationMode>strict</verificationMode>
#     <loadDefaultCAFile>false</loadDefaultCAFile></client></openSSL></clickhouse>
""")],
     check='The server starts in 24.4 with no <code>Exception</code> in <code>clickhouse-server.err.log</code>. The token grep prints nothing.',
     note='The local backups (<code>/srv/clickhouse-backups</code>) are on the 76 GB root filesystem with 7-day retention. That is fine at today\'s size; move it to the data disk or stream once the lake passes ~20 GB compressed (decide at the section 22 gate). Keeper 9181/9234 and interserver 9010 also bind to the DevNet address, and ufw keeps them closed.',
     nv=False)
step('24.3', 'Bootstrap users: lock the default user, create the local administrator',
     'The stock <code>default</code> user gets a random password that is hashed and then thrown away (nobody holds it), and loopback only. <code>lake_bootstrap</code> is the loopback-only account with access management. The secrets are made in Vault (create-only, cas=0) and hashed on the admin workstation. Only the hashes travel, on stdin.',
     [('admin workstation: scratch/t1y/chdl/ch_creds.py (Vault LDAP login, token revoked afterwards)', r"""
# 1. Vault creds/apps/clickhouse/chdl-1 (cas=0): lake_bootstrap, lake_admin, ingest_nifi, grafana_ro, mcp_ro = secrets.token_urlsafe(32)
#    later fields: backup_job, audit_ship, mcp_auth_token (Vault version 4 at the end of the build)
# 2. render users.d/10-bootstrap.xml with sha256 hashes only and send it ALONE on ssh stdin:
ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.170 \
  "sudo -n sh -c 'umask 027; cat > /etc/clickhouse-server/users.d/10-bootstrap.xml' && sudo -n chown root:clickhouse /etc/clickhouse-server/users.d/10-bootstrap.xml && sudo -n chmod 640 /etc/clickhouse-server/users.d/10-bootstrap.xml"   < rendered-xml
"""), ('shape of users.d/10-bootstrap.xml (configs/datalake/rendered-chdl-1/users.d/10-bootstrap.xml.shape)', r"""
<clickhouse><users>
  <default><password remove="1"/><password_sha256_hex><sha256 of a random 48-byte value, not stored></password_sha256_hex>
    <networks replace="1"><ip>127.0.0.1</ip><ip>::1</ip></networks></default>
  <lake_bootstrap><password_sha256_hex><sha256 of Vault #lake_bootstrap></password_sha256_hex><networks><ip>127.0.0.1</ip><ip>::1</ip></networks>
    <profile>default</profile><quota>default</quota><access_management>1</access_management><named_collection_control>1</named_collection_control></lake_bootstrap>
</users></clickhouse>
"""), ('running SQL as a Vault user from the workstation: scratch/t1y/chdl/lake_sql.py', r"""
# lake_sql.py <vault-field> <sql-file|->   sends the password as the FIRST stdin line, the SQL after it:
#   ssh chdl-1 'IFS= read -r CLICKHOUSE_PASSWORD; export CLICKHOUSE_PASSWORD;
#               clickhouse-client --secure --host chdl-1.int.example.internal --port 9440 --user <u> --multiquery'
python -I lake_sql.py lake_bootstrap ch/10-schema.sql
"""), ],
     check='The file is root:clickhouse 0640, holds two 64-hex hashes, and has no template token. No password is on a command line or in a file under source control.',
     nv=False)
step('24.4', 'First start and prove ports, TLS and Keeper',
     'Shows that only TLS ports face the network and that Keeper answers before any replicated table exists.',
     [('on chdl-1', r"""
systemctl enable --now clickhouse-server
ss -ltnp | grep -E 'clickhouse|:9181|:9234'      # 8443, 9440, 9010, 9181 on 127.0.0.1 + .170; 9234 on *; no 8123/9000/9004/9005/9009
openssl s_client -connect chdl-1.int.example.internal:8443 -servername lake.int.example.internal -CAfile /etc/clickhouse-server/tls/int-EXAMPLE-CA.pem </dev/null 2>/dev/null | grep -E 'Verify return code|subject='
curl -s --cacert /etc/clickhouse-server/tls/int-EXAMPLE-CA.pem https://chdl-1.int.example.internal:8443/ping          # Ok.
# as lake_bootstrap (lake_sql.py):
SELECT version(), getMacro('replica'), getMacro('shard');
SELECT name FROM system.zookeeper WHERE path = '/';
SELECT cluster, shard_num, replica_num, host_name, port, is_local FROM system.clusters WHERE cluster = 'lake';
"""), ('from the admin workstation', r"""
curl -s -o /dev/null -w '%{http_code}\n' --cacert int-EXAMPLE-CA.pem https://lake.int.example.internal:8443/play     # 200
"""), ],
     check='As run: version 26.8.36.3, replica chdl-1, shard 01, and Keeper answers. <code>lake</code> has one row with <code>is_local=1</code>. Both <code>Verify return code: 0 (ok)</code> and <code>Ok.</code> appear. The Play UI returns 200 on both <code>lake.int</code> and <code>chdl-1.int</code>.',
     nv=False)
step('24.5', 'Firewall (ufw) on chdl-1',
     'A second layer behind ClickHouse\'s own per-user host restrictions (25.4). Keeper and interserver ports stay closed.',
     [('on chdl-1, as root', r"""
ufw allow from 10.1.0.80 to any port 9100 proto tcp comment 'Prometheus node exporter'
for ip in 10.1.0.105 10.1.0.106 10.1.0.107; do
  ufw allow from $ip to any port 8443,9440 proto tcp comment 'nific -> clickhouse ingest (#1065)'; done
ufw allow from 10.1.0.80  to any port 8443,9440 proto tcp comment 'grafana -> clickhouse ro (#1065)'
ufw allow from 10.1.0.44  to any port 8443 proto tcp      comment 'ollama-1 mcp-clickhouse -> 8443 (#1065)'
ufw allow from 10.1.2.198  to any port 8443,9440 proto tcp comment 'admin workstation (#1065)'
ufw allow from 10.9.0.0/24   to any port 8443,9440 proto tcp comment 'admin VPN pool (#1065)'
# .84/.85 (cloudflared) -> 8443: added in 33.3
ufw status numbered
"""), ('443 without :8443 (added by the coordinator 2026-11-24): top of /etc/ufw/before.rules, then ufw reload', r"""
# OP #1065: let https://lake.example.com and lake.int work without :8443 (443 -> ClickHouse 8443; filter rules for 8443 then apply)
*nat
:PREROUTING ACCEPT [0:0]
-A PREROUTING -p tcp -d 10.1.0.170 --dport 443 -j REDIRECT --to-ports 8443
COMMIT
# check: iptables -t nat -S PREROUTING ; from the workstation curl https://lake.int.example.internal/play -> 200
""")],
     check='The REDIRECT happens in PREROUTING, before filtering, so the 8443 allow rules decide who can use 443 too; nothing new is opened. As run (live, 11 rules plus 22/tcp from the baseline): from owui-a, <code>8443</code>, <code>9181</code>, <code>9234</code> and <code>9010</code> are all blocked. From ollama-1, 8443 connects and 9440 is blocked. From the workstation, 8443 and 9440 connect.',
     nv=False)
end()

# ------------------------------------------------------------------ 25
section('s25', '25', 'Data lake: AD login, roles, quotas and service users',
        'People sign in with their AD account over LDAPS, and their AD groups decide their ClickHouse role. Services use local users with Vault passwords, fixed source addresses and read-only or insert-only roles. Deployed: <code>rendered-chdl-1/config.d/20-ldap.xml</code>, <code>rendered-chdl-1/sql/00-rbac.sql</code> (the template plus one line). The extra SQL below was run after it.')
step('25.1', 'AD groups',
     'AD group membership is the only thing an administrator changes to give or take access (section 36).',
     [('on DC1: ad-lake-groups.ps1 (copied over, run with -File, deleted)', r"""
foreach ($g in 'CH-Lake-Admins','CH-Lake-Analysts','CH-Lake-ReadOnly') {
  if (-not (Get-ADGroup -Filter "Name -eq '$g'")) {
    New-ADGroup -Name $g -GroupScope Global -GroupCategory Security -Path 'OU=EXAMPLE,DC=int,DC=example,DC=internal' -Description 'ClickHouse lake role (#1065)'
  }
}
Add-ADGroupMember -Identity CH-Lake-Admins -Members labadmin
Get-ADGroupMember CH-Lake-Admins | Select-Object SamAccountName
""")],
     check='All three groups exist in OU=EXAMPLE, and labadmin is a direct member of CH-Lake-Admins.',
     note='Role mapping matches <b>direct</b> membership only (filter <code>member={user_dn}</code>). A nested group does not grant a role.',
     nv=False)
step('25.2', 'LDAPS directory with group-to-role mapping',
     'ClickHouse binds as the user over LDAPS with the UPN (no service bind account), finds the user\'s DN, then reads the user\'s groups whose CN starts with <code>CH-Lake-</code> and strips that prefix: <code>CH-Lake-Admins</code> &rarr; role <code>Admins</code>. <b>Two template fixes:</b> (a) the template\'s <code>DOMAIN\\{user}</code> bind becomes the UPN <code>{user_name}@int.example.internal</code>, and the DN is detected by <code>userPrincipalName={bind_dn}</code>; (b) two <code>&lt;ldap&gt;</code> entries under <code>user_directories</code> collide (same type, same key), so there is one directory. <b>DC failover</b> (added 2026-11-24): the server <code>host</code> is the AD domain name <code>int.example.internal</code>, which resolves to every DC (.5 and .16). Both DC certificates carry it as a SAN, so TLS verification still passes, and libldap moves to the next address when one fails. A new DC joins automatically when it registers the domain A record and gets a certificate with that SAN.',
     [('/etc/clickhouse-server/config.d/20-ldap.xml  (root:clickhouse 0640), as deployed', r"""
<clickhouse>
  <ldap_servers>
    <ad_dc1>
      <host>int.example.internal</host><port>636</port>          <!-- AD domain name = every DC; was dc1.int until 2026-11-24 -->
      <bind_dn>{user_name}@int.example.internal</bind_dn>
      <user_dn_detection><base_dn>DC=int,DC=example,DC=internal</base_dn><search_filter>(&amp;(objectClass=user)(userPrincipalName={bind_dn}))</search_filter></user_dn_detection>
      <enable_tls>yes</enable_tls><tls_minimum_protocol_version>tls1.2</tls_minimum_protocol_version>
      <tls_require_cert>demand</tls_require_cert><tls_ca_cert_file>/etc/clickhouse-server/tls/int-EXAMPLE-CA.pem</tls_ca_cert_file>
      <verification_cooldown>300</verification_cooldown>
    </ad_dc1>
  </ldap_servers>
  <user_directories>
    <local_directory><path>/var/lib/clickhouse/access/</path></local_directory>
    <ldap><server>ad_dc1</server>
      <role_mapping><base_dn>DC=int,DC=example,DC=internal</base_dn><scope>subtree</scope>
        <search_filter>(&amp;(objectClass=group)(member={user_dn}))</search_filter><attribute>CN</attribute><prefix>CH-Lake-</prefix></role_mapping>
    </ldap>
  </user_directories>
</clickhouse>
"""), ('prove with a non-admin test identity: out of the group, in, out again (ldap_probe.py; password alone on stdin; one try each, never a loop)', r"""
SELECT currentUser(), currentRoles();  SELECT count() FROM siem.ocsf_events;
"""), ('prove DC failover: block dc1 LDAPS from chdl-1 only, count packets to dc2, sign in, remove the rules at once', r"""
getent ahostsv4 int.example.internal                       # 10.1.0.5, 10.1.0.16
openssl s_client -connect dc2.int.example.internal:636 -CAfile /usr/local/share/ca-certificates/clrootca.crt </dev/null | openssl x509 -noout -ext subjectAltName
#   DNS:dc2.int.example.internal, DNS:int.example.internal   (dc1 the same)
iptables -I OUTPUT 1 -d 10.1.0.16 -p tcp --dport 636 -m comment --comment lake1065-count-dc2
iptables -I OUTPUT 1 -d 10.1.0.5 -p tcp --dport 636 -m comment --comment lake1065-reject-dc1 -j REJECT --reject-with tcp-reset
python -I ldap_probe.py                                    # from the workstation
iptables -L OUTPUT -v -n | grep lake1065                   # reject-dc1 hit, count-dc2 > 0
iptables -D OUTPUT ... (both rules, exact specs) ; iptables -S OUTPUT | grep -c lake1065   # 0
# repeat with -j DROP instead of REJECT to see the worst case
"""), ],
     check='As run: <b>not a member</b>, the login succeeds with no roles and the select is refused with ACCESS_DENIED. <b>Member of CH-Lake-Admins</b>: the role is <code>Admins</code> and the select returns. The account was removed from the group afterwards. <b>Failover:</b> with dc1:636 <b>rejected</b> (DC up, LDAPS stopped or rebooting), sign-in went to dc2 in <b>1.1 s</b> (1 packet rejected at dc1, 13 to dc2). With dc1:636 <b>silently dropped</b>, sign-in still went to dc2 but took <b>30 s</b>, the client&#39;s built-in network timeout. <code>network_timeout</code>/<code>operation_timeout</code>/<code>search_timeout</code> are <b>not</b> ClickHouse settings: they were tried, ignored and removed. Address order follows DNS, so either DC may be tried first.',
     note='<b>Failover cost:</b> only human AD logins are affected. Service users (NiFi, Grafana, MCP, backup) are local and never touch LDAP. <code>verification_cooldown</code> 300 s means a user pays the failover delay at most once every 5 minutes. <b>Any AD account can authenticate</b>, but without a CH-Lake-* group it has no data access (proven). If James wants authentication itself gated, that needs an allowlist on the ClickHouse side (follow-up). <b>Lockout risk:</b> AD locks an account after 3 bad passwords (STIG). Never test with labadmin and never loop a wrong password.',
     nv=False)
step('25.3', 'Schema, RBAC and the Grafana unblock',
     'Roles carry every permission. Grafana and MCP get profiles with execution, memory and result limits, so a bad query cannot starve ingestion. <b>Order on a fresh server:</b> create <code>lake_admin</code> (first line of 25.4) and run <code>GRANT ALL ON siem.*/net.*/metrics.*</code> through the admin role, then apply the schema, then the rest of RBAC. The four rollup views run as <code>DEFINER = lake_admin</code> (section 26), and the grants name the databases. The 2026-11-24 build applied schema, RBAC, then users; the views were switched to DEFINER afterwards (26.1).',
     [('as lake_bootstrap (lake_sql.py)', r"""
python -I lake_sql.py lake_bootstrap configs/datalake/sql/10-schema.sql        # the template's current DDL, unchanged (section 26)
python -I lake_sql.py lake_bootstrap rendered-chdl-1/sql/00-rbac.sql          # = template + the line below
#   GRANT SELECT ON system.* TO admin;
"""), ('extra SQL run after 00-rbac.sql (as lake_bootstrap / lake_admin)', r"""
GRANT BACKUP ON siem.* TO admin; GRANT BACKUP ON net.* TO admin; GRANT BACKUP ON metrics.* TO admin;
GRANT READ, WRITE ON DISK TO admin; GRANT SELECT ON ops.* TO admin;
-- Grafana unblock (the plugin cannot work under readonly=1)
ALTER SETTINGS PROFILE grafana_limits SETTINGS readonly = 2, max_execution_time = 30 MAX 30, max_memory_usage = 2147483648 CONST TO grafana_ro;
GRANT SELECT ON system.parts TO grafana_ro; GRANT SELECT ON system.merges TO grafana_ro; GRANT SELECT ON system.disks TO grafana_ro;
CREATE DATABASE IF NOT EXISTS ops;
CREATE OR REPLACE VIEW ops.query_health DEFINER = lake_admin SQL SECURITY DEFINER AS
  SELECT event_time, event_date, user, type, exception_code, query_kind, query_duration_ms, read_rows, read_bytes,
         written_rows, result_rows, memory_usage, databases, tables FROM system.query_log;     -- no query text
GRANT SELECT ON ops.query_health TO grafana_ro;
"""), ('check', r"""
SHOW ROLES; SHOW SETTINGS PROFILES; SHOW QUOTAS;
SELECT name, value, max, writability FROM system.settings_profile_elements WHERE profile_name = 'grafana_limits';
"""), ],
     check='The roles are admin, analyst, readonly, mcp_ro, ingest_nifi, grafana_ro, home_analyst, Admins, Analysts and ReadOnly. Profiles: <code>mcp_limits</code> (readonly=1, 15 s, 1 GiB, 10,000 rows) and <code>grafana_limits</code> (readonly=2, max_execution_time 30 MAX 30, memory 2 GiB CONST). Quotas: <code>mcp_hour</code> (600 queries, 1 M rows per hour) and <code>grafana_hour</code>. <b>readonly=2 test as grafana_ro:</b> SELECT and SET of an allowed setting work; INSERT, CREATE and raising max_execution_time above 30 are refused. grafana_ro has <b>no</b> grant on raw <code>system.query_log</code>.',
     note='<b>Naming gotcha:</b> <code>grafana_ro</code>, <code>mcp_ro</code> and <code>ingest_nifi</code> are each both a ROLE (00-rbac.sql) and a USER (25.4). <code>GRANT … TO grafana_ro</code> resolves to the <b>user</b>, which is how the grants above landed. That works, but a second Grafana user would not inherit them; to move them onto the role, rename one side. Still to decide: <code>analyst</code> and <code>readonly</code> currently have identical grants.',
     nv=False)
step('25.4', 'Service users (local, Vault passwords, fixed source addresses)',
     'Each service has its own credential, so it can be rotated or revoked alone. The SQL carries only the sha256 of the Vault value. ClickHouse also drops the credential from <code>query_log</code>: the shipped CREATE USER rows in Graylog were checked and contain no hash.',
     [('scratch/t1y/chdl/ch_users.py, backup_job_user.py, audit_ship_user.py (each sends hash-only SQL through lake_sql.py)', r"""
CREATE USER IF NOT EXISTS ingest_nifi IDENTIFIED WITH sha256_hash BY '<sha256>' HOST IP '10.1.0.105', IP '10.1.0.106', IP '10.1.0.107' DEFAULT ROLE ingest_nifi;
CREATE USER IF NOT EXISTS grafana_ro  IDENTIFIED WITH sha256_hash BY '<sha256>' HOST IP '10.1.0.80' DEFAULT ROLE grafana_ro SETTINGS PROFILE 'grafana_limits';
CREATE USER IF NOT EXISTS mcp_ro      IDENTIFIED WITH sha256_hash BY '<sha256>' HOST IP '10.1.0.44' DEFAULT ROLE mcp_ro SETTINGS PROFILE 'mcp_limits';
CREATE USER IF NOT EXISTS lake_admin  IDENTIFIED WITH sha256_hash BY '<sha256>' HOST LOCAL DEFAULT ROLE admin;
GRANT ingest_nifi TO ingest_nifi; GRANT grafana_ro TO grafana_ro; GRANT mcp_ro TO mcp_ro; GRANT admin TO lake_admin;
GRANT ACCESS MANAGEMENT ON *.* TO lake_admin;
-- backup job (27.2): BACKUP + disk access only
CREATE USER IF NOT EXISTS backup_job IDENTIFIED WITH sha256_hash BY '<sha256>' HOST LOCAL;
GRANT BACKUP ON siem.* TO backup_job; GRANT BACKUP ON net.* TO backup_job; GRANT BACKUP ON metrics.* TO backup_job; GRANT BACKUP ON ops.* TO backup_job;
GRANT READ, WRITE ON DISK TO backup_job; GRANT SELECT ON system.backups TO backup_job;
-- query_log shipper (27.3): one table only
CREATE USER IF NOT EXISTS audit_ship IDENTIFIED WITH sha256_hash BY '<sha256>' HOST LOCAL;
GRANT SELECT ON system.query_log TO audit_ship;
SELECT name, host_ip, host_names, default_roles_list FROM system.users ORDER BY name;
""")],
     check='Seven local users. Vault <code>creds/apps/clickhouse/chdl-1</code> (v4) holds fields <code>lake_bootstrap</code>, <code>lake_admin</code>, <code>ingest_nifi</code>, <code>grafana_ro</code>, <code>mcp_ro</code>, <code>backup_job</code>, <code>audit_ship</code> and <code>mcp_auth_token</code>. The NiFi parameter <code>CH_INGEST_USERNAME</code> (30.2) is <code>ingest_nifi</code>, and the MCP <code>CLICKHOUSE_USER</code> (32.1) is <code>mcp_ro</code>. <code>svc_lake_*</code> names in the older templates were <b>not</b> created.',
     note='Users created with SQL live in the local access directory of <b>this</b> node only (see section 34).',
     nv=False)
end()

# ------------------------------------------------------------------ 26
section('s26', '26', 'Data lake: schema, TTL and rollups',
        'All DDL is in <code>configs/datalake/sql/10-schema.sql</code>, applied unchanged in 25.3 (the security-first retention: siem 365 d, flows 180 d, unpoller samples 90 d, rollups 1095 d). Three data databases (<code>siem</code>, <code>net</code>, <code>metrics</code>) plus <code>ops</code> (views). Every data table is a <code>Replicated*MergeTree</code> using the <code>{shard}</code>/<code>{replica}</code> macros, with a Distributed twin over cluster <code>lake</code>.')
table(['Table (insert)', 'Engine, partition, order', 'TTL', 'Fed by'], [
    ['<code>siem.ocsf_events_local</code>', 'ReplicatedMergeTree, month, <code>(source, time, event_id)</code>; <code>raw JSON(max_dynamic_paths=256)</code>', '365 d', 'NiFi: Wazuh + Graylog security'],
    ['<code>net.flows_local</code>', 'ReplicatedMergeTree, month, <code>(site, time, src_ip, event_id)</code>; <code>raw JSON(128)</code>', '180 d', 'NiFi: Graylog UDM NetFlow'],
    ['<code>metrics.unpoller_samples_local</code>', 'ReplicatedMergeTree, month, <code>(metric, site, target, time, sample_id)</code>', '90 d', 'NiFi: Prometheus pull'],
    ['<code>siem.alerts_rule_hour_local</code>', 'ReplicatedSummingMergeTree via MV <code>siem.mv_alerts_rule_hour</code>', '1095 d', 'every insert into ocsf_events_local'],
    ['<code>net.host_bytes_hour_local</code>, <code>net.top_talkers_day_local</code>', 'ReplicatedSummingMergeTree via MVs', '1095 d', 'every insert into flows_local'],
    ['<code>metrics.unpoller_hour_local</code>', 'ReplicatedAggregatingMergeTree (sum/min/max SimpleAggregateFunction)', '1095 d', 'every insert into unpoller_samples_local'],
    ['<code>ops.query_health</code>', 'view over system.query_log, SQL SECURITY DEFINER, no query text', 'n/a', 'Grafana (25.3)'],
])
step('26.1', 'Prove a replicated insert and a read through the Distributed table',
     'Shows that Keeper, the macros, the replicated engine and the Distributed path work together, and that the rollup view fires, before any real data arrives.',
     [('as lake_admin', r"""
INSERT INTO siem.ocsf_events_local (event_id, source, stream, class_uid, category_uid, severity_id, time, site, src_ip, dst_ip, actor, rule_id, product, raw)
VALUES ('canary-1065-1','canary','canary',0,0,1,now64(3),'lab','','','canary','canary-rule','canary','{"note":"canary"}');
SELECT event_id, raw.note FROM siem.ocsf_events WHERE source = 'canary';
SELECT * FROM siem.alerts_rule_hour WHERE source = 'canary';
SELECT database, table, is_readonly, replica_name, total_replicas, active_replicas FROM system.replicas;
SELECT count() FROM system.zookeeper WHERE path = '/clickhouse/tables/01/siem/ocsf_events_local/log';
ALTER TABLE siem.ocsf_events_local DELETE WHERE source = 'canary';
ALTER TABLE siem.alerts_rule_hour_local DELETE WHERE source = 'canary';
""")],
     check='As run: the canary came back through <code>siem.ocsf_events</code>, the rollup showed 1, and the Keeper replication log had 2 entries. All 7 replicated tables are <code>is_readonly=0</code> with <code>active_replicas=1</code> (this is the check that caught the missing interserver port in 24.2). The canary rows were removed afterwards.',
     nv=False)
step('26.1b', 'Rollup views run as DEFINER, so an INSERT-only user can feed them',
     'A materialized view runs its SELECT on the source table with the <b>inserting</b> user&#39;s rights unless it says otherwise. The INSERT-only <code>ingest_nifi</code> was refused on every insert (code 497, 714 times in an hour): <i>"Not enough privileges … SELECT(time, source, rule_id) ON siem.ocsf_events_local while pushing to view siem.mv_alerts_rule_hour"</i>. 26.1 did not catch it because that test ran as lake_admin. The fix keeps ingest_nifi INSERT-only and lets the views run as <code>lake_admin</code>. <code>10-schema.sql</code> now creates them that way. On an existing server, ALTER changes only the view and leaves the rollup table and its data alone.',
     [('as lake_admin (scratch/t1y/chdl/mv_definer.sql)', r"""
ALTER TABLE siem.mv_alerts_rule_hour  MODIFY SQL SECURITY DEFINER DEFINER = lake_admin;
ALTER TABLE net.mv_host_bytes_hour    MODIFY SQL SECURITY DEFINER DEFINER = lake_admin;
ALTER TABLE net.mv_top_talkers_day    MODIFY SQL SECURITY DEFINER DEFINER = lake_admin;
ALTER TABLE metrics.mv_unpoller_hour  MODIFY SQL SECURITY DEFINER DEFINER = lake_admin;
SELECT database, name, extract(create_table_query, 'DEFINER = \w+ SQL SECURITY \w+') FROM system.tables WHERE engine = 'MaterializedView';
"""), ('prove AS ingest_nifi from nific1 (scratch/t1y/chdl/ingest_probe.py: credential headers on curl -K - stdin only, SQL as the body)', r"""
curl -sS --cacert /etc/ssl/certs/clrootca.pem -K - --data-binary @<(echo <base64 INSERT> | base64 -d) https://chdl-1.int.example.internal:8443/
#   INSERT INTO siem.ocsf_events_local / siem.ocsf_events / net.flows_local / metrics.unpoller_samples_local  ... -> 200 each
#   SELECT count() FROM siem.ocsf_events_local                                                                -> 403 ACCESS_DENIED
# then, as lake_admin: the four rollups hold the test rows; ALTER ... DELETE WHERE <test marker> SETTINGS mutations_sync = 2 on all 7 tables
""")],
     check='As run 2026-11-24: all four views show <code>DEFINER = lake_admin SQL SECURITY DEFINER</code>. Four INSERTs as ingest_nifi returned 200 and its SELECT returned 403. The rollups received the rows (siem 2 events, host_bytes 100, top_talkers 100, unpoller_hour 1 sample), and the test rows are deleted (0 remain).',
     note='<b>Lesson:</b> prove ingestion as the real ingest identity from the real source host, not as an admin. If <code>lake_admin</code> is ever dropped or loses SELECT or INSERT on these databases, every insert fails again. Rotating its password does no harm. <b>Second lesson, from the first real ingest:</b> each INSERT that failed on the view push had <b>already committed its rows to the source table</b>, because a ClickHouse insert into a table with views is not atomic. 415 failed batches of 100 rows, followed by a consumer-group reset to earliest, left ~41k duplicate raw rows. The rollups were clean, because failed attempts never reached them. They were removed 2026-11-24 07:44 UTC, approved by the coordinator: <code>OPTIMIZE TABLE siem.ocsf_events_local FINAL DEDUPLICATE BY source, time, event_id</code>. graylog_security went from 42,371 to 25,517 rows and wazuh_alerts from 53,350 to 29,518, leaving 0 duplicate groups and rollups that equal uniqExact. Before resetting a consumer group after failed inserts, count what the failures left behind.',
     nv=False)
step('26.2', 'Prove TTL is set',
     'A TTL that never runs fills the disk silently. Check the definitions now, then re-check the merge-time deletion with the 24 h volume gate (section 22).',
     [r"""
SELECT database, name, extract(create_table_query, 'TTL [^S]*') FROM system.tables WHERE database IN ('siem','net','metrics') AND engine LIKE 'Replicated%';
"""],
     check='As run 2026-11-24: ocsf_events_local 365 d, flows_local 180 d, unpoller_samples_local 90 d, and the four rollup tables 1095 d. Whether merge-time deletion actually removes rows is checked at the section 22 gate.',
     nv=False)
p('<b>Known limits (from the design):</b> (1) Summing and Aggregating rollups merge asynchronously, so always use <code>sum()</code>, <code>min()</code> or <code>max()</code> in queries. (2) The materialized views count every inserted row, so re-delivered duplicates inflate the rollups; reconcile with <code>uniqExact(event_id)</code> before quoting totals. (3) The Keeper paths are literal (<code>/clickhouse/tables/{shard}/siem/ocsf_events_local</code>), so a replicated table cannot be recreated under another name on the same cluster without a path clash. <b>A table-level RESTORE onto chdl-1 itself does work after the original is dropped</b> (27.4). (4) OCSF mapping means OCSF-<i>aligned</i> columns, not fully conformant OCSF events.')
end()

# ------------------------------------------------------------------ 27
section('s27', '27', 'Data lake: backups, off-host copy, restore and query_log shipping',
        'ClickHouse <code>BACKUP</code> writes a consistent zip to the local backup disk. A nightly script checksums it, pushes it to TrueNAS2 with a <b>write-only</b> rrsync key, and reads it back with a separate <b>read-only</b> key. It follows the same pattern as the Open WebUI database backup (16.1), with its own account, dataset and keys, so either can be revoked alone. <code>owui-backup</code> and its dataset were not touched. Built and verified 2026-11-24 (out/dl-11-chdl1.md).')
step('27.1', 'Off-host target on TrueNAS2: account, dataset, quota, restricted keys',
     'A separate account and dataset with a 300 GiB quota. The write-only key cannot list, read, delete or get a shell. The read-only key can only read. Both are locked to the chdl-1 directory.',
     [('TrueNAS2 .202.4, JSON-RPC websocket API (scratch/t1y/chdl/tn_create.py, tn_finish.py, tn_chown.py; API key from Vault)', r"""
group.create         lake-backup (gid 3007)
pool.dataset.create  tank/lake-backups   quota = refquota = 300 GiB, acltype POSIX
user.create          lake-backup uid 3007, group lake-backup, shell /usr/bin/sh, password disabled, smb false,
                     sshpubkey = (both lines below)
filesystem.chown + filesystem.setperm   /mnt/tank/lake-backups 0750 ; /mnt/tank/lake-backups/chdl-1 0700, owner lake-backup
# authorized keys (as stored on the user):
#   command="rrsync -wo -no-del -munge /mnt/tank/lake-backups/chdl-1/",restrict <write-only ed25519 public key>
#   command="rrsync -ro -munge /mnt/tank/lake-backups/chdl-1/",restrict       <read-only ed25519 public key>
"""), ('chdl-1: keys made on the host, private keys to Vault creds/apps/clickhouse/backup-offhost (vault_offhost.py)', r"""
install -d -m 0700 /etc/clickhouse-backup
ssh-keygen -t ed25519 -N '' -C 'chdl-1 lake-backup wo (#1065)' -f /etc/clickhouse-backup/offhost_ed25519
ssh-keygen -t ed25519 -N '' -C 'chdl-1 lake-backup ro (#1065)' -f /etc/clickhouse-backup/offhost_ro_ed25519
chmod 0400 /etc/clickhouse-backup/offhost_*ed25519
ssh-keyscan -t ed25519 10.1.0.4 > /etc/clickhouse-backup/known_hosts      # fingerprint SHA256:ctFrqcMt... = TrueNAS2 as recorded
apt-get install -y rsync                                                       # not in the template
"""), ('prove the restrictions', r"""
W="ssh -i /etc/clickhouse-backup/offhost_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=/etc/clickhouse-backup/known_hosts"
R="ssh -i /etc/clickhouse-backup/offhost_ro_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=/etc/clickhouse-backup/known_hosts"
rsync -t -e "$W" probe.txt lake-backup@10.1.0.4:/        # ok
rsync -e "$W" lake-backup@10.1.0.4:/ .                    # refused (no list/pull)
rsync -e "$W" --delete ... ; $W lake-backup@10.1.0.4 sh   # refused
rsync -e "$R" lake-backup@10.1.0.4:/probe.txt .           # ok ; rsync -e "$R" x lake-backup@...:/ -> refused
"""), ],
     check='As run: a write-only push works. List, pull, shell and --delete with the write-only key are all refused. The read-only key lists and pulls (sha256 OK), and its write is refused. Vault <code>creds/apps/clickhouse/backup-offhost</code> (v1) holds both private and public keys, the restrictions and known_hosts.',
     note='The write-only key cannot delete (by design), so retention runs <b>on TrueNAS2</b> (27.1b).',
     nv=False)
step('27.1b', 'Off-host retention on TrueNAS2: keep the newest 14 nightly backups',
     'Same pattern as the Open WebUI target (TrueNAS cron job 7, owui-backup: keep newest 14 by name, daily 06:00). The job runs on TrueNAS2 as <code>lake-backup</code> (owner of the directory), never through the chdl-1 keys. It selects only <code>lake-YYYYMMDDTHHMMSSZ.zip</code> names, sorts them newest-first, and deletes everything past the 14th together with its <code>.sha256</code>. Every run overwrites <code>.prune.log</code> in the directory, which chdl-1 can read with the read-only key.',
     [('TrueNAS2 API (scratch/t1y/chdl/tn_prune.py dry | create | run): cronjob.create', r"""
user        lake-backup
schedule    30 6 * * *        (daily 06:30 TrueNAS2 local time; owui-backup prune is 06:00)
description OP#1065 lake off-host backups: keep newest 14 by name (chdl-1 -> lake-backup)
command     cd /mnt/tank/lake-backups/chdl-1 && { date -u +%FT%TZ; echo "keep=14";
              ls -1 | grep -E "^lake-[0-9]{8}T[0-9]{6}Z\.zip$" | sort -r | tail -n +15 |
              while read -r f; do rm -f -- "$f" "$f.sha256" && echo "deleted: $f"; done;
              echo "remaining nightly: $(ls -1 | grep -cE "^lake-[0-9]{8}T[0-9]{6}Z\.zip$")"; } > .prune.log 2>&1
# dry run first: a temporary disabled job with the same selection piped to sed "s/^/would delete: /" (keep=14, and keep=0 as a
# selection proof), cronjob.run, wait for that job to reach SUCCESS (core.get_jobs), read .prune.log, delete the temporary job
"""), ('read the result from chdl-1 with the READ-ONLY key', r"""
D=/etc/clickhouse-backup
rsync -t -e "ssh -i $D/offhost_ro_ed25519 -o IdentitiesOnly=yes -o BatchMode=yes -o UserKnownHostsFile=$D/known_hosts" \
  lake-backup@10.1.0.4:/.prune.log /root/.prune.log && cat /root/.prune.log && rm -f /root/.prune.log
""")],
     check='As run 2026-11-24: <b>dry run</b> with keep=14 selected nothing; keep=0 selected only <code>lake-20261124T072155Z.zip</code>, and the restore-test files and the log were not matched. <b>Job 10</b> was created (enabled), and its first run returned SUCCESS: <code>keep=14</code>, <code>remaining nightly: 1</code>, all files intact. Cron 7 (owui-backup) is unchanged, so the Open WebUI target has no retention gap.',
     note='The API call <code>cronjob.run</code> returns a job id. Wait for that job before deleting a temporary cron entry, or the run fails with "CronJob does not exist". Deletion is by name, not by age; a file with a malformed name is never deleted.',
     nv=False)
step('27.2', 'Nightly backup script and timer',
     'One BACKUP of every lake database per night, verified by <code>system.backups</code>, checksummed, pushed with the write-only key, and read back with the read-only key. Status files and syslog record each step.',
     [('/etc/clickhouse-backup/client.xml (root 0600): backup_job credential for clickhouse-client', r"""
<config><user>backup_job</user><password><Vault creds/apps/clickhouse/chdl-1#backup_job></password><secure>true</secure>
  <host>chdl-1.int.example.internal</host><port>9440</port></config>
"""), ('/usr/local/sbin/lake-backup.sh (root 0750) = configs/datalake/rendered-chdl-1/systemd/lake-backup.sh, core', r"""
TS=$(date -u +%Y%m%dT%H%M%SZ); NAME="lake-$TS.zip"; B=/srv/clickhouse-backups; REMOTE=lake-backup@10.1.0.4
clickhouse-client --config-file /etc/clickhouse-backup/client.xml --query \
  "BACKUP DATABASE siem, DATABASE net, DATABASE metrics, DATABASE ops TO Disk('backup_local', '$NAME') SETTINGS id = 'nightly-$TS'"
# status must be BACKUP_CREATED in system.backups (id nightly-$TS), else BACKUP_FAILED + exit 1
cd $B; sha256sum "$NAME" > "$NAME.sha256"; echo "$TS ok $NAME $(stat -c %s $NAME) bytes" > LAST_STATUS
rsync -t -e "ssh -i /etc/clickhouse-backup/offhost_ed25519 $SSHO"    "$NAME" "$NAME.sha256" "$REMOTE:/"
rsync -t -e "ssh -i /etc/clickhouse-backup/offhost_ro_ed25519 $SSHO" "$REMOTE:/$NAME" "$REMOTE:/$NAME.sha256" $B/.verify/
(cd $B/.verify && sha256sum -c --quiet "$NAME.sha256") && cmp -s $B/.verify/$NAME $B/$NAME \
  && echo "$TS ok $NAME verified=size+sha256 read back with read-only key" > LAST_OFFHOST_STATUS     # else OFFHOST_FAILED, exit 2
find $B -maxdepth 1 -name 'lake-*.zip*' -mtime +7 -delete                                        # local retention 7 days
"""), ('lake-backup.service + .timer', r"""
# lake-backup.service: Type=oneshot, ExecStart=/usr/local/sbin/lake-backup.sh, Nice=10, IOSchedulingClass=idle, After=clickhouse-server.service
# lake-backup.timer:   OnCalendar=*-*-* 03:15 America/Denver, RandomizedDelaySec=5m, Persistent=true
systemctl daemon-reload; systemctl enable --now lake-backup.timer; systemctl start lake-backup.service
cat /srv/clickhouse-backups/LAST_STATUS /srv/clickhouse-backups/LAST_OFFHOST_STATUS; systemctl list-timers lake-backup.timer --no-pager
""")],
     check='As run: <code>lake-20261124T072155Z.zip</code>, 33,216 bytes, <code>ok</code>, and the off-host status is <code>verified=size+sha256 read back with read-only key</code>. The timer is enabled (03:15 America/Denver). <b>Watch:</b> <code>BACKUP_FAILED</code> / <code>OFFHOST_FAILED</code> marker files, and syslog tag <code>lake-backup</code> in Graylog.',
     note='<b>Gotchas:</b> BACKUP needs <code>READ, WRITE ON DISK</code> as well as <code>BACKUP ON db.*</code>; without the disk grant it fails with "Not enough privileges". A backup <code>id</code> cannot be reused, so always give a fresh id. Every night is a full backup today. Once the 24 h volume gate (section 22) is measured, switch to a weekly full plus daily incrementals (<code>SETTINGS base_backup = Disk(\'backup_local\', \'&lt;last full&gt;\')</code>). The local copy is on the 76 GB root filesystem. The zip is not encrypted at rest: TrueNAS2 is internal and the dataset is mode 0700.',
     nv=False)
step('27.3', 'Ship query_log to Graylog',
     'Who queried what is security evidence. The query log lives 14 days in ClickHouse, and a copy goes to Graylog through the host\'s rsyslog forwarding (5.7). The shipper has its own user that can read one table only.',
     [('/etc/clickhouse-backup/audit-client.xml (root 0600) = audit_ship credential, same shape as client.xml', r"""
"""), ('/usr/local/sbin/lake-querylog-ship.sh (root 0750) = rendered-chdl-1/systemd/lake-querylog-ship.sh, core', r"""
last=$(cat /var/lib/lake-querylog/last_ts 2>/dev/null || date -u -d '-5 min' '+%Y-%m-%d %H:%M:%S.000000')
clickhouse-client --config-file /etc/clickhouse-backup/audit-client.xml --query "
  SELECT toString(event_time_microseconds) AS ts, user, toString(address) AS client, type, query_kind, databases, tables,
         exception_code, query_duration_ms, read_rows, written_rows, result_rows, query_id,
         substring(replaceRegexpAll(query, '\\s+', ' '), 1, 1000) AS query
  FROM system.query_log
  WHERE event_time_microseconds > toDateTime64('$last', 6, 'UTC') AND type != 'QueryStart' AND user NOT IN ('audit_ship')
  ORDER BY event_time_microseconds LIMIT 5000 FORMAT JSONEachRow" \
| while IFS= read -r line; do logger -t clickhouse-query-log -p local5.info -- "$line"; done      # + saves the newest ts
# lake-querylog-ship.service: Type=oneshot, Nice=10 ; .timer: OnBootSec=2min, OnUnitActiveSec=60s, AccuracySec=5s
systemctl enable --now lake-querylog-ship.timer
"""), ],
     check='As run: 83 rows were shipped on the first run, and the Graylog search <code>application_name:clickhouse-query-log</code> returns them within a minute. <code>CREATE USER</code> statements arrive with <b>no hash or quoted secret</b> (ClickHouse strips the credential).',
     note='Never put a password in a SQL statement. The service users are created from hashes for that reason, and query text is cut at 1000 characters.',
     nv=False)
step('27.4', 'Restore test (proven at build; repeat monthly and after every upgrade)',
     'A table-level RESTORE from a backup pulled back with the read-only key proves the whole chain: BACKUP, push, read-back and RESTORE.',
     [('as lake_admin on chdl-1 (test table with 3 rows)', r"""
BACKUP TABLE siem.restore_test TO Disk('backup_local', 'restore-test-1065b.zip');
-- pull it back from TrueNAS2 with the READ-ONLY key into /srv/clickhouse-backups/offhost-restore/, sha256 -c OK
DROP TABLE siem.restore_test SYNC;
RESTORE TABLE siem.restore_test FROM Disk('backup_local', 'offhost-restore/restore-test-1065b.zip');
SELECT count() FROM siem.restore_test;                    -- 3
SELECT is_readonly FROM system.replicas WHERE table = 'restore_test';   -- 0
DROP TABLE siem.restore_test SYNC;
"""), ],
     check='As run: RESTORED with 3 rows and <code>is_readonly=0</code>, first from the local copy and then from the off-host copy. For a full-database test with real data, compare counts and <code>max(time)</code> with the values at backup time, and record how long the restore took (that sets the recovery-time expectation).',
     nv=False)
step('27.5', 'Full restore onto a rebuilt chdl-1 (disaster recovery)',
     'Rebuild the VM from sections 23-25 (same name, IP, macros and certificate SANs), then restore the data. RESTORE recreates the Keeper metadata.',
     [r"""
# NiFi: stop the ConsumeKafka processors (offsets stay in KSEC; data waits there 24-72 h)
# chdl-1: users.d bootstrap, 00-rbac.sql + 25.3 extras + 25.4 users; do NOT apply 10-schema.sql (RESTORE creates the tables)
# pull the newest lake-*.zip + .sha256 from TrueNAS2 with the READ-ONLY key into /srv/clickhouse-backups/, sha256sum -c
RESTORE DATABASE siem, DATABASE net, DATABASE metrics, DATABASE ops FROM Disk('backup_local', 'lake-<ts>.zip');
# start the ConsumeKafka processors; the backlog since the backup replays from KSEC while still within topic retention
"""],
     check='Counts match the backup, Grafana panels and a Play query work, and the NiFi queues drain while consumer lag returns to near zero.',
     note='Data newer than the last backup and older than the KSEC retention (24 h for flows, 72 h for the others) is lost. That is today\'s recovery point. The single Keeper and single replica are one failure domain (section 34).')
end()

# ------------------------------------------------------------------ 28
section('s28', '28', 'Data lake: KSEC topics, SCRAM users and ACLs (verified)',
        'Executed and verified on 2026-11-24 06:39-06:55 UTC (seat t1y, out/dl-12-kafka.md; commands as run in <code>configs/datalake/kafka/README.md</code>). Changes only on KSEC (topics, users, ACLs) and in Vault <code>creds/apps/kafka-ksec/datalake/*</code>. <b>No broker restart, no broker config change, no firewall change.</b> Every Kafka command runs on ksec1 with an ephemeral admin client file in a root-only tmpfs directory.')
table(['Topic', 'P / RF / min ISR', 'retention.ms', 'retention.bytes / partition', 'segment', 'Writer', 'Reader'], [
    ['<code>lake.wazuh.alerts.v1</code>', '3 / 3 / 2', '72 h', '2 GiB', '128 MiB', 'svc-lake-wazuh', 'svc-lake-nifi'],
    ['<code>lake.graylog.events.v1</code>', '3 / 3 / 2', '72 h', '2 GiB', '128 MiB', 'svc-lake-graylog', 'svc-lake-nifi'],
    ['<code>lake.unifi.flows.v1</code>', '3 / 3 / 2', '24 h', '512 MiB', '128 MiB', 'svc-lake-graylog', 'svc-lake-nifi'],
    ['<code>lake.unifi.metrics.v1</code>', '3 / 3 / 2', '72 h', '512 MiB', '128 MiB', 'svc-lake-unifi', 'svc-lake-nifi'],
    ['<code>lake.nifi.dlq.v1</code>', '3 / 3 / 2', '7 d', '512 MiB', '128 MiB', 'svc-lake-nifi', '(replay account: not created)'],
])
p('All topics: <code>compression.type=zstd</code>, <code>cleanup.policy=delete</code>, <code>unclean.leader.election.enable=false</code>. Consumer groups: <code>svc-lake-nifi</code> may use any group starting <code>lake-nifi-</code> (PREFIXED ACL); NiFi uses <code>lake-nifi-siem</code>, <code>lake-nifi-net</code>, <code>lake-nifi-metrics</code>. Client settings: <code>bootstrap.servers=ksec1.int.example.internal:9094,ksec2...:9094,ksec3...:9094</code>, <code>security.protocol=SASL_SSL</code>, <code>sasl.mechanism=SCRAM-SHA-512</code>, trust anchor int-EXAMPLE-CA (PEM). Names follow the coordinator ruling: the NiFi design\'s <code>lake.*</code> / <code>svc-lake-*</code>; the brief\'s <code>siem.*</code> / <code>network.*</code> / <code>dl-*</code> names are superseded.')
step('28.1', 'Reach the brokers and render an ephemeral admin client',
     'ksec1-3 accept SSH only through the DevNet jump host (Graylog .202.12). The admin client file holds the kafka-admin password, so it lives only in a root-only tmpfs directory and is shredded at the end.',
     [('workstation -> ksec1 (ssh -J does not pass -i to the jump hop)', r"""
ssh -i ~/.ssh/claude_admin -o 'ProxyCommand=ssh -i ~/.ssh/claude_admin -W %h:%p claude_admin@10.1.0.12' claude_admin@10.1.0.121
"""), ('/run/dl12-1065 (root 0700) / admin.properties (root 0600); password from Vault secret/kafka-sasl/kafka-admin#password, piped as the ONLY stdin of the render script', r"""
bootstrap.servers=ksec1.int.example.internal:9094,ksec2.int.example.internal:9094,ksec3.int.example.internal:9094
security.protocol=SASL_SSL
sasl.mechanism=SCRAM-SHA-512
ssl.truststore.type=PEM
ssl.truststore.location=/usr/local/share/ca-certificates/int-EXAMPLE-CA.crt
sasl.jaas.config=org.apache.kafka.common.security.scram.ScramLoginModule required username="kafka-admin" password="<kafka-admin password>";
""")],
     check='Verified: the inventory commands in 28.2 authenticated with this file.',
     nv=False,
     note='<b>Gotchas hit:</b> (1) <code>/opt/kafka/current/config/producer.properties</code> is Apache\'s stock sample (<code>localhost:9092</code>, plaintext), not a KSEC client; that is why the earlier read-only preflight timed out. (2) The Vault value has no trailing newline, so <code>IFS= read -r PW</code> returns 1 and <code>set -e</code> exits silently with nothing written: use <code>read -r PW || true</code> and check the length. (3) The workstation Vault AppRole is denied <code>secret/kafka-sasl/kafka-admin</code> and cannot write <code>creds/...</code>; the claude.admin LDAP identity was used for both.')
step('28.2', 'Inventory before any change (read-only)',
     'Proves there is no name collision and records the effective defaults the new topics inherit or override.',
     [r"""
K=/opt/kafka/current/bin; C=/run/dl12-1065/admin.properties; B=ksec1.int.example.internal:9094
$K/kafka-broker-api-versions.sh --bootstrap-server $B --command-config $C | grep -c 'id:'
$K/kafka-metadata-quorum.sh --bootstrap-server $B --command-config $C describe --status
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --list
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --describe --under-replicated-partitions
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --describe --unavailable-partitions
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --list
$K/kafka-configs.sh --bootstrap-server $B --command-config $C --describe --entity-type users
$K/kafka-configs.sh --bootstrap-server $B --command-config $C --describe --entity-type brokers --entity-name 1 --all
"""],
     check='Verified 2026-11-24: brokers 1-3; KRaft leader 1, voters 1-3. Topics <code>__consumer_offsets</code> and <code>jarvis.smoke</code> only; no under-replicated or unavailable partitions. ACL principals svc-topic-manager, svc-kafka-exporter, svc-nifi-kafka (<code>jarvis.</code>/<code>nifi-</code>), cortex-ai-lab-ro. SCRAM users kafka-admin, svc-broker, svc-nifi-kafka, svc-topic-manager, svc-kafka-exporter, cortex-ai-lab-ro. Broker defaults: auto-create false, RF 3, min ISR 2, 168 h, 512 MiB retention / 256 MiB segment, lz4, unclean false. <b>No <code>lake.*</code> topic or <code>svc-lake-*</code> user existed.</b>',
     nv=False)
step('28.3', 'Create the five topics, one at a time',
     'Explicit partitions, replication and retention per topic; each create is refused if the topic already exists, then described.',
     [r"""
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --create --topic lake.wazuh.alerts.v1 --partitions 3 --replication-factor 3 \
  --config cleanup.policy=delete --config min.insync.replicas=2 --config compression.type=zstd \
  --config retention.ms=259200000 --config retention.bytes=2147483648 --config segment.bytes=134217728 --config unclean.leader.election.enable=false
# lake.graylog.events.v1 : same as wazuh
# lake.unifi.flows.v1    : retention.ms=86400000  retention.bytes=536870912
# lake.unifi.metrics.v1  : retention.ms=259200000 retention.bytes=536870912
# lake.nifi.dlq.v1       : retention.ms=604800000 retention.bytes=536870912
$K/kafka-topics.sh --bootstrap-server $B --command-config $C --describe --topic <topic>
$K/kafka-configs.sh --bootstrap-server $B --command-config $C --describe --entity-type topics --entity-name <topic>
"""],
     check='Verified: each topic PartitionCount 3, ReplicationFactor 3, every partition with 3 replicas all in ISR; the overrides read back exactly as in the table above.',
     nv=False,
     note='Kafka warns that topics with a period or underscore could collide; harmless here (periods only). Worst-case disk per broker: 2x3x2 GiB + 3x3x0.5 GiB = 16.5 GiB retained plus 15 open 128 MiB segments, ~18.4 GiB, under 40 % of 93 GB free.')
step('28.4', 'SCRAM-SHA-512 users',
     'One principal per writer and one for NiFi\'s reads, so each can be revoked alone. Passwords are generated in Vault and reach the broker only through the stdin of a script; they are never printed.',
     [r"""
# Vault (claude.admin LDAP): creds/apps/kafka-ksec/datalake/<principal>  field password = secrets.token_urlsafe(32), cas=0,
#   plus non-secret username, mechanism, bootstrap, security_protocol, truststore, acl, cluster, ticket
# on ksec1: dl12-scram.sh <principal>   (refuses if the user already has SCRAM credentials; password arrives on stdin)
$K/kafka-configs.sh --bootstrap-server $B --command-config $C --alter --entity-type users --entity-name <principal> \
  --add-config-file <0600 file: SCRAM-SHA-512=[iterations=8192,password=<pw>]>        # FAILS on Kafka 4.4.0 (as on 4.3.1)
$K/kafka-configs.sh --bootstrap-server $B --command-config $C --alter --entity-type users --entity-name <principal> \
  --add-config 'SCRAM-SHA-512=[iterations=8192,password=<pw>]'                         # "Completed updating config"
$K/kafka-configs.sh --bootstrap-server $B --command-config $C --describe --entity-type users --entity-name <principal>
# principals: svc-lake-wazuh, svc-lake-graylog, svc-lake-unifi, svc-lake-nifi
"""],
     check='Verified: each of the four users shows <code>SCRAM-SHA-512=iterations=8192</code>; the four Vault entries exist with field <code>password</code>.',
     nv=False,
     note='<b>Accepted residual:</b> <code>--add-config-file</code> is still broken for SCRAM on Kafka 4.4.0. The script tries it first with stderr kept root-only (it can echo the password), then falls back to <code>--add-config</code>, where the password is in that one local process\'s argv for its lifetime (sudo logs only the script name).')
step('28.5', 'ACLs: literal topics, one prefixed group',
     'Least privilege: each producer can write exactly its topic(s); NiFi can read the four source topics, write only the DLQ, and use only groups starting <code>lake-nifi-</code>.',
     [r"""
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-wazuh   --operation WRITE --operation DESCRIBE --topic lake.wazuh.alerts.v1   --resource-pattern-type LITERAL
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-graylog --operation WRITE --operation DESCRIBE --topic lake.graylog.events.v1 --resource-pattern-type LITERAL
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-graylog --operation WRITE --operation DESCRIBE --topic lake.unifi.flows.v1    --resource-pattern-type LITERAL
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-unifi   --operation WRITE --operation DESCRIBE --topic lake.unifi.metrics.v1  --resource-pattern-type LITERAL
for t in lake.wazuh.alerts.v1 lake.graylog.events.v1 lake.unifi.flows.v1 lake.unifi.metrics.v1; do
  $K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-nifi --operation READ --operation DESCRIBE --topic $t --resource-pattern-type LITERAL
done
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-nifi --operation WRITE --operation DESCRIBE --topic lake.nifi.dlq.v1 --resource-pattern-type LITERAL
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --add --allow-principal User:svc-lake-nifi --operation READ  --operation DESCRIBE --group lake-nifi- --resource-pattern-type PREFIXED
$K/kafka-acls.sh --bootstrap-server $B --command-config $C --list --principal User:<principal>      # read back each one
"""],
     check='Verified: each principal\'s ACL list read back exactly as above; the group grant is PREFIXED <code>lake-nifi-</code>.',
     nv=False)
step('28.6', 'Prove with the real principals, including denials',
     'An ACL that was never refused something is not proven. Client files are rendered like 28.1 with each principal\'s password.',
     [r"""
printf '{"op":"1065","test":"dl12"}\n' | $K/kafka-console-producer.sh --bootstrap-server $B --producer.config <principal>.properties --topic <topic> --producer-property acks=all
$K/kafka-console-consumer.sh --bootstrap-server $B --consumer.config svc-lake-nifi.properties --topic <topic> --group lake-nifi-dl12test --from-beginning --max-messages 1
# controls: cross-topic writes, NiFi writing a source topic, a group outside the prefix, a producer reading, a lake producer -> jarvis.smoke
"""],
     check='Verified 2026-11-24: <b>5/5</b> allowed writes OK (wazuh, graylog events + flows, unifi metrics, nifi dlq); svc-lake-nifi consumed <b>1/1</b> test record from each source topic. Refused as expected: svc-lake-wazuh &rarr; graylog topic, svc-lake-unifi &rarr; wazuh topic, svc-lake-graylog &rarr; metrics topic (TopicAuthorizationException x3); svc-lake-nifi &rarr; wazuh topic (TopicAuthorization); svc-lake-nifi with group <code>dl12-wrong-group</code> (GroupAuthorization); svc-lake-wazuh reading its own topic (GroupAuthorization); svc-lake-wazuh &rarr; <code>jarvis.smoke</code> (TopicAuthorization).',
     nv=False)
step('28.7', 'Remove the test records, the test groups and the secrets',
     'NiFi must never ingest a test record, and no password file may outlive the session.',
     [r"""
$K/kafka-get-offsets.sh --bootstrap-server $B --command-config $C --topic <topic> --time latest
$K/kafka-delete-records.sh --bootstrap-server $B --command-config $C --offset-json-file <json: each written partition, offset = latest>
$K/kafka-consumer-groups.sh --bootstrap-server $B --command-config $C --delete --group lake-nifi-dl12test    # and lake-nifi-dl12x, dl12-wrong-group
shred -u /run/dl12-1065/*; rmdir /run/dl12-1065; rm -f /tmp/dl12-*.sh
$K/kafka-topics.sh --bootstrap-server $B --command-config <fresh admin file> --describe --under-replicated-partitions    # none
"""],
     check='Verified: low watermark 1 on each written partition, so earliest == latest on all 5 topics (empty); test groups deleted; <code>/run/dl12-1065</code> shredded and removed; URP 0, unavailable 0; <code>kafka-combined</code> active on ksec1-3; 93 GB free each.',
     nv=False,
     note='<b>Not done (out of scope of that run):</b> a reviewed DLQ replay account, exporter label checks for the new topics, and a load test with real traffic (re-measure retention against real bytes).')
end()

# ------------------------------------------------------------------ 29
# Sections 29-30 rewritten 2026-11-24 by seat t1y (Henry) from the real build: out/dl-14-sources-nifi.md (commands as run).
section('s29', '29', 'Data lake: Wazuh alerts to KSEC with Vector',
        'Least invasive path: a separate Vector service on wazuh-1 tails <code>alerts.json</code> and produces to KSEC. The Wazuh manager, Filebeat and the indexer are not touched (Filebeat cannot feed Elasticsearch and Kafka at once here; changing its output would interrupt the indexer). Files: <code>configs/datalake/vector/vector.yaml</code>, <code>10-lake-hardening.conf</code>. Built 2026-11-24 06:40-06:59 UTC; running since 06:59:12 UTC.')
step('29.1', 'Install a pinned, verified Vector without starting the demo config',
     'A release at least two weeks old, checksum-verified, held, and installed so the package\'s demo pipeline never runs.',
     [('on wazuh-1 (.202.160), as root (as run)', r"""
# vector_0.61.0-1_amd64.deb downloaded with the release SHA256SUMS; the sha256 matched before install
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod 755 /usr/sbin/policy-rc.d     # block service start during install
dpkg -i vector_0.61.0-1_amd64.deb
rm -f /usr/sbin/policy-rc.d
apt-mark hold vector
usermod -aG wazuh vector                          # read /var/ossec/logs/alerts (dirs 750/770, file 640)
gpasswd -d vector adm; gpasswd -d vector systemd-journal    # the package adds these; the lake needs neither
id vector                                         # -> groups vector,wazuh only
install -d -m 0750 -o root -g vector /etc/vector/secrets
""")],
     check='As run: <code>vector --version</code> = 0.61.0; <code>apt-mark showhold</code> lists vector; <code>id vector</code> shows only <code>vector,wazuh</code>; the demo config never started.',
     note='The <code>wazuh</code> group can write <code>/var/ossec/logs</code>; the systemd drop-in in 29.2 (<code>ReadOnlyPaths=/var/ossec</code>) is what makes the access read-only in practice.',
     nv=False)
step('29.2', 'Secret, configuration and hardening drop-in',
     'The SCRAM password is read by Vector\'s directory secret backend from a file, so it is neither in the config nor in the environment.',
     [('secret file from Vault creds/apps/kafka-ksec/datalake/svc-lake-wazuh#password (alone on stdin, no trailing newline)', r"""
python vault2.py get creds apps/kafka-ksec/datalake/svc-lake-wazuh password \
  | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.160 "sudo -n install -m 0640 -o root -g vector /dev/stdin /etc/vector/secrets/ksec_wazuh"
: > /etc/default/vector                      # empty: no secret in the environment
"""), ('/etc/vector/vector.yaml (root:vector 0640) = configs/datalake/vector/vector.yaml; key settings', r"""
secret.creds:         type directory, path /etc/vector/secrets, remove_trailing_whitespace true
sources.wazuh_alerts: type file, include /var/ossec/logs/alerts/alerts.json, read_from: end, max_line_bytes 1048576,
                      fingerprint.strategy: checksum (survives the daily rename/recreate of alerts.json)
transforms.wazuh_key: remap; sets .alert_id from the alert's "id"
sinks.ksec:           kafka, topic lake.wazuh.alerts.v1, key_field alert_id, encoding.codec text (original line verbatim),
                      compression zstd, acknowledgements.enabled true, librdkafka acks=all, enable.idempotence=true,
                      message.timeout.ms 120000, sasl SCRAM-SHA-512 svc-lake-wazuh password "SECRET[creds.ksec_wazuh]",
                      tls ca_file /usr/local/share/ca-certificates/clrootca.crt verify_certificate+verify_hostname,
                      buffer disk 2 GiB when_full: block
"""), ('/etc/systemd/system/vector.service.d/10-lake-hardening.conf (root 0644)', r"""
[Service]
ProtectSystem=strict
ReadOnlyPaths=/var/ossec
ReadWritePaths=/var/lib/vector
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
MemoryMax=1G
"""), ('validate and start', r"""
sudo -u vector vector validate --no-environment /etc/vector/vector.yaml
systemctl daemon-reload; systemctl enable --now vector; journalctl -u vector -n 50 --no-pager
""")],
     check='As run: <code>validate</code> passed; active since 06:59:12 UTC with 0 errors or warnings and 0 restarts; about 62 MiB RSS; disk buffer about 4 MB.',
     note='<b>Gotcha:</b> env interpolation <code>${KSEC_WAZUH_PASSWORD}</code> from <code>/etc/default/vector</code> failed SCRAM auth on 0.61.0, although the value\'s hash matched the Vault value and the same value written literally passed. The directory secret backend avoids interpolation. <b>Gotcha:</b> a debug config placed in a root-only temp dir is unreadable by the <code>vector</code> user; use <code>/var/lib/vector</code>. Wazuh-1 must reach ksec1-3:9094 (PPSM row in section 35).',
     nv=False)
step('29.3', 'Prove: messages land and the indexer still ingests',
     'The lake must not cost the existing SIEM anything.',
     [r"""
# end offsets twice, 10 min apart (svc-lake-nifi client on ksec1 via the .202.12 jump; never reset a group)
$K/kafka-get-offsets.sh --bootstrap-server $B --command-config <client props> --topic lake.wazuh.alerts.v1 --time latest
# structure-only sample: read with --partition N --offset earliest (NO consumer group), print key form and key names only
# Wazuh indexer: wazuh-alerts doc count still rises (admin cert, _count)
"""],
     check='As run: <b>+5,479 records in 10 min</b> (07:23:01 &rarr; 07:33:15 UTC) across all 3 partitions; key = Wazuh <code>id</code>, value = the original alert JSON. A full read at 08:2x UTC: 47,881 records, 47,880 unique ids, <b>no id twice</b>. Indexer count kept rising (207,707 at 06:53 &rarr; 213,471 at 07:04).',
     note='<b>One-off:</b> the first record (partition 2, offset 0) is an 893-byte fragment starting <code>:</code>, the tail of the line Wazuh was writing when Vector opened the file at EOF. NiFi quarantines it (30.6); it does not recur.',
     nv=False)
step('29.4', 'Prove log rotation',
     'alerts.json is renamed and recreated every night at 00:00; the checksum fingerprint must follow it without a gap or a replay.',
     [r"""
journalctl -u vector --since "today 00:00" | grep -iE 'found new file|rotat|checksum'
# end offsets before 00:00 and at 00:10: the rate is unchanged, no burst (a replay would double the rate)
du -sh /var/lib/vector                                  # disk buffer stays small when KSEC is healthy
"""],
     check='After the 00:00 rotation production continues at the normal rate with no gap and no burst; then remove <code>/tmp/wz-count.sh</code> from wazuh-1.')
end()

# ------------------------------------------------------------------ 30
section('s30', '30', 'Data lake: NiFi process group lake-security-v1, processor by processor',
        'Design spec: <code>configs/datalake/nifi/README.md</code>. <b>As-built source of truth:</b> <code>configs/datalake/nifi/build-lake-security-v1.py</code>, a stdlib-only NiFi REST builder run on nific1 as root. Its commands: <code>build</code>, <code>start-sources</code>/<code>stop-sources</code>, <code>ch-prep</code>, <code>route-4xx</code>, <code>start-sink</code>/<code>stop-sink &lt;siem|net|metrics&gt;</code>, <code>drop-sink-queues</code>, <code>status</code>, <code>teardown</code>. It never reads or edits another group. It embeds <code>nifi/groovy/*.groovy</code>, <code>nifi/jolt/*.json</code> (v2; Rick\'s originals in <code>jolt/v1-rick/</code>) and <code>nifi/jsonschema/*.json</code>. NiFi 2.12.0 on nific1 .105 (primary) and nific2 .106. Built 2026-11-24 07:16-07:47 UTC; sources running since 07:19/07:21, sinks since 07:41/07:45/07:46.')
step('30.1', 'Preconditions, the Graylog token and the NiFi admin token',
     'Avoids building into a degraded cluster or colliding with an existing group; the Graylog token is the only new credential outside KSEC.',
     [r"""
# read-only probe on nific1 (as run): both nodes CONNECTED, no lake-security-v1, no parameter contexts, 11 root groups,
#   App Server 20,009 queued (pre-existing), 8 invalid processors (pre-existing), 0 bulletins, / 8.1 GB free
# Graylog 7.2.2: user svc-lake-graylog-api (Reader role) with VIEW shares on exactly these 4 streams, one token op1065-nifi-lake
#   Windows 67f497e1b18670028e430667 | Ubuntu 67f49ceeb18670028e433eab | "Unifi Steam" 67f4a24fb18670028e436a8c | UDM NETFLOW STREAM 69e590a5288573c4bfafbc35
#   -> Vault creds/apps/lake/graylog-api (username, user_password, graylog_user_id, api_token, api_token_id, streams, url)
# NiFi API token for claude.admin, password on stdin only -> /run/dl14-nifi/token (root 0600, tmpfs) on nific1
<password> | ssh nific1 'sudo bash nifi-token.sh'      # POST /nifi-api/access/token, curl --data-urlencode password@-
"""],
     check='As run: the token reads the 4 streams and gets <b>403</b> on NiFi Logs, Default Stream and All Investigation messages. Throughput gate GO: the largest stream (Unifi Steam) returned 3,548 messages for a 5-minute window in 8 pages, 0.78 s.',
     note='<b>Gotcha:</b> Graylog did not honour the token TTL request; the token has <b>no expiry</b>. Rotate it with /pu. Graylog 7.2.2 has no usable Kafka output (Enterprise only), which is why NiFi pulls.',
     nv=False)
step('30.2', 'Truststore on both nodes, then build with the secrets on stdin',
     'Every secret becomes a <b>sensitive</b> parameter. The builder reads them as one JSON object on stdin, never from a file or the command line, and never prints them.',
     [('truststore (int-EXAMPLE-CA only) on nific1 AND nific2; password alone on stdin from Vault creds/apps/lake/nifi-truststore#password', r"""
# dl14-truststore.sh: refuses unless the CA SHA-256 fingerprint is 8A:8C:AC:AA:...:1E:67:E9 and the file does not exist
keytool -importcert -noprompt -alias int-EXAMPLE-CA -file /usr/local/share/ca-certificates/clrootca.crt \
  -keystore /opt/nifi/current/conf/lake-ksec-truststore.p12 -storetype PKCS12 -storepass:file /run/dl14-ts/p   # shredded after
chown nifi:nifi /opt/nifi/current/conf/lake-ksec-truststore.p12; chmod 0640 /opt/nifi/current/conf/lake-ksec-truststore.p12
"""), ('build (on nific1 as root; /tmp/dl14 holds the builder, groovy/*.groovy, jolt/*.json)', r"""
# dl14-secrets-json.py composes from Vault and refuses a terminal:
#   {"ksec_graylog","ksec_unifi","ksec_nifi"} <- creds/apps/kafka-ksec/datalake/svc-lake-{graylog,unifi,nifi}#password
#   graylog_token <- creds/apps/lake/graylog-api#api_token ; truststore_password <- creds/apps/lake/nifi-truststore#password
#   metrics_salt  <- creds/apps/lake/metrics-salt#salt
python dl14-secrets-json.py | ssh nific1 'sudo -n python3 -I -B /tmp/dl14/build-lake-security-v1.py build /tmp/dl14'
ssh nific1 'sudo -n python3 -I -B /tmp/dl14/build-lake-security-v1.py status'
"""), ('parameters (non-secret values shown; every password sensitive, its description names the Vault path)', r"""
KSEC_BOOTSTRAP           ksec1.int.example.internal:9094,ksec2.int.example.internal:9094,ksec3.int.example.internal:9094
KSEC_TRUSTSTORE_PATH     /opt/nifi/current/conf/lake-ksec-truststore.p12      KSEC_TRUSTSTORE_PASSWORD  (sensitive)
KSEC_NIFI_USERNAME       svc-lake-nifi       KSEC_NIFI_PASSWORD      (sensitive)
KSEC_GRAYLOG_USERNAME    svc-lake-graylog    KSEC_GRAYLOG_PASSWORD   (sensitive)
KSEC_METRICS_USERNAME    svc-lake-unifi      KSEC_METRICS_PASSWORD   (sensitive)
GRAYLOG_API_TOKEN        (sensitive)         METRICS_SALT            (sensitive; HMAC key for client pseudonyms)
CH_HTTPS                 https://lake.int.example.internal:8443         (set by ch-prep, 30.6)
CH_INGEST_USERNAME       ingest_nifi         CH_INGEST_PASSWORD      (sensitive; creds/apps/clickhouse/chdl-1#ingest_nifi, set by ch-prep)
TOPIC_WAZUH lake.wazuh.alerts.v1  TOPIC_GRAYLOG lake.graylog.events.v1  TOPIC_NETFLOW lake.unifi.flows.v1
TOPIC_METRICS lake.unifi.metrics.v1  TOPIC_DLQ lake.nifi.dlq.v1
# not in NiFi on purpose: KSEC_WAZUH_PASSWORD (only Vector uses it), PROMETHEUS_READ_TOKEN (prom.int reads need no auth)
""")],
     check='As run: context <code>lake-prod</code> and group <code>lake-security-v1</code> created, 4 services, 32 processors, all stopped; every password shows as sensitive. <code>keytool -list</code> shows one entry <code>int-EXAMPLE-CA</code> on both nodes.',
     note='<b>Gotcha:</b> NiFi parses <code>#{...}</code> anywhere in a property, <b>including comments inside a Groovy Script Body</b>. A header comment that mentioned <code>#{GRAYLOG_API_TOKEN}</code> made the processor invalid (sensitive parameter in a non-sensitive property). Never write <code>#{</code> in script comments. <b>Gotcha:</b> a <code>lake-prod</code> update request must restate <code>"sensitive": true</code> for a sensitive parameter, or NiFi answers 409 (cannot change sensitivity).',
     nv=False)
step('30.3', 'Controller services (inside the group only)',
     'SASL lives on the Kafka connection service, not on the processors; one service per principal keeps identities separate. Nothing outside the group is reused or changed.',
     [r"""
lake int-EXAMPLE-CA trust              StandardRestrictedSSLContextService  Truststore #{KSEC_TRUSTSTORE_PATH}, PKCS12, #{KSEC_TRUSTSTORE_PASSWORD}, TLSv1.2
KSEC producer svc-lake-graylog    Kafka3ConnectionService  #{KSEC_BOOTSTRAP}; SASL_SSL; SCRAM-SHA-512; #{KSEC_GRAYLOG_USERNAME}/#{KSEC_GRAYLOG_PASSWORD};
                                                           SSL context above; default.api.timeout.ms 60 s, max.block.ms 30 s, ack.wait.time 30 s
KSEC producer svc-lake-unifi      Kafka3ConnectionService  same, #{KSEC_METRICS_USERNAME}/#{KSEC_METRICS_PASSWORD}
KSEC consumer+DLQ svc-lake-nifi   Kafka3ConnectionService  same, #{KSEC_NIFI_USERNAME}/#{KSEC_NIFI_PASSWORD}  (reads 4 topics, writes only the DLQ)
"""],
     check='As run: all four enabled VALID on both nodes when their branches started. While a service is disabled, every processor that uses it shows "Controller Service ... is disabled"; that is expected, not a fault.',
     nv=False)
step('30.4', 'Source branch: Graylog pull (4 streams) -> KSEC',
     'Fixed, contiguous time windows with a durable watermark: no gap and no silent loss. A window is re-pulled until Kafka has acknowledged every page of it.',
     [('processors and connections as built', r"""
Graylog poll tick (60 s, primary)            GenerateFlowFile, PRIMARY node, every 60 s, 0 B
Graylog pull (4 streams, watermark+ack)      ExecuteGroovyScript, ALL nodes (input only exists on the primary), every 5 s, 1 task,
                                             Failure Strategy rollback
    Script Body = graylog-pull.groovy; dynamic graylog_token (SENSITIVE) = #{GRAYLOG_API_TOKEN}; CTL.ssl = lake int-EXAMPLE-CA trust
    per stream: window [watermark, now-90 s), max 10 min; GET /api/search/universal/absolute (token as Basic <token>:token),
    pages of 500 sorted by timestamp, offset cap 9,500; all pages of a window released only if every page was fetched;
    event_id = "graylog-" + gl2_message_id; flows: nf_* fields copied to src_addr/dst_addr/src_port/dst_port/protocol/bytes/packets;
    a flow without nf_bytes -> failure/HOLD (never a fabricated 0); an API error -> bulletin + same window retried next poll;
    watermark in CLUSTER state, advanced only after all pages acked; an un-acked window is re-pulled after 10 min
Publish Graylog -> KSEC (events|flows)       PublishKafka, KSEC producer svc-lake-graylog,
    Topic = ${lake.target:equals('flows'):ifElse('lake.unifi.flows.v1','lake.graylog.events.v1')}
    acks all, zstd, Message Demarcator newline, Transactions Enabled FALSE, max.request.size 1 MB, Failure Strategy Route to Failure
connections: tick -> pull (10); pull success -> publish; publish success -> pull ("kafka acks -> watermark")
             pull failure -> HOLD Graylog pull failures ; publish failure -> HOLD Graylog publish failures
HOLD ...                                     LogAttribute that is never started: its input queue IS the visible failure queue
""")],
     check='As run: <b>lake.graylog.events.v1 +9,354</b> and <b>lake.unifi.flows.v1 +27</b> in 10 min (07:23 &rarr; 07:33 UTC); records are the full Graylog message plus <code>event_id</code>, <code>stream</code>, <code>stream_id</code>, <code>site</code>; both HOLD queues 0.',
     note='<b>Gotcha:</b> NiFi does <b>not</b> substitute <code>#{param}</code> inside an Expression Language string literal. The first Topic Name <code>ifElse(\'#{TOPIC_NETFLOW}\',\'#{TOPIC_GRAYLOG}\')</code> asked KSEC for a topic literally named <code>#{TOPIC_GRAYLOG}</code>; KSEC refused ("Topic authorization failed", auto-create off) and the publisher hung on metadata until its thread was terminated. Use literal topic names in EL. <b>Gotcha:</b> NiFi 2.12 refuses <i>Primary node only</i> on a processor with incoming connections; make only the tick primary. <b>Gotcha:</b> <code>Transactions Enabled</code> defaults to true and needs TransactionalId ACLs that KSEC does not grant; set it false (idempotent acks=all stays). Contiguous windows (no 2-minute overlap) keep duplicates out of non-deduplicating tables; the 90 s lag covers Graylog indexing delay.',
     nv=False)
step('30.5', 'Source branch: Prometheus unpoller pull -> KSEC',
     'Four allowlisted gauges at exact 5-minute boundaries; client identities become a keyed pseudonym, so no MAC, IP or client name leaves Prometheus.',
     [r"""
unpoller poll tick (300 s, primary)          GenerateFlowFile, PRIMARY, every 300 s
unpoller pull (4 metrics, pseudonymised)     ExecuteGroovyScript, ALL nodes, every 5 s, 1 task, rollback
    Script Body = prom-pull.groovy; dynamic metrics_salt (SENSITIVE) = #{METRICS_SALT}; CTL.ssl = lake int-EXAMPLE-CA trust
    metrics: unpoller_client_receive_rate_bytes, unpoller_client_transmit_rate_bytes (bytes/s), unpoller_client_radio_signal_db (dB),
             unpoller_device_cpu_utilization_ratio (ratio)
    one instant query per metric per 5-min boundary after the watermark (max 12 = 1 h catch-up); NaN/Inf dropped
    target: client "c-" + first 16 hex of HMAC-SHA256(salt, mac) ; device "d-" + device name
    record {sample_id, timestamp, metric, value, site_name, target, job, unit}; sample_id = sha256(metric|target|boundary)[:32]
Publish unpoller samples -> KSEC             PublishKafka, KSEC producer svc-lake-unifi, Topic #{TOPIC_METRICS}, settings as 30.4
connections as 30.4 (acks back to the pull; HOLD unpoller pull failures / publish failures)
"""],
     check='As run: <b>lake.unifi.metrics.v1 +1,182</b> in 10 min; a sampled record has exactly 8 keys <code>job, metric, sample_id, site_name, target, timestamp, unit, value</code> and <b>no</b> <code>mac</code>, <code>ip</code>, <code>name</code>, <code>oui</code> or <code>hostname</code>.',
     nv=False)
step('30.6', 'Sink branches: point at ClickHouse, normalise, validate',
     'Each branch maps records to the exact table columns, rejects anything else before ClickHouse sees it, batches and inserts over HTTPS. The target table is fixed per branch, never taken from a message.',
     [('ch-prep (all sinks stopped; ingest_nifi password alone on stdin as {"ch_ingest": ...})', r"""
python vault2.py get creds apps/clickhouse/chdl-1 ingest_nifi | python -c "import json,sys; sys.stdout.write(json.dumps({'ch_ingest': sys.stdin.read()}))" \
  | ssh nific1 'sudo -n python3 -I -B /tmp/dl14/build-lake-security-v1.py ch-prep /tmp/dl14'
#  -> CH_HTTPS https://lake.int.example.internal:8443, CH_INGEST_USERNAME ingest_nifi, CH_INGEST_PASSWORD (sensitive)
#  -> loads the v2 Jolt specs, inserts "Validate <tag> row (JSON Schema, exact columns)" between Jolt and Merge,
#     adds &date_time_input_format=best_effort to each INSERT URL
"""), ('per branch, as built', r"""
Consume siem (group lake-nifi-siem)      ConsumeKafka, KSEC consumer+DLQ, Topics #{TOPIC_WAZUH},#{TOPIC_GRAYLOG}, FLOW_FILE,
                                         Commit Offsets true, auto.offset.reset earliest, Max Uncommitted 1 MB / 100 ms, USE_VALUE
  Route siem by kafka.topic              RouteOnAttribute: wazuh -> Jolt wazuh-alert ; graylog -> Jolt graylog-security ; unmatched -> HOLD
Consume net (group lake-nifi-net)        ConsumeKafka #{TOPIC_NETFLOW}  -> Jolt graylog-netflow
Consume metrics (group lake-nifi-metrics) ConsumeKafka #{TOPIC_METRICS} -> Jolt unpoller-sample
Jolt <spec> (v2)                         JoltTransformJSON chain: shift into columns + raw; severity map (Wazuh level 0-3 1, 4-6 2, 7-9 3,
                                         10-12 4, 13-15 5; Graylog syslog level 0-2 5, 3 4, 4 3, 5 2, 6-7 1; missing 0); defaults
                                         (site example, empty strings); modify-overwrite-beta type coercion; failure -> HOLD
Validate <tag> row (JSON Schema)         ValidateJson, DRAFT_2020_12, schema = nifi/jsonschema/<siem-ocsf-event|net-flow|metrics-unpoller-sample>.json
                                         additionalProperties false, every column required and typed; invalid/failure -> HOLD (quarantine)
Merge <tag> NDJSON (100 / 1 MB / 2 s)    MergeContent, Bin-Packing, Binary Concatenation, Demarcator newline, 100 entries, 1 MB, 2 s, 5 bins
INSERT <table> (JSONEachRow)             InvokeHTTP POST #{CH_HTTPS}/?query=INSERT%20INTO%20<table>%20FORMAT%20JSONEachRow&date_time_input_format=best_effort
                                         X-ClickHouse-User #{CH_INGEST_USERNAME}, X-ClickHouse-Key #{CH_INGEST_PASSWORD} (sensitive),
                                         application/x-ndjson, SSL context above, connect 10 s, read 60 s, failure penalization on
    Retry + Failure -> back into itself (penalised 30 s) ; No Retry (4xx) -> Route <tag> 4xx (30.7) ; Response (2xx) -> LogAttribute ;
    Original auto-terminated (the 2xx copy)
    tables: siem.ocsf_events_local | net.flows_local | metrics.unpoller_samples_local
Publish DLQ -> lake.nifi.dlq.v1          PublishKafka, KSEC consumer+DLQ (svc-lake-nifi), #{TOPIC_DLQ}; failure -> HOLD DLQ publish failures
""")],
     check='As run: of the first 52,969 siem records, 52,968 passed Jolt and ValidateJson. The 1 failure was the Vector startup fragment (29.3), held in <code>HOLD siem transform/merge failures</code>.',
     note='<b>Why not UpdateRecord + ValidateRecord (design README):</b> ValidateRecord <b>writes valid rows with its validation schema</b>, so the nested <code>raw</code> JSON column (365-day raw retention) would be dropped or mangled. Jolt does the mapping, severity and coercion; ValidateJson checks the exact key set and passes the content through unchanged. Rick\'s original specs are kept in <code>jolt/v1-rick/</code>. Wazuh <code>site</code> is the estate (<code>example</code>); the agent stays in <code>raw</code>.',
     nv=False)
step('30.7', 'Route 4xx by status: only bad data reaches the DLQ',
     'A grant or configuration fault answers 401/403/404 for every row. Sent to the DLQ, it floods it; held, it waits for the fix and replays cleanly.',
     [r"""
ssh nific1 'sudo -n python3 -I -B /tmp/dl14/build-lake-security-v1.py route-4xx'      # all sink queues empty first
# per branch: InvokeHTTP "No Retry" -> Route <tag> 4xx: 400 -> DLQ, other -> HOLD   (RouteOnAttribute)
#   bad_data = ${invokehttp.status.code:equals('400')}  -> Publish DLQ -> lake.nifi.dlq.v1
#   unmatched (401/403/404/...)                         -> HOLD <tag> ClickHouse config/auth 4xx (never started)
"""],
     check='As run: three routers and three HOLDs created; since then every insert has been 2xx, and the DLQ and all three config/auth HOLDs have stayed at 0.',
     note='<b>Incident that caused this step (07:34 UTC):</b> the first siem start sent every batch to ClickHouse and got <b>HTTP 403</b>: <code>ingest_nifi: Not enough privileges ... SELECT(time, source, rule_id) ON siem.ocsf_events_local: while pushing to view siem.mv_alerts_rule_hour</code>. Rollup views ran as the inserting user, and ingest_nifi is INSERT-only. Fix on ClickHouse: the four views use <code>SQL SECURITY DEFINER</code> (26.1b). <b>39,560 rows</b> had gone to the DLQ within a minute (the publisher splits on newlines, one record per row). They are superseded and left to age out (7 d).',
     nv=False)
step('30.8', 'Start one sink at a time and prove it in ClickHouse',
     'Each branch is proven by counting rows in ClickHouse, not by NiFi being green.',
     [r"""
B="sudo -n python3 -I -B /tmp/dl14/build-lake-security-v1.py"
ssh nific1 "$B start-sink siem"       # enables the consumer service, starts the DLQ publisher, then the branch from INSERT back to Consume
# as lake_admin on chdl-1 (ingest_nifi cannot SELECT):
#   SELECT source, count(), uniqExact(event_id), min(time), max(time) FROM siem.ocsf_events GROUP BY source
#   SELECT count() FROM net.flows ; SELECT count() FROM metrics.unpoller_samples      (both must be 0 before their start)
ssh nific1 "$B start-sink net"        # only after siem checks out
ssh nific1 "$B start-sink metrics"
ssh nific1 "$B status"                # INSERT in/out, DLQ in, HOLD queues, bulletins
"""],
     check='As run: siem 07:41:28, net 07:45:09, metrics 07:46:26 UTC, all inserts 2xx (ClickHouse query_log: 0 errors since 07:40, user ingest_nifi from .105/.106). At 07:55:47, with count = uniqExact everywhere: siem graylog_security 35,813, wazuh_alerts 35,862; net.flows 99; metrics.unpoller_samples 4,736. <b>chdl-1 patch reboot 07:54:37:</b> 11 ConnectException bulletins (07:55:07-09) went round the Retry/Failure loop and inserted when ClickHouse returned at about 07:55:20. DLQ +0, HOLDs 0, no duplicates.',
     note='<b>Lesson (duplicates):</b> a ClickHouse INSERT into a table with views is <b>not atomic</b>. Each 403 batch had already committed its 100 rows to <code>siem.ocsf_events_local</code> before the view push failed. The recovery reset <code>lake-nifi-siem</code> to earliest on the assumption that nothing had landed, and inserted ~40,862 rows a second time. Kimi removed them with <code>OPTIMIZE TABLE siem.ocsf_events_local FINAL DEDUPLICATE BY source, time, event_id</code>; rollups were unaffected. <b>Before replaying a HOLD queue or resetting a consumer group after failed inserts, count what the failures left in the target.</b> A full read of the Wazuh topic showed no id appears twice at the source, so the 753 pairs that differed in <code>raw</code> were the same record inserted twice (a ClickHouse per-part JSON representation difference, not data). Proposal in out/dl-14: ReplacingMergeTree raw tables for replay safety.',
     nv=False)
step('30.9', 'Prove nothing else changed, and clean up throwaway consumer groups',
     'The lake must leave every existing flow exactly as it was, and must not leave stale groups on the lag dashboards.',
     [r"""
ssh nific1 'sudo -n bash /tmp/dl14/nifi-probe.sh'     # root groups, queues, invalid count, bulletins, disk
# throwaway groups (structure samplers, analyses): delete with kafka-admin ONLY after a no-members check
python vault2.py get secret kafka-sasl/kafka-admin password | ssh ksec1 'sudo bash /tmp/dl14-grpdel.sh lake-nifi-dl14sample lake-nifi-dl14dupe'
#   dl14-grpdel.sh refuses any group not named lake-nifi-dl14*, requires "has no active members", prints the tool's own result line
"""],
     check='As run: App Server still 20,009 queued, sentinel 7 running / 1 stopped, other groups unchanged; cluster invalid 12 = 8 pre-existing + 4 of ours (later 0 of ours once the consumer service was enabled). Both throwaway groups deleted; 0 <code>lake-nifi-dl14*</code> groups left.',
     note='<b>Gotcha:</b> <code>svc-lake-nifi</code> has READ but not DELETE on <code>lake-nifi-</code> groups, and <code>kafka-consumer-groups --delete</code> <b>exits 0 even when authorisation fails</b>. An "&amp;&amp; echo deleted" therefore lies; check the tool\'s output line. Better: read samples with <code>--partition N --offset earliest</code> and no group at all. <b>Gotcha:</b> scripts written on Windows must be <code>sed \'s/\\r$//\'</code> + <code>bash -n</code> checked before upload. A CRLF script aborts mid-way, after it may already have written a credential file, so the cleanup line never runs.',
     nv=False)
step('30.10', 'Flow export, the HTTP 400 test and the alerts',
     'Non-disruptive proofs only: production KSEC, ClickHouse and the sources are never taken down on purpose.',
     [('flow definition (no secrets) and the id map', r"""
# GET /nifi-api/process-groups/<lake-security-v1>/download?includeReferencedServices=true  -> 235,664 bytes
# checked on nific1 against the REAL secret values from Vault (stdin): no value and no 12-char prefix occurs; 7 sensitive params, 0 with a value
configs/datalake/nifi/lake-security-v1.flow.json     # importable flow definition (sensitive parameters empty)
configs/datalake/nifi/lake-security-v1.ids.json      # pg / context / service / processor ids; the builder's run-control commands
                                                     # read it from /run/dl14-nifi/ids.json (copy it there, root 0600)
"""), ('HTTP 400 path (one-shot, temporary processor deleted afterwards)', r"""
# temporary GenerateFlowFile "TEST dl14 HTTP 400" -> INSERT metrics... ; Custom Text = one row with sample_id dl14-test-400 and an
# unparseable time; run-status RUN_ONCE ; then stop INSERT metrics for ~3 s, delete the connection + processor, start it again
"""), ('Grafana alert rules (folder Platform, group datalake-1065-dl14, labels op=1065 stack=datalake, receiver James email)', r"""
p1065-nifi-hold      max by (destination_name) (nifi_amount_items_queued{component_type="Connection",
                       parent_id="<lake-security-v1 id>", destination_name=~"HOLD.*"}) > 0   for 10m, NoData OK
p1065-dlq-growth     sum(kafka_topic_partition_current_offset{topic="lake.nifi.dlq.v1"}) - same offset 15m > 0   for 1m
p1065-source-stall   per topic, lake.(wazuh.alerts|graylog.events|unifi.metrics).v1 offset now - offset 20m < 1   for 5m
                     (lake.unifi.flows.v1 excluded: low volume, can pause legitimately)
""")],
     check='As run: the export contains no secret. The 400 test (08:27:57 UTC) gave ClickHouse <b>HTTP 400</b> &rarr; <code>Route metrics 4xx</code> &rarr; DLQ; DLQ +2 (39,561 &rarr; 39,563); HOLDs 0; inserts kept flowing; no bulletins. The DLQ rule went pending at once and fired to James. The HOLD and stall rules evaluate normally on live data.',
     note='<b>Gotcha:</b> <code>RUN_ONCE</code> on a cluster runs the processor <b>on every node</b>, so the one-row test produced 2 rows (one per node). <b>Gotcha:</b> NiFi will not delete a connection whose destination is running; stop the destination for a moment. <b>Design change made with the alerts:</b> a transient Graylog/Prometheus API error (for example the Graylog HTTP 500 on all 4 streams at about 08:03 UTC) is now a NiFi <b>bulletin plus a retry of the same window</b>, not a HOLD FlowFile. The watermark held and the next poll recovered, so a HOLD item would only have paged after the fault had cleared. A persistent source fault shows as <code>p1065-source-stall</code>. NetFlow records without bytes are data and still go to HOLD. <b>Not simulated on purpose (production):</b> KSEC broker outage, Graylog/Prometheus down for a long time, ClickHouse 429/500/timeout. A ClickHouse outage is covered by the chdl-1 reboot ride-through (30.8). The rest is untested; the design routes them to the Retry loop (5xx/timeout) or the stall alert.',
     nv=False)
end()

# ------------------------------------------------------------------ 31
section('s31', '31', 'Data lake: Grafana',
        'Built 2026-11-24 (out/dl-16-grafana.md) on the DevNet Grafana 13.3.1 (monitoring .202.80, <code>/opt/monitoring</code>, compose service <code>grafana</code>): the official ClickHouse plugin, a data source over <b>native TLS 9440</b> as the read-only <code>grafana_ro</code>, and three dashboards in folder "Data Lake". Files: <code>configs/datalake/grafana/</code> (<code>datasource-clickhouse-lake.yaml.tmpl</code>, <code>build_lake_dashboards.py</code>, <code>lake-siem.json</code>, <code>lake-network.json</code>, <code>lake-ingest-health.json</code>). The older <code>access/grafana-datasource.yaml.tmpl</code> (8443, <code>svc_lake_grafana</code>) is superseded.')
step('31.1', 'Install the plugin (pinned) into the Grafana data volume',
     'Grafana keeps plugins in its <code>graf-data</code> volume, so a container restart (not a recreate) loads it and the compose file stays unchanged. 4.23.4 (2026-10-30) was chosen; 4.23.5 was exactly 14 days old and skipped.',
     [r"""
curl -s -A generic-client https://grafana.com/api/plugins/grafana-clickhouse-datasource/versions | jq -r '.items[:6][] | "\(.version) \(.createdAt)"'
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.80
df -h /                                           # check space first (1.7 GB free at build; plugin 42 MB)
sudo docker exec grafana grafana cli plugins install grafana-clickhouse-datasource 4.23.4
sudo docker restart grafana                       # restart only, NOT a recreate
sudo docker exec grafana wget -qO- http://localhost:3000/api/health
sudo docker logs --since 2m grafana 2>&1 | grep 'pluginId=grafana-clickhouse-datasource'
"""],
     check='Verified 2026-11-24: plugin 4.23.4 installed and registered; Grafana down 07:13:43-07:13:57 UTC (about 14 s), only the grafana container restarted.',
     nv=False,
     note='The monitoring host root filesystem was at 97 % (about 1.7 GB free): free space before the next plugin or image pull (separate ticket).')
step('31.2', 'Data source "ClickHouse Lake" (uid clickhouse-lake)',
     'Native protocol on 9440 is the plugin\'s default, compressed and best-tested path; ufw on chdl-1 already allows .80. HTTPS 8443 remains the fallback (<code>protocol: http</code>, <code>port: 8443</code>). TLS is verified against int-EXAMPLE-CA only (fingerprint <code>8A:8C:AC:AA:...:1E:67:E9</code>, expires 2030-10-21), taken from the CA bundle already mounted in the container.',
     [('CA check from .80', r"""
echo | openssl s_client -connect lake.int.example.internal:9440 -servername lake.int.example.internal \
  -verify_hostname lake.int.example.internal -CAfile /opt/monitoring/grafana/oidc-ca-bundle.crt 2>/dev/null | grep 'Verify return'
"""), ('API call as run (secrets read inside the script from Vault, never printed)', r"""
POST https://graph.int.example.internal/api/datasources
Authorization: Basic <Grafana admin_user:admin_password from Vault creds/apps/grafana/devnet>
{"name":"ClickHouse Lake","uid":"clickhouse-lake","type":"grafana-clickhouse-datasource","access":"proxy",
 "jsonData":{"host":"lake.int.example.internal","port":9440,"protocol":"native","secure":true,
   "username":"grafana_ro","defaultDatabase":"siem","tlsSkipVerify":false,"tlsAuthWithCACert":true,"tlsAuth":false,
   "dialTimeout":"10","queryTimeout":"25"},
 "secureJsonData":{"password":"<Vault creds/apps/clickhouse/chdl-1#grafana_ro>","tlsCACert":"<int-EXAMPLE-CA PEM>"}}
# update: PUT /api/datasources/uid/clickhouse-lake (same body)
GET /api/datasources/uid/clickhouse-lake/health
"""), ('rebuild alternative: provisioning file rendered from configs/datalake/grafana/datasource-clickhouse-lake.yaml.tmpl', r"""
# placeholders GRAFANA_RO_PASSWORD (Vault creds/apps/clickhouse/chdl-1#grafana_ro) and INT_CL_CA_PEM; never commit the rendered file
""")],
     check='Verified: <code>{"message":"Data source is working","status":"OK"}</code>; <code>Verify return code: 0 (ok)</code> on 9440.',
     nv=False,
     note='<b>Two pitfalls found and fixed.</b> (1) <code>readonly=1</code> breaks every query: the plugin always sends <code>max_execution_time</code>, and with <code>grafana_limits</code> at readonly=1 each query failed with <code>code 164: Cannot modify \'max_execution_time\' setting in readonly mode</code> while the health check still passed. The ClickHouse seat changed <code>grafana_limits</code> to <code>readonly = 2</code>, <code>max_execution_time = 30 MAX 30</code>, <code>max_memory_usage = 2 GiB CONST</code> (INSERT and DDL still denied). After any profile change, re-save the data source: pooled sessions keep the old profile. (2) With <code>queryTimeout</code> unset the plugin sends 60 s &rarr; <code>code 452 ... shouldn\'t be greater than 30</code>; set <code>queryTimeout: "25"</code>.')
step('31.3', 'Folder and three dashboards',
     'Generated by a script that holds no secrets and refers to the data source by uid only, then exported back from Grafana so the JSON in Git is exactly what runs.',
     [r"""
export MSYS_NO_PATHCONV=1           # Git Bash would rewrite /api/... into C:/Program Files/Git/api/...
POST /api/folders          {"uid":"data-lake","title":"Data Lake"}
POST /api/dashboards/db    {"dashboard": <configs/datalake/grafana/lake-siem.json>, "folderUid":"data-lake", "overwrite":true}
#                          same for lake-network.json and lake-ingest-health.json
# grafana_ro needs (applied by the ClickHouse seat): SELECT on siem.*, net.*, metrics.*; SELECT on system.parts, system.merges,
#   system.disks; SELECT on ops.query_health (a view over system.query_log WITHOUT query text; raw query_log is not granted)
"""],
     check='Verified: <code>/d/lake-siem</code>, <code>/d/lake-network</code>, <code>/d/lake-ingest-health</code> on https://graph.int.example.internal. All 26 panel queries and 2 variable queries were posted to <code>/api/ds/query</code> (now-7d) with variables at All and at specific values: <b>56 runs, 0 failures</b>. With empty tables every query returns 0 rows or a 0 count with no error; variables fall back to the All sentinel.',
     nv=False,
     note='Contents: <b>SIEM</b> (source / severity / bucket variables; event, High+, agent and rule counts; events by OCSF severity; Wazuh alerts by <code>raw.rule.level</code>; events per hour from the rollup; top rules; top agents; latest high-severity events). <b>Network</b> (NetFlow bytes/packets per hour; top talkers from the rollup; top destinations and conversations from raw flows; UniFi client rx/tx; top pseudonymised clients; device CPU). <b>Ingest health</b> (rows per table per 10 min; newest event and lag per table, thresholds 15/60 min; disks; active parts, orange 300 / red 1000; merges; query errors and p95 duration by user from <code>ops.query_health</code>).')
step('31.4', 'Visual check of the dashboards',
     'No image renderer on .80 (the render API returns HTTP 500), and API-built Grafana 13 panels have shown "No data" on load before even when the query worked.',
     [r"""
# open each dashboard once in a browser, especially the bar-gauge and table panels with cell-option overrides
# once the NiFi sink branches run: confirm actor = agent.name, raw.rule.level, raw.rule.description, severity_id and source = wazuh_alerts
"""],
     check='Every panel renders; with data flowing, the SIEM panels show Wazuh rules and agents with the expected names.')
step('31.5', 'Alerts',
     'The lake fails quietly unless something watches it.',
     [r"""
no rows from a source for 30 min (per source)          -> warning
ingest delay p95 > 10 min                              -> warning
consumer lag lake-nifi-* > 10 min of traffic           -> warning ; > 50 % of topic retention -> critical (data loss ahead)
   Prometheus (KSEC exporter): sum by (consumergroup, topic) (kafka_consumergroup_lag{cluster="jarvis-sec", consumergroup=~"lake-nifi-.*"})
ClickHouse data disk used > 75 %                       -> warning ; > 85 % -> critical
lake-backup LAST_STATUS older than 26 h or not ok      -> critical
chdl-1 vSAN write latency > 20 ms for 10 min           -> warning (same rule as owui-db)
"""],
     check='Each alert fires once in a controlled test (stop one source branch; fill a probe table; skip one backup). Exporter label checks for the new topics were not done in 28: confirm the lag series exist first.')
end()

# ------------------------------------------------------------------ 32
# Section 32 rewritten 2026-11-24 by seat t1y from the real deployment (out/dl-11-chdl1.md, OP #1065).
section('s32', '32', 'Data lake: MCP server on the ollama-1 ingress at /clickhouse (admin-only)',
        'The official <code>mcp-clickhouse</code> v0.7.0 runs on ollama-1 as a hardened container under systemd, bound to loopback. The existing TLS ingress (section 8, port 8443, allow list = owui-a and owui-b) gains one location. In Open WebUI it is an admin-only tool server. Deployed and verified 2026-11-24 (seat t1y). Files: <code>configs/datalake/rendered-chdl-1/ollama1/mcp-clickhouse.service</code>, <code>configs/ollama1/nginx-owui-sidecars.conf</code>. The older compose template (<code>configs/datalake/access/mcp-clickhouse.compose.yaml.tmpl</code>) was <b>not</b> used.')
step('32.1', 'Build the image from the release tag with the upstream lock file',
     '<b>Why build:</b> <code>ghcr.io/clickhouse/mcp-clickhouse</code> does not exist, and Docker Hub <code>mcp/clickhouse:latest</code> is a 2025-10-31 build, not 0.7.0. Building the v0.7.0 tag with its own <code>uv.lock</code> pins every Python dependency to upstream\'s hashes. The image is tagged with the commit.',
     [('on ollama-1, as root', r"""
NEEDRESTART_MODE=l apt-get install -y docker-buildx                    # BuildKit; nothing restarted
git clone --depth 1 --branch v0.7.0 https://github.com/ClickHouse/mcp-clickhouse /opt/mcp-clickhouse/src-v0.7.0
git -C /opt/mcp-clickhouse/src-v0.7.0 rev-parse HEAD                    # 80128445...
docker buildx build --load -t local/mcp-clickhouse:0.7.0-80128445 /opt/mcp-clickhouse/src-v0.7.0
docker image inspect --format '{{.Id}}' local/mcp-clickhouse:0.7.0-80128445
docker run --rm --entrypoint python local/mcp-clickhouse:0.7.0-80128445 -c "import importlib.metadata as m; print(m.version('mcp-clickhouse'), m.version('clickhouse-connect'))"
""")],
     check='As run: commit <code>80128445</code>, image <code>sha256:e0e704c7…</code> built in 59 s, mcp-clickhouse 0.7.0 with clickhouse-connect 1.8.0.',
     note='Upgrade = clone the new tag, build, change the tag in the unit, restart. Keep the old image until the new one has passed 32.4.',
     nv=False)
step('32.2', 'Secrets and the systemd unit',
     'The container is read-only with every capability dropped, runs as nobody, and is bound to 127.0.0.1:8000. It connects to <code>lake.int:8443</code> over TLS, verified against int-EXAMPLE-CA, as <code>mcp_ro</code> (readonly=1, 15 s, 10,000 rows, hourly quota). The MCP endpoint itself needs a bearer token.',
     [('/etc/mcp-clickhouse/lake-mcp.env (root 0600), written by scratch/t1y/chdl/mcp_env.py, each value alone on stdin', r"""
CLICKHOUSE_PASSWORD=<Vault creds/apps/clickhouse/chdl-1#mcp_ro>
CLICKHOUSE_MCP_AUTH_TOKEN=<Vault creds/apps/clickhouse/chdl-1#mcp_auth_token>
"""), ('/etc/systemd/system/mcp-clickhouse.service (root 0644)', r"""
[Unit]
Description=mcp-clickhouse v0.7.0 (ClickHouse lake MCP, loopback) - OP #1065
After=docker.service network-online.target
Requires=docker.service
Wants=network-online.target
[Service]
Type=simple
Restart=always
RestartSec=10
SuccessExitStatus=130 143
ExecStartPre=-/usr/bin/docker rm -f mcp-clickhouse
ExecStart=/usr/bin/docker run --rm --name mcp-clickhouse --network host --read-only --tmpfs /tmp:size=16m \
  --cap-drop ALL --security-opt no-new-privileges --user 65534:65534 --pids-limit 256 --memory 512m \
  --env-file /etc/mcp-clickhouse/lake-mcp.env \
  -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
  -e CLICKHOUSE_HOST=lake.int.example.internal -e CLICKHOUSE_PORT=8443 -e CLICKHOUSE_USER=mcp_ro \
  -e CLICKHOUSE_SECURE=true -e CLICKHOUSE_VERIFY=true -e CLICKHOUSE_CA_CERT=/run/secrets/int-EXAMPLE-CA.pem \
  -e CLICKHOUSE_MCP_SERVER_TRANSPORT=http -e CLICKHOUSE_MCP_BIND_HOST=127.0.0.1 -e CLICKHOUSE_MCP_BIND_PORT=8000 \
  -e CLICKHOUSE_MCP_QUERY_TIMEOUT=15 -e CLICKHOUSE_ALLOW_WRITE_ACCESS=false \
  -v /usr/local/share/ca-certificates/clrootca.crt:/run/secrets/int-EXAMPLE-CA.pem:ro \
  local/mcp-clickhouse:0.7.0-80128445
ExecStop=/usr/bin/docker stop -t 20 mcp-clickhouse
[Install]
WantedBy=multi-user.target
"""), ('start and prove locally', r"""
systemctl daemon-reload; systemctl enable --now mcp-clickhouse
ss -ltnp | grep ':8000'                                                          # 127.0.0.1:8000 only
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/health            # 200
curl -s -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8000/mcp       # 401 without the bearer
""")],
     check='As run: the unit is active and enabled, listening on 127.0.0.1:8000 only. /health returns 200 and /mcp returns 401 without the bearer. The chdl-1 ufw allows 8443 from .44 (24.5).',
     note='The env file is on disk (root 0600), not on tmpfs, so the service survives a reboot. Do not deploy while an Open WebUI change window is open on ollama-1.',
     nv=False)
step('32.3', 'Ingress location /clickhouse/',
     'Same pattern as the Wazuh and Ghidra locations. The server enforces its default loopback Host allowlist, so nginx rewrites Host to <code>127.0.0.1:8000</code> and strips Origin. The prefix location maps <code>/clickhouse/mcp</code> to the server\'s <code>/mcp</code>. <b>Reload only, never restart</b>: the other sidecars on the same nginx keep serving.',
     [('add to /etc/nginx/sites-available/owui-sidecars after the /kali/ block (backup /root/owui-sidecars-1055/owui-sidecars.v4-pre-clickhouse)', r"""
    # 10. ClickHouse lake MCP (OP #1065): official mcp-clickhouse v0.7.0, Streamable HTTP at /mcp on 127.0.0.1:8000.
    #     Bearer (CLICKHOUSE_MCP_AUTH_TOKEN) checked by the server itself; Host rewritten to its loopback default
    #     allowlist, Origin stripped. Server-level allow/deny applies (owui-a/b only). Queries capped at 15 s upstream.
    location /clickhouse/ {
        proxy_set_header Host 127.0.0.1:8000;
        proxy_set_header Origin "";
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
        proxy_pass http://127.0.0.1:8000/;
    }
"""), ('apply and prove', r"""
nginx -t && systemctl reload nginx          # master PID unchanged
# before AND after, from owui-a and owui-b: chat vhost 200, every existing sidecar location answers as in 12.1
curl -s -o /dev/null -w '%{http_code}\n' -X POST https://owui-sidecars.int.example.internal:8443/clickhouse/mcp   # 401 without bearer
sha256sum /etc/nginx/sites-available/owui-sidecars configs/ollama1/nginx-owui-sidecars.conf                       # equal (98d76f1e...)
""")],
     check='As run: <code>nginx -t</code> OK and the reload kept the same master PID. Chat returned 200/200 and the other sidecars answered unchanged, before and after. /clickhouse/mcp returns 401 without the bearer. The deployed file and the repo copy hash the same.',
     nv=False)
step('32.4', 'Register the tool server in Open WebUI as admin-only, and prove it from both nodes',
     'The data is security evidence, so only admins get the tool. An empty <code>config.access_grants</code> means admin-only. The connection lives in the shared database, so both nodes see it without a restart (static bearer, not OAuth).',
     [('on owui-a: scratch/t1y/chdl/owui_add_ch.py (admin API on 127.0.0.1:8080; admin token from a root-only file, bearer on stdin)', r"""
GET  /api/v1/configs/tool_servers                          # 18 connections before
# new entry, copied from the ghidra MCP entry:
#   type mcp, url https://owui-sidecars.int.example.internal:8443/clickhouse/mcp, path "", auth_type bearer, key <mcp_auth_token>
#   config {enable: true, access_grants: [], function_name_filter_list: ""}
#   info   {id: clickhouse, name: "ClickHouse Lake", description: "... read-only queries as mcp_ro ... Admin-only."}
POST /api/v1/configs/tool_servers                          # 19 connections after; the other 18 byte-identical
"""), ('prove from inside the open-webui container on owui-a and on owui-b (scratch/t1y/chdl/ch_toolcall.py, MCP client of the image)', r"""
list_tools        -> list_databases, list_tables, run_query
list_databases    -> ["metrics", "net", "siem"]
run_query  "SELECT count() FROM siem.ocsf_events"                   -> 0   (as mcp_ro)
run_query  "INSERT INTO siem.ocsf_events_local ..."                 -> refused, code 497 / readonly
"""), ('clean up', r"""
POST /api/v1/users/<break-glass admin id>/sessions/revoke   -> 200; token now 401
shred -u /root/admin.env  (owui-a)
""")],
     check='As run: 19 connections. <code>clickhouse</code> is type mcp with bearer auth and <code>access_grants: []</code>. Calls from both owui-a and owui-b returned the three tools, the three databases and a count, and the INSERT was refused. A normal user does not see the tool.',
     note='The exact tool names in v0.7.0 are <code>list_databases</code>, <code>list_tables</code> and <code>run_query</code> (older docs say <code>run_select_query</code>). Rotating <code>mcp_auth_token</code> means: Vault, then the env file, then restart the unit, then update the connection key in Open WebUI.',
     nv=False)
end()

# ------------------------------------------------------------------ 33
section('s33', '33', 'Data lake: publishing lake.int and lake.example.com',
        'Same pattern as the chat service (section 14): LAN clients resolve the public name straight to the server through a UDM static record; Internet users come through the Cloudflare tunnel <code>example-tunnel</code> (<code><CF_TUNNEL_ID>-…</code>, connectors .84 and .85) and a Cloudflare Access application. ClickHouse still asks for the user\'s own AD credentials behind Access. Run 2026-11-24 ~07:00-07:25 UTC (out/dl-15-lake-publish.md); the tunnel route is <b>blocked</b> on a credential and still to do.')
step('33.1', 'Internal name and certificate',
     'People use <code>lake.int</code>; the certificate already carries all three names (23.6).',
     [r"""
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.170 'echo | openssl s_client -connect 127.0.0.1:8443 -servername lake.int.example.internal 2>/dev/null |
  openssl x509 -noout -subject -issuer -enddate -ext subjectAltName'
nslookup lake.int.example.internal 10.1.0.5
# browser: https://lake.int.example.internal:8443/play  -> AD sAMAccountName + password
"""],
     check='Verified (read-only pre-check 2026-11-24): subject <code>CN=chdl-1.int.example.internal</code>, issuer int-EXAMPLE-CA, notAfter <b>2027-11-24 06:54:30 GMT</b>, SAN chdl-1.int, lake.int, lake.example.com; DC1 answers lake.int = 10.1.0.170; ClickHouse listens on 127.0.0.1:8443 and 10.1.0.170:8443.',
     nv=False)
step('33.2', 'UDM static DNS: lake.example.com -> chdl-1 for LAN clients',
     'Keeps LAN traffic off Cloudflare, exactly like the chat record. Read the chat record first and copy its shape.',
     [r"""
PY=<python 3.13>; U=C:/Users/labadmin/.claude/tools/example-tools/udm_api.py; export MSYS_NO_PATHCONV=1   # Vault creds/network/unifi#local_api_key, UDM cert pinned
$PY -I $U GET  /proxy/network/v2/api/site/default/static-dns          # before: 38 records (chat.example.com -> .169 is the model)
$PY -I $U POST /proxy/network/v2/api/site/default/static-dns \
  '{"enabled":true,"key":"lake.example.com","port":0,"priority":0,"record_type":"A","ttl":0,"value":"10.1.0.170","weight":0}'
$PY -I $U GET  /proxy/network/v2/api/site/default/static-dns          # after: 39
nslookup -type=A lake.example.com 10.1.0.1
# only AFTER the UDM answers, query the DCs; if a DC cached the NXDOMAIN, clear it:
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.5 'powershell -NoProfile -Command "Clear-DnsServerCache -Force; (Resolve-DnsName lake.example.com -Server 10.1.0.5 -DnsOnly -NoHostsFile -Type A).IPAddress"'
"""],
     check='Verified: POST 200, record <code>9aa6a0e7-22a8-40f2-bab7-aca68e331578</code>; 38 &rarr; 39 records with 0 existing records changed; 10.1.0.1, 10.1.2.1 and DC2 answer 10.1.0.170; DC1 answered after the cache clear.',
     nv=False,
     note='<b>Gotcha:</b> DC1 cached a negative answer from a query sent seconds after the POST, before the UDM reloaded. Rollback: <code>DELETE /proxy/network/v2/api/site/default/static-dns/9aa6a0e7-22a8-40f2-bab7-aca68e331578</code>.')
step('33.3', 'chdl-1 firewall: allow the two tunnel connectors',
     'The connectors reach the origin by its internal name and verify it against int-EXAMPLE-CA with the same CA file the chat route uses.',
     [r"""
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.170 '
  sudo -n ufw status numbered > /tmp/lakepub-ufw-before.txt
  for ip in 10.1.0.84 10.1.0.85; do
    sudo -n ufw allow from $ip to any port 8443 proto tcp comment "cloudflared -> lake (#1065)"; done
  sudo -n ufw status numbered > /tmp/lakepub-ufw-after.txt
  diff /tmp/lakepub-ufw-before.txt /tmp/lakepub-ufw-after.txt; rm -f /tmp/lakepub-ufw-*.txt'
for h in 84 85; do ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.$h '
  getent hosts lake.int.example.internal
  curl -sS -o /dev/null -w "code=%{http_code} verify=%{ssl_verify_result}\n" --cacert /etc/cloudflared/wazuh-origin-ca.crt https://lake.int.example.internal:8443/ping'; done
"""],
     check='Verified: new rules [10] and [11] <code>8443/tcp ALLOW IN 10.1.0.84 / .85</code>, rules 1-9 unchanged; from both connectors <code>code=200 verify=0</code>, body <code>Ok.</code>',
     nv=False,
     note='Rollback: <code>sudo ufw delete allow from 10.1.0.84 to any port 8443 proto tcp</code> (and .85).')
step('33.4', 'Tunnel route and proxied CNAME',
     '<b>Done by the coordinator 2026-11-24 (out/dl-15-lake-publish.md, "Completion by coordinator")</b>: with the Cloudflare global API key (Vault <code>creds/cloudflare</code> fields global_api_key + global_api_email, approved by James), tunnel <CF_TUNNEL_ID> went from config v51 to <b>v52</b>. One rule was added before the catch-all; all 33 existing rules were asserted byte-identical, and the read-back equals the intended config. A proxied CNAME <code>lake</code> &rarr; <code><CF_TUNNEL_ID>.cfargotunnel.com</code> was created and read back. The route must be inserted immediately before the catch-all with every other rule byte-identical. <b>History:</b> none of the scoped credentials had Tunnel Write: the Vault token (<code>creds/cloudflare#Token</code>) got <b>401 code 1001 Not authorized</b>, the Cloudflare MCP OAuth session 401 (needs <code>argotunnel.write</code>). The config stayed <b>v51, 34 rules, unchanged</b>. The CNAME was held back on purpose: a hand-made CNAME can make the dashboard refuse the route.',
     [('the rule (insert before the http_status:404 catch-all)', r"""
{"service":"https://lake.int.example.internal:8443","hostname":"lake.example.com",
 "originRequest":{"caPool":"/etc/cloudflared/wazuh-origin-ca.crt","originServerName":"lake.int.example.internal"}}
"""), ('option A: API, with a token James mints (Account Cloudflare Tunnel: Edit + Zone example.com DNS: Edit), stored in Vault, e.g. creds/cloudflare#TunnelToken', r"""
GET  /accounts/<account id>/cfd_tunnel/<CF_TUNNEL_ID>/configurations   # assert v51 (or re-diff), no lake rule, last = http_status:404
PUT  same path {"config": {<all existing keys incl. warp-routing>, "ingress": [<rules 0-32 verbatim>, <lake rule>, <catch-all>]}}
     Authorization: Bearer <TunnelToken>
GET  same path        # v52, 35 rules, all non-lake rules byte-identical (sorted-key JSON) and in order, lake at 33, catch-all last
POST /zones/<zone id>/dns_records {"type":"CNAME","name":"lake","content":"<CF_TUNNEL_ID>.cfargotunnel.com","proxied":true,"ttl":1,"comment":"OP #1065 data lake (ClickHouse chdl-1)"}
"""), ('option B: dashboard (creates the CNAME itself)', r"""
Zero Trust > Networks > Tunnels > example-tunnel > Published application routes > Add:
  subdomain lake, domain example.com, path empty, service HTTPS lake.int.example.internal:8443
  Additional application settings > TLS: Origin Server Name lake.int.example.internal, CA Pool /etc/cloudflared/wazuh-origin-ca.crt, No TLS Verify OFF
then read back the API config (v52, 35 rules) and diff it against v51
"""), ('either way, on both connectors', r"""
journalctl -u cloudflared --since -10min | grep "Updated to new configuration"      # version=52 with the lake rule
""")],
     check='v52 with 35 rules, only the lake rule added; one proxied CNAME <code>lake</code>; both connectors loaded version 52. <b>As run:</b> from a bypassed WAN IP (216.82.9.170) through edge 172.67.193.100, lake <code>/ping</code> returned 200 <code>Ok.</code>, and chat <code>/api/version</code> and graph <code>/api/health</code> both returned 200 (no regression). Still open: the OTP prompt from a non-bypassed network (James, phone on cellular). The API method was GET/PUT <code>accounts/&lt;acc&gt;/cfd_tunnel/&lt;tunnel&gt;/configurations</code> with X-Auth-Email + X-Auth-Key, then POST <code>zones/&lt;zone&gt;/dns_records</code>.',
     nv=False,
     note='Assert a known object before trusting any Cloudflare read (an under-scoped token returns empty successes): the run used <code>GET .../cfd_tunnel/<CF_TUNNEL_ID>-...</code> &rarr; 200 <code>example-tunnel</code>.')
step('33.5', 'Cloudflare Access application: WAN bypass, otherwise e-mail OTP for James only',
     'Nothing reaches the origin without Access. The existing reusable policies are attached by id and not modified; only the One-time PIN identity provider is allowed (Entra and the MMC policy of the chat app are deliberately left out).',
     [r"""
POST /accounts/<account id>/access/apps     (Bearer <Vault creds/cloudflare#Token>; the MCP OAuth session got 403 here)
{"type":"self_hosted","name":"Data Lake (ClickHouse)","domain":"lake.example.com",
 "self_hosted_domains":["lake.example.com"],"destinations":[{"type":"public","uri":"lake.example.com"}],
 "app_launcher_visible":true,"allowed_idps":["00b0e688-5471-46bf-a6f9-9f5a0df496f1"],"auto_redirect_to_identity":false,
 "session_duration":"24h","enable_binding_cookie":false,"http_only_cookie_attribute":true,"options_preflight_bypass":false,
 "policies":[{"id":"327e0121-8f4a-432b-8204-12a545f19552","precedence":1},     # Bypass - James's 2 WAN IPs (reusable)
             {"id":"1475d7e0-3f91-430b-8ef4-e13716432ca6","precedence":2},     # OTP + James's personal e-mail
             {"id":"df7d28aa-d242-420f-9630-06e6ea40caa6","precedence":3},     # OTP + James's BRX e-mail
             {"id":"d43da14c-430c-4fe8-859b-70ff032f6a66","precedence":4}]}    # OTP + James's .mil e-mail
GET /accounts/<account id>/access/apps/3f6f60a1-9d57-4cc7-87a3-bcb793f8f40f
"""],
     check='Verified by read-back: app <code>3f6f60a1-9d57-4cc7-87a3-bcb793f8f40f</code> "Data Lake (ClickHouse)", OTP idp only, session 24 h, the four policies in that order; the reused policies\' <code>updated_at</code> unchanged; the chat app unchanged (same 6 policies).',
     nv=False,
     note='<b>Risk to accept explicitly:</b> from the two bypass addresses there is no MFA in front of the ClickHouse login, and past Access the whole ClickHouse HTTP API (not only Play) is reachable. Every login is an LDAPS bind; three wrong passwords lock the AD account (STIG). Rollback: <code>DELETE .../access/apps/3f6f60a1-...</code> (never the reusable policies).')
step('33.6', 'Prove both paths',
     'Proven 2026-11-24: LAN (UDM record, port 443 redirected to 8443) returns 200 with a verified int-EXAMPLE-CA certificate; through the Cloudflare edge a bypassed WAN IP reaches /ping (200 "Ok."), and from a non-bypassed network (James, phone on cellular) Cloudflare Access showed the email one-time PIN login, after which ClickHouse asked for the AD login.',
     [('LAN (UDM record)', r"""
nslookup -type=A lake.example.com                       # 10.1.0.170 from the UDM
curl -sS -w "\nhttp=%{http_code} ssl_verify=%{ssl_verify_result} ip=%{remote_ip}\n" --cacert <int-EXAMPLE-CA> https://lake.example.com:8443/ping
"""), ('edge (after 33.4)', r"""
curl -s -H 'accept: application/dns-json' 'https://cloudflare-dns.com/dns-query?name=lake.example.com&type=A'     # Cloudflare anycast IPs
curl -sS -A lake-check/1.0 https://lake.example.com/ping           # from a bypass WAN IP: 200 Ok. (public 443, origin 8443)
curl -sI -A lake-check/1.0 https://lake.example.com/ping           # from any other egress: 302 to <team>.cloudflareaccess.com ... login
""")],
     check='LAN verified 2026-11-24: <code>Ok.</code> <code>http=200 ssl_verify=0 ip=10.1.0.170</code>, <code>Verify return code: 0 (ok)</code>. Edge before 33.4: 530 / error 1016 (no public DNS, nothing exposed) while the chat control returns 200. The non-bypass OTP page cannot be shown from the workstation (it egresses as a bypassed WAN IP); prove it from a phone on cellular.',
     nv=False,
     note='<b>LAN reach is limited by ufw on chdl-1:</b> 8443 accepts only the NiFi nodes (.105-.107), Grafana .80, ollama-1 .44, the admin workstation .50.198, the VPN pool 10.9.0.0/24 and the two connectors. Other LAN clients that resolve the name to .170 time out; widening (e.g. 10.1.5.0/16 like chat) needs a ruling. The UDM record is A-only, so IPv6-preferring LAN clients go through the tunnel once the CNAME exists (same as chat).')
end()

# ------------------------------------------------------------------ 34
section('s34', '34', 'Data lake: adding a second replica later (and a 3-voter Keeper)',
        'Day one is one shard, one replica, one Keeper. HA needs <b>two data replicas and three Keeper voters</b> in separate failure domains: a second data node alone does not help, because a lost single Keeper still stops all writes. Planned layout: <code>chdl-2</code> (data + Keeper) on esxi-3 and a Keeper-only <code>chk-3</code> on esxi-6 (or another independent fault domain), each with its own Registry-first address and a vSAN placement check (two VMs on different hosts can still share the same disk groups).')
step('34.1', 'Build chdl-2 and chk-3',
     'Same build as sections 23-24 with the differences listed here.',
     [r"""
chdl-2: as 23.1-23.6 (own data disk, cert SANs chdl-2.int + lake.int + lake.example.com), 24.1 install, macros:
        <macros><shard>01</shard><replica>chdl-2</replica></macros>
chk-3 : small VM (2 vCPU / 4 GB / 40 GB), clickhouse-keeper package of the SAME version only (standalone Keeper)
both  : same users.d, 20-ldap.xml, client config; ufw as 24.5 plus the inter-node rules in 34.2
"""],
     check='Both VMs baselined (as 5.7); <code>clickhouse-server --version</code> equals chdl-1.')
step('34.2', 'Keeper: grow from one voter to three, one at a time, over TLS',
     'A Raft change of more than one member at once can lose quorum. Raft traffic between hosts must be encrypted.',
     [r"""
# all three: <keeper_server> ... <raft_configuration><secure>true</secure>
#   <server><id>1</id><hostname>chdl-1.int.example.internal</hostname><port>9234</port></server>
#   <server><id>2</id><hostname>chdl-2.int.example.internal</hostname><port>9234</port></server>   <- add, reload, wait until it is a follower
#   <server><id>3</id><hostname>chk-3.int.example.internal</hostname><port>9234</port></server>     <- then add this one
# ufw: 9234/tcp between the three Keeper hosts only; 9181/tcp from chdl-1 and chdl-2 to all three
echo mntr | nc localhost 9181 | grep -E 'zk_server_state|zk_followers|zk_synced_followers'
# then point both data nodes at all three:
<zookeeper><node><host>chdl-1.int.example.internal</host><port>9181</port></node><node><host>chdl-2...</host>...</node><node><host>chk-3...</host>...</node></zookeeper>
"""],
     check='On the leader: <code>zk_followers 2</code>, <code>zk_synced_followers 2</code>; stopping any one Keeper keeps writes working.',
     note='Keeper client traffic (9181) in this guide stays plaintext on the server VLAN; use <code>tcp_port_secure</code> instead if the PPSM review requires it.')
step('34.3', 'Data replica: interserver TLS, cluster definition, same DDL',
     'Replicas fetch parts from each other over the interserver port; the cluster gains the second replica; the same DDL on chdl-2 makes it join and download every part.',
     [r"""
# both data nodes: <interserver_https_port>9010</interserver_https_port>
#   <interserver_http_credentials><user>lake_interserver</user><password><Vault creds/apps/clickhouse/interserver#password></password></interserver_http_credentials>
#   remote_servers lake: one shard, two <replica> (chdl-1 and chdl-2, port 9440, secure 1) and a <secret> (Vault creds/apps/clickhouse/interserver#cluster_secret)
# ufw: 9010 and 9440 between chdl-1 and chdl-2 only
# chdl-2: apply 10-schema.sql (identical file), then 00-rbac.sql and the service users (or switch both nodes to a replicated access storage:
#   <user_directories><replicated><zookeeper_path>/clickhouse/access/</zookeeper_path></replicated> ... )
SELECT database, table, replica_name, total_replicas, active_replicas, queue_size, absolute_delay FROM system.replicas;
"""],
     check='Every table shows <code>total_replicas=2</code>, <code>active_replicas=2</code>, and the queue drains to 0 with <code>absolute_delay</code> 0; row counts through the Distributed tables equal on both nodes.',
     note='Add chdl-2 to the NiFi insert target (round-robin across both, or keep chdl-1 and fail over by DNS), to Grafana/MCP if wanted, to the backup script (back up from one replica only), to the tunnel origin (lake.int to a load balancer or a second origin), and add the PPSM rows marked "future" in section 35. Users created by SQL are per node unless the replicated access storage is used.')
end()

# ------------------------------------------------------------------ 35
section('s35', '35', 'Data lake: ports, protocols and services (PPSM)',
        'Every new flow the lake needs. The main PPSM table (section 3) covers the Open WebUI stack and is generated in one place before this part, so the lake rows are kept here as their own table. Rows marked <span class="plain">NO</span> under Encrypted carry clear text on the wire.')
DLP = []


def _dlflow(src, dst, port, svc, enc, purpose, enf, status):
    e = '<span class="enc">Yes</span>' if enc is True else ('<span class="plain">NO</span>' if enc is False else enc)
    DLP.append([str(len(DLP) + 1), src, dst, port, svc, e, purpose, enf, status])


_dlflow('wazuh-1 .202.160 (Vector)', 'ksec1-3 .202.121-.123', '9094/tcp', 'Kafka SASL_SSL, SCRAM-SHA-512', True, 'Wazuh alerts to lake.wazuh.alerts.v1', 'KSEC ACL (svc-lake-wazuh, write one topic); host egress', 'planned (29)')
_dlflow('nific1 .105, nific2 .106', 'Graylog .202.12', '443/tcp', 'HTTPS (Graylog API)', True, 'Pull of 4 streams (read-only token)', 'Graylog token scoped to 4 streams', 'planned (30.4)')
_dlflow('nific1, nific2', 'Prometheus .202.80 (prom.int)', '443/tcp', 'HTTPS', True, 'unpoller instant queries (4 metrics)', 'reverse proxy on .80', 'reachable (HTTP 200 seen 2026-11-23)')
_dlflow('nific1, nific2', 'ksec1-3', '9094/tcp', 'Kafka SASL_SSL, SCRAM-SHA-512', True, 'Publish events/flows/metrics; consume all 4 source topics; publish DLQ', 'KSEC ACLs (28.5)', 'ACLs verified 2026-11-24')
_dlflow('nific1, nific2', 'chdl-1 .202.170', '8443/tcp', 'HTTPS (ClickHouse HTTP, JSONEachRow)', True, 'Inserts as ingest_nifi (nific3 .107 also allowed)', 'ufw on chdl-1; user HOST IP restriction', 'verified 2026-11-24 (26.1b; siem inserting)')
_dlflow('Grafana .202.80', 'chdl-1 (lake.int)', '9440/tcp', 'ClickHouse native TLS (verified against int-EXAMPLE-CA)', True, 'Read-only data source grafana_ro', 'ufw; user HOST IP .80; grafana_limits profile', 'verified 2026-11-24 (31.2)')
_dlflow('ollama-1 .202.44 (mcp-clickhouse)', 'chdl-1', '8443/tcp', 'HTTPS', True, 'Read-only MCP queries as mcp_ro (TLS to lake.int, int-EXAMPLE-CA verified)', 'ufw; user HOST IP; mcp_limits + quota', 'verified 2026-11-24 (32.4)')
_dlflow('APP A, B (Open WebUI)', 'ollama-1 :8443 /clickhouse', '8443/tcp', 'HTTPS (MCP streamable HTTP)', True, 'Admin-only tool calls', 'existing ingress allow list + ufw (8.1, 8.2); bearer', 'verified 2026-11-24 (32.3, 32.4)')
_dlflow('ollama-1 nginx', 'mcp-clickhouse 127.0.0.1:8000', '8000/tcp', 'HTTP', 'Loopback', 'Ingress to local MCP server', 'bind 127.0.0.1', 'verified 2026-11-24 (32.2)')
_dlflow('Tunnel connectors .84, .85', 'chdl-1 (lake.int)', '8443/tcp', 'HTTPS (origin verified against int-EXAMPLE-CA)', True, 'Public lake.example.com behind Access', 'ufw named rules; Cloudflare Access', 'verified 2026-11-24 (33.3, 33.4)')
_dlflow('LAN clients (UDM record lake.example.com)', 'chdl-1', '8443/tcp', 'HTTPS', True, 'Play / API without Cloudflare', 'ufw on chdl-1 (only listed sources today)', 'DNS verified (33.2); reach limited by ufw')
_dlflow('Admin workstation .50.198, VPN 10.9.0.0/24', 'chdl-1', '8443/tcp', 'HTTPS', True, 'Administration, Play', 'ufw', 'observed in live ufw (dl-15)')
_dlflow('Internet users', 'Cloudflare edge', '443/tcp', 'HTTPS', True, 'lake.example.com', 'Access app 3f6f60a1: WAN bypass 327e0121 or OTP for James only', 'edge + bypass verified (33.4); OTP from a non-bypassed network pending')
_dlflow('Admins (ADMIN_NETS)', 'chdl-1', '8443/tcp, 9440/tcp', 'HTTPS (Play) / native TLS', True, 'Play UI and clickhouse-client (443 redirected to 8443)', 'ufw; AD login', 'verified 2026-11-24 (24.4, 24.5)')
_dlflow('Admins (ADMIN_NETS)', 'chdl-1', '22/tcp', 'SSH', True, 'Administration', 'ufw', 'planned (5.7 baseline)')
_dlflow('chdl-1', 'dc1 .202.5, dc2 .202.16', '636/tcp', 'LDAPS', True, 'User bind + group search for role mapping (host int.example.internal = dc1 + dc2)', 'egress; DC firewall', 'dc1 + dc2 failover verified 2026-11-24 (25.2)')
_dlflow('chdl-1', 'TrueNAS2 .202.4', '22/tcp', 'rsync over SSH', True, 'Nightly backup push and read-back', 'rrsync -wo -no-del / -ro keys locked to the chdl-1 dir; known_hosts pinned', 'verified 2026-11-24 (27.1, 27.2)')
_dlflow('chdl-1', '127.0.0.1:9181 (Keeper)', '9181/tcp', 'Keeper client', 'Loopback', 'Coordination, day one', 'ufw closes 9181 externally', 'planned (24)')
_dlflow('Prometheus .202.80', 'chdl-1', '9100/tcp', 'HTTP (node_exporter)', False, 'Host metrics', 'ufw from .80 only', 'planned (23.4)')
_dlflow('chdl-1', 'Graylog .202.12', '5555/udp', 'Syslog', False, 'query_log copy (tag clickhouse-query-log) via rsyslog', 'egress', 'verified 2026-11-24 (27.3)')
_dlflow('chdl-1', 'Wazuh manager .202.160', '1514/tcp, 1515/tcp', 'Wazuh agent / enrollment', True, 'Endpoint detection', 'egress', 'planned (5.7 baseline)')
_dlflow('Scanner .202.82', 'chdl-1', '22/tcp + scan range', 'SSH (credentialed scan)', True, 'Vulnerability scanning', 'ufw (ADMIN_NETS)', 'planned (5.7 baseline)')
_dlflow('chdl-1', 'DNS1, DNS2 / NTP / Salt master / package mirrors', '53, 123, 4505-4506, 80/443', 'as section 3', 'as section 3', 'Baseline services', 'egress', 'planned (5.7 baseline)')
_dlflow('chdl-1', 'packages.clickhouse.com', '443/tcp', 'HTTPS (signed apt repo)', True, 'ClickHouse packages', 'egress', 'planned (24.1)')
_dlflow('chdl-1 / chdl-2', 'each other', '9010/tcp, 9440/tcp', 'Interserver HTTPS / native TLS', True, 'Replication fetches, Distributed queries', 'ufw between the two only; interserver credentials + cluster secret', 'future (34.3)')
_dlflow('chdl-1, chdl-2, chk-3', 'each other', '9234/tcp', 'Keeper Raft (secure)', True, 'Keeper quorum', 'ufw between the three only', 'future (34.2)')
_dlflow('chdl-1, chdl-2', 'chdl-1, chdl-2, chk-3', '9181/tcp', 'Keeper client', False, 'Coordination', 'ufw between the data nodes and voters only', 'future (34.2)')
w('<div class="tw"><table class="ppsm"><thead><tr><th>#</th><th>Source</th><th>Destination</th><th>Port / proto</th><th>Service</th><th>Encrypted</th><th>Purpose</th><th>Enforced at</th><th>Status</th></tr></thead><tbody>')
for r in DLP:
    cls = ' class="plainrow"' if 'class="plain"' in r[5] else ''
    w(f'<tr{cls}>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>')
w('</tbody></table></div>')
p('<b>Not changed:</b> the KSEC brokers\' firewalls (no change was made in 28; confirm that wazuh-1 and the NiFi nodes already reach 9094 before starting producers: <code>nc -zw3 ksec1.int.example.internal 9094</code> from each). No inbound ClickHouse port is public; the only Internet path is the Cloudflare tunnel behind Access.')
end()

# ------------------------------------------------------------------ 36
section('s36', '36', 'Data lake: operations',
        'Day-two tasks. Every change to the lake is ticketed and follows the same order: Kafka first, then ClickHouse schema and roles, then NiFi, then the PPSM table and this guide.')
step('36.1', 'Adding a source',
     'The order guarantees nothing publishes to a missing topic and nothing inserts into a missing table.',
     [r"""
1. Decide: retention, sensitivity (PII?), expected volume (measure 24 h first), which table (existing or new)
2. KSEC (as 28): create lake.<source>.<kind>.v1 (3/3/2, retention sized against the 40 % disk budget), one SCRAM producer
   svc-lake-<source>, literal WRITE+DESCRIBE ACL, READ+DESCRIBE for svc-lake-nifi; prove allow AND deny; Vault creds/apps/kafka-ksec/datalake/<principal>
3. ClickHouse: new numbered file in configs/datalake/sql/ (e.g. 20-<source>.sql): _local ReplicatedMergeTree + Distributed + TTL (+ rollup MV);
   grants for analyst/readonly/mcp_ro/grafana_ro and INSERT for ingest_nifi; apply as lake_bootstrap on every replica
4. NiFi: new source branch (producer service for the new principal) and a sink branch with its own Jolt spec and consumer group lake-nifi-<name>
5. Prove: one sanitized record end to end; failure tests; counts per 10 min; existing branches unchanged
6. Add the PPSM row(s) to section 35, the source to section 22, and regenerate this guide
"""],
     check='The new rows appear in ClickHouse by id; the 24 h disk projection (section 22) still fits under ~560 GB.')
step('36.2', 'Watching lag and queues',
     'KSEC retention is the recovery window: lag that approaches it means data loss.',
     [r"""
# on ksec1 (admin client as 28.1, then shred it)
$K/kafka-consumer-groups.sh --bootstrap-server $B --command-config $C --describe --group lake-nifi-siem
$K/kafka-consumer-groups.sh --bootstrap-server $B --command-config $C --describe --group lake-nifi-net
$K/kafka-consumer-groups.sh --bootstrap-server $B --command-config $C --describe --group lake-nifi-metrics
# NiFi: lake-security-v1 -> queues (oldest FlowFile age), bulletins, ExecuteGroovyScript state (watermarks)
# ClickHouse: SELECT source, max(time), max(ingested_at) FROM siem.ocsf_events GROUP BY source
"""],
     check='LAG near 0 for each partition; no queue older than 5 minutes; watermarks within a few minutes of now; newest <code>ingested_at</code> per source within minutes.',
     note='Never reset a consumer group to "see what happens". A reset replays (duplicates) or skips (loses) data; it is a planned replay with a ticket.')
step('36.3', 'Schema changes as code',
     'The DDL in Git is the only truth; a hand-run ALTER is drift that the second replica will not have.',
     [r"""
# new file configs/datalake/sql/NN-<change>.sql, reviewed in GitLab, applied as lake_bootstrap on every replica (later: ON CLUSTER lake)
ALTER TABLE siem.ocsf_events_local ADD COLUMN IF NOT EXISTS <col> <type> DEFAULT <default>;
ALTER TABLE siem.ocsf_events       ADD COLUMN IF NOT EXISTS <col> <type> DEFAULT <default>;   -- Distributed twin too
-- TTL change: ALTER TABLE ... MODIFY TTL time + INTERVAL <n> DAY  (materializes on merges; check system.mutations)
-- never DROP a column or table in the same release that stops writing it; NiFi first (ValidateRecord schema), then the DDL
SELECT database, table, mutation_id, is_done, latest_fail_reason FROM system.mutations WHERE NOT is_done;
"""],
     check='The column exists on both the <code>_local</code> and the Distributed table; NiFi\'s explicit schema matches (an undeclared key fails the insert with <code>input_format_skip_unknown_fields=0</code>, which is the point).')
step('36.4', 'User onboarding and offboarding (AD groups)',
     'People never get local ClickHouse users; access is AD group membership only.',
     [r"""
# onboarding (DC1, WinRM):
Add-ADGroupMember -Identity CH-Lake-Analysts -Members <sAMAccountName>      # or CH-Lake-ReadOnly / CH-Lake-Admins
# the user signs in at https://lake.int.example.internal:8443/play (or lake.example.com via Access OTP)
SELECT currentUser(), currentRoles();                                        -- in Play, as the user
# offboarding:
Remove-ADGroupMember -Identity CH-Lake-Analysts -Members <sAMAccountName> -Confirm:$false
# takes effect at the user's next authentication; for an immediate cut also remove them from the Access allow list
"""],
     check='The new user\'s first login shows exactly the expected role; after removal, a fresh login shows no role and queries are refused.',
     note='ClickHouse caches a successful LDAP check briefly (<code>verification_cooldown</code>, 0 by default); with the default every request re-binds to AD, so a disabled AD account stops working at once. Admin role = CH-Lake-Admins: keep that group to the people who can also change the schema.')
step('36.5', 'Upgrades',
     'Same discipline as the chat stack: pinned, at least two weeks old, backed up first.',
     [r"""
# ClickHouse (LTS patch inside 26.8 only without a new decision): fresh backup (27.2) -> stop the 4 NiFi sink branches ->
apt-mark unhold clickhouse-server clickhouse-client clickhouse-common-static
apt-get install -y clickhouse-server=<new> clickhouse-client=<new> clickhouse-common-static=<new>
apt-mark hold clickhouse-server clickhouse-client clickhouse-common-static ; systemctl restart clickhouse-server
SELECT version(); SELECT count() FROM system.replicas WHERE is_readonly;    -- 0
# start the sink branches; lag drains; then a scratch restore test (27.4) on the new version
# Vector, mcp-clickhouse, the Grafana plugin: same pattern (pin, hold or digest, prove, record)
"""],
     check='Version as planned; no read-only replicas; lag back to near zero; restore test passes on the new version.')
w('<h3 class="sub">Data lake file index</h3>')
table(['Host', 'Path', 'Owner / mode', 'Source', 'Section'], [
    ['chdl-1', '/var/lib/clickhouse (XFS, LABEL=chdata, noatime)', 'clickhouse', 'this guide', '23.3'],
    ['chdl-1', '/etc/clickhouse-server/tls/{server.crt,server.key,int-EXAMPLE-CA.pem}', 'root:clickhouse 0644 / clickhouse 0400', 'internal CA', '23.6'],
    ['chdl-1', '/etc/clickhouse-server/config.d/10-lake.xml', 'root:clickhouse 0640', 'configs/datalake/config.d/10-lake.xml.tmpl (+3 additions)', '24.2'],
    ['chdl-1', '/etc/clickhouse-server/config.d/20-ldap.xml', 'root:clickhouse 0640', 'configs/datalake/config.d/20-ldap.xml.tmpl (+user_dn_detection)', '25.2'],
    ['chdl-1', '/etc/clickhouse-server/users.d/10-bootstrap.xml', 'root:clickhouse 0640', 'configs/datalake/users.d/10-bootstrap.xml.tmpl', '24.3'],
    ['chdl-1', '/etc/clickhouse-client/config.d/10-lake.xml', 'root 0644', 'this guide', '24.2'],
    ['chdl-1', 'SQL: 10-schema.sql, 00-rbac.sql', 'n/a (in ClickHouse)', 'configs/datalake/sql/', '25.3, 26'],
    ['chdl-1', '/etc/lake-backup/*, /usr/local/sbin/lake-backup.sh + .service + .timer', 'root 0400 / 0750 / 0644', 'Vault + this guide', '27'],
    ['wazuh-1', '/etc/vector/vector.yaml, /etc/vector/secrets/ksec_wazuh', 'root:vector 0640', 'configs/datalake/vector/vector.yaml + Vault', '29.2'],
    ['wazuh-1', '/etc/systemd/system/vector.service.d/10-lake-hardening.conf', 'root 0644', 'configs/datalake/vector/10-lake-hardening.conf', '29.2'],
    ['nific1, nific2', '/opt/nifi/current/conf/{lake-ksec-truststore.p12,int-EXAMPLE-CA.pem}, groovy + jolt files', 'nifi', 'configs/datalake/nifi/', '30.2-30.6'],
    ['ksec1 (ephemeral)', '/run/dl12-1065/*.properties', 'root 0600 (shredded after use)', 'Vault', '28.1'],
    ['ollama-1', '/opt/lake-mcp/compose.yaml, /etc/lake-mcp/mcp.env', 'root 0644 / 0600', 'configs/datalake/access/mcp-clickhouse.compose.yaml.tmpl + Vault', '32.1'],
    ['ollama-1', '/etc/nginx/sites-available/owui-sidecars (location = /clickhouse)', 'root 0644', 'this guide', '32.2'],
    ['monitoring .80', 'graf-data volume: plugin grafana-clickhouse-datasource 4.23.4; data source uid clickhouse-lake (API); folder data-lake', 'grafana', 'configs/datalake/grafana/datasource-clickhouse-lake.yaml.tmpl, lake-*.json, build_lake_dashboards.py', '31'],
    ['nific1', 'build-lake-security-v1.py run dir; /run/dl14-nifi/{token,ids.json}', 'root (tmpfs)', 'configs/datalake/nifi/build-lake-security-v1.py', '30.2'],
    ['UDM-SE', 'static DNS lake.example.com A 10.1.0.170 (id 9aa6a0e7)', 'n/a', 'out/dl-15', '33.2'],
    ['Cloudflare', 'Access app 3f6f60a1 (lake.example.com); tunnel route pending', 'n/a', 'out/dl-15', '33.4, 33.5'],
])
end()
