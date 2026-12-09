# mon-05: secrets hygiene after the svc-kafka-exporter rotation, OP #1067, 2026-11-24 08:25-08:47 UTC (agent-secrets2, coordinator labadmin-7e)

James approved "fix all" for the three follow-ups in `mon-04-rotation.md` (OP #1067). No secret value was printed, logged or put on a
command line. Value checks were sha256 comparisons inside a script that printed only MATCH/NOT-IN-VAULT, or `grep -F -f <root 0600 tmpfs file>`
that printed only paths or counts. Vault access was through an LDAP token (claude.admin, `vault-admin`), revoked at the end.
SSH to ksec1-3 went through a ProxyCommand jump via .202.80.

## 1. KSEC plaintext secrets files: removed on all three brokers

**Search** (`find /home/*/kafka-deploy /root /opt/kafka /etc/kafka /home -maxdepth 4` for `*.secrets *.env *.properties *secret* *.args *jaas*`.
It printed key names only, with values replaced by `<redacted>`):

| host | file | verdict |
|---|---|---|
| ksec1/2/3 | `/home/claude_admin/kafka-deploy/cluster.secrets` (claude_admin 0600, 405 B, 2026-09-06) | **removed** |
| ksec1/2/3 | `/home/claude_admin/kafka-deploy/lib/secrets.sh` | code only, no values; kept |
| ksec1/2/3 | `/opt/kafka/4.4.0/config/kraft/server.properties` (kafka 0640) | the live broker config; its 3 ssl passwords match Vault `keystore` v2 (current). **Kept**, because the broker reads it |
| ksec1/2/3 | `/opt/kafka/4.4.0/config/{consumer,producer,connect-*}.properties` | stock files, commented examples only |

**Hash check against Vault** (`secret/kafka-sasl/*`, every non-destroyed version), identical on all three hosts:

| cluster.secrets key | Vault match |
|---|---|
| KEYSTORE_PASSWORD | `secret/kafka-sasl/keystore` `keystore_pw` v2 (current) |
| TRUSTSTORE_PASSWORD | `secret/kafka-sasl/keystore` `truststore_pw` v2 (current) |
| SCRAM_ADMIN_PASSWORD | `secret/kafka-sasl/kafka-admin` v2 (current) |
| SCRAM_PW_svc_broker | `secret/kafka-sasl/svc-broker` v1 (current) |
| SCRAM_PW_svc_nifi_kafka | `secret/kafka-sasl/svc-nifi-kafka` v3 (current) |
| SCRAM_PW_svc_topic_manager | `secret/kafka-sasl/svc-topic-manager` v2 (current) |
| SCRAM_PW_svc_kafka_exporter | `secret/kafka-sasl/svc-kafka-exporter` v2 (the OLD, revoked value) |

Every value was already in Vault, so **no Vault write was needed**.

**Consumer check before deleting** (all three hosts: none found): systemd unit files and `systemctl show` EnvironmentFiles/ExecStart; cron
(`/etc/crontab /etc/cron.* /var/spool/cron`); `grep -rlF cluster.secrets /etc /opt /usr/local /srv`; `lsof`; process cwd/args. The only
reader is the installer `kafka-deploy/Setup-kafka-saslssl.sh`, which runs once at build time. A rebuild must now render the file from Vault.

```
ssh ksec{1,2,3} 'F=/home/claude_admin/kafka-deploy/cluster.secrets; sudo lsof "$F" && exit 1; sudo shred -u "$F"; ls -l "$F"'
-> shredded; "No such file or directory" on all three
```
A value sweep (`grep -rlsF -f <values>` over /etc /opt /root /home /usr/local /srv /var/lib /tmp /run) found no other copy in
kafka-deploy (`cluster.conf`, `kafka-all.yml` and `nodes.csv` hold no secret values).

**Not removed (out of scope, reported):** on ksec1 and ksec3, `/etc/default/kafka-exporter` (root 0600) contains the OLD revoked exporter
password in `KAFKA_EXPORTER_OPTS`. These are the standby exporters (the A/A' design). The unit is **disabled and inactive** on both. If one is
ever started it will fail authentication. Repoint it to the v3 `sasl.args` pattern used on ksec2, or drop the standby.

## 2. Vault: pre-rotation exporter password destroyed

Hash comparison of every version of `secret/kafka-sasl/svc-kafka-exporter`: v1 != v2 (v1 is an even older, different value), v3 = current.
So only v2 held the old password.
```
POST secret/destroy/kafka-sasl/svc-kafka-exporter {"versions":[2]}  -> 204
metadata read-back:
  v1 destroyed=False created=2026-09-06T03:51:49Z   (different value; left as is)
  v2 destroyed=True  created=2026-09-06T20:52:47Z
  v3 destroyed=False created=2026-11-24T08:19:27Z   (current; read OK, password present)
```
Optional: v1 is a still-readable older exporter password. Destroy it too if you want no history at all.

## 3. Wazuh: process command lines no longer collected, stored copies purged

**(a) Read-only findings (wazuh-1 .202.160, Wazuh v4.14.10):**
- Manager `ossec.conf` syscollector had `<processes>yes</processes>`. Shared `agent.conf` for groups `default` (54 agents) and `Ubuntu`
  (0 agents) was empty, so every agent ran its local default (`processes yes`). Agent OSes: ubuntu, rhel (3 example-tools), windows (5).
- Dependencies: the ruleset has only rule 221 ("Syscollector event", level 0, ignore) for syscollector. Custom rules have no process match.
  Vulnerability detection (`<vulnerability-detection>` enabled) uses packages/OS/hotfixes, not processes.
  Vector reads only `/var/ossec/logs/alerts/alerts.json`. The only consumer of process data is the dashboard's IT Hygiene > Processes view,
  which will now be empty.

**(b) Change:**
- New `/var/ossec/etc/shared/{default,Ubuntu}/agent.conf`: two full syscollector blocks (`os="Linux"` and `os="Windows"`, the latter with
  `hotfixes yes`). Every value equals the live 4.14.10 agent default except `<processes>no</processes>`. Full blocks were used so the result
  does not depend on wodle merge order. `verify-agent-conf -f`: OK (only a warning that `hotfixes` is Windows-only).
- Backups: `/root/backup-1067/{default,Ubuntu}-agent.conf.pre-1067-20261124T083509Z`. They were first written inside `shared/<group>/` and
  then moved out, so they are not distributed in merged.mg. merged.mg was checked: 0 `pre-1067` entries, `<processes>no` present.
- Manager `ossec.conf`: `processes yes` -> `no` (backup `/var/ossec/etc/ossec.conf.pre-1067-20261124T083509Z`), `wazuh-analysisd -t` OK,
  `systemctl restart wazuh-manager` (08:35).
- **Note:** agents use the default `auto_restart`, so each **wazuh-agent service** restarted once when it received the new merged.mg.
  The hosts did not restart. That is how the syscollector setting takes effect. All 54 reached `group_config_status=synced`.
  Live config read back through the API (`/agents/<id>/config/wmodules/wmodules`): `processes: "no"` on 033 ksec2 (ubuntu), 046 (rhel),
  039 dc1 (windows) and 051 (ubuntu).

**(c) Purge:**
- wazuh-db: `sys_processes` = **0 rows across all 55 agent DBs** after the change (the agents cleared their rows on restart). Agent 033's
  DB still held the old value in free pages (raw `grep -F` hit), so `agent 033 vacuum` was run -> ok.
- Indexer: `DELETE wazuh-states-inventory-processes-wazuh-1` (13,976 docs) -> acknowledged. The manager's indexer connector re-created the
  index **empty (0 docs, still 0 at 08:45)**. All other `wazuh-states-*` indices were untouched.
- Connector local queue `/var/ossec/queue/indexer/db/wazuh-states-inventory-processes-wazuh-1/` (RocksDB, 12 MB, 3 .sst files held the old
  value): `systemctl stop wazuh-manager`, files shredded, `start`. The manager re-created it empty (second manager restart, ~08:39).
- **wazuh-1 re-sweep** (`grep -rlsaF -f <old>` over /var/ossec, /var/lib/wazuh-indexer, /var/log, /etc, /var/lib/vector, /tmp): **0 files**.
- ksec2 agent `/var/ossec/queue/syscollector/db/local.db`: **0 matches** after the config took effect, so it did not need deleting.

**Journald on ksec2:**
```
journalctl --rotate
journalctl -D /var/log/journal/<id>/ --vacuum-time=38min     # 38 min = now(08:41) - 08:03 cutoff, both machine-id dirs
```
- **Deviation, read this:** `--vacuum-time` judges an archived file by its **first** entry (the timestamp in the archived file name), not
  its last. The file that `--rotate` just closed started before 08:03, so it was deleted as well. **ksec2's local journal now starts at
  08:41:45 UTC.** The 08:03-08:41 local entries are gone from ksec2, including the exporter restart and OP #1067 sudo records. Copies
  forwarded off-host (Wazuh alerts, Graylog) are unaffected. Freed 133.7 MB + 478.5 MB. Disk use is now 16 MB.
- The orphaned old machine-id dir `7692e573.../system.journal` (entries 2026-11-08 21:31-21:33, 118 matches, not open by journald) cannot
  be removed by vacuum because of its active-style name. It is entirely older than the cutoff, so it was removed with `rm`.
- Verified with decompressed `journalctl --file <f> -o export | grep -caF -f <old>` (raw grep misses compressed fields): **0 matches in
  every remaining journal file**. Full ksec2 re-sweep of /var/ossec /var/log /etc /home /root /opt /tmp /var/tmp /var/lib: **0 files**.

How the old value was referenced for these checks: it was read from ksec1 `/etc/default/kafka-exporter` (Vault v2 was already destroyed)
and piped `ssh ksec1 'sudo python3 -I /tmp/<extract>.py' | ssh <host> 'sudo bash /tmp/<recv>.sh'` into `/run/as2/old` (root 0600 tmpfs) on
ksec2 and wazuh-1. Before use, it was hash-checked to differ from the live v3 value. All copies were shredded afterwards.

## 4. Verification

| check | before (08:34:56) | after (08:45:59) |
|---|---|---|
| Wazuh agents Active | 54 + Active/Local = 55, 0 disconnected | 55, 0 disconnected |
| `wazuh-alerts-*` doc count | 4,001,045 | 4,012,152 (rising) |
| alerts per 10 min (indexer histogram) | ~5,000-5,700 typical | 08:30 bucket 19,699 (agent restart burst), 08:40 partial 4,138 = normal |
| Vector `ksec` kafka sink sent_events_total -> `lake.wazuh.alerts.v1` | 70,143 | 81,694 (rising); Prometheus `up{job="wazuh-vector"}`=1 |
| wazuh-manager/indexer/filebeat/vector/dashboard | active | active |
| KSEC | | `kafka-combined` active on ksec1-3; `kafka-exporter` active on ksec2; Prometheus `up` = 1 for kafka-ksec-jmx x3, kafka-ksec-tls x3, kafka-ksec-exporter |
| processes inventory | 13,976 docs | 0 docs; wazuh-db 0 rows |

Secrets left in cleaned locations: none (cluster.secrets gone x3; ksec2 local.db, journals, wazuh-db, indexer and connector queue: 0 matches).

## Cleanup
- `/tmp/as2-*` and `/run/as2` removed or shredded on ksec1-3 and wazuh-1 (verified 0 left).
- Vault LDAP token revoked (revoke-self). Local scratch `C:\Users\labadmin\Scripts\owui-ha\scratch\agent-secrets2\` shredded and removed.

## Follow-ups
1. ksec1/ksec3 `/etc/default/kafka-exporter` holds the dead exporter password (standby, disabled). Repoint it to the sasl.args/v3 pattern or retire it.
2. Vault `secret/kafka-sasl/svc-kafka-exporter` v1 (an older, different value) is still readable. Destroy it if no history is wanted.
3. `Setup-kafka-saslssl.sh` expects `cluster.secrets`. A rebuild should render it from Vault into tmpfs and shred it after.
4. Graylog/off-host copies of ksec2's journal (the old command line before 08:20) were not touched.
5. Dashboard IT Hygiene > Processes is now empty fleet-wide (intended). To get per-host process visibility without argv, it would have to come from another source.
