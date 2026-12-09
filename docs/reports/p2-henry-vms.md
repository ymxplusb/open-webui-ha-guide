# #1055 Phase 2: owui-a / owui-b / owui-db built and baselined

Seat t1y (session labadmin-14), 2026-11-24 ~02:40–03:20 UTC. Brief: `briefs/p2-henry-build-vms.md`. Skill: `/deploy-vm` + `_standards/fleet-baseline.md`.
**Not touched:** ollama-1, the current Open WebUI, `chat.int` DNS, Cloudflare. **.169 (VIP):** no DNS and no Registry row (see "For James").

## 1. What was built

| VM | vCenter ID / path | IP / FQDN | Size | Host (actual) | Datastore | Registry id |
|---|---|---|---|---|---|---|
| owui-a | vm-15535 `/example/vm/Applications/owui-a` | 10.1.0.166 / owui-a.int.example.internal | 4 vCPU / 8 GB / 60 GB | esxi-1 10.1.1.25 | `Host_1_Local` | 444 |
| owui-b | vm-15536 `/example/vm/Applications/owui-b` | 10.1.0.167 / owui-b.int.example.internal | 4 vCPU / 8 GB / 60 GB | esxi-2 10.1.1.26 | **`Host_3_Local`** (the only local datastore on esxi-2, see §3) | 445 |
| owui-db | vm-15537 `/example/vm/Database/owui-db` | 10.1.0.168 / owui-db.int.example.internal | 4 vCPU / 16 GB / 250 GB | cloned on esxi-3 .176.27; **DRS moved it to esxi-6 10.1.1.30 at power-on** | `vsanDatastore` (default policy, FTT=1, spbm `aa6d5a82…`) | 446 |

- Template `Ubuntu_24.04_Server` (generalized). Each clone has a unique machine-id (`af78b46a…`, `6fc2b1fd…`, `d6f9bdd8…`) and its own SSH host keys. ED25519 fingerprints: owui-a `SHA256:8bVoy8epiY+9CheaeVAss5IoyMtNXZ7NNNAKUo31rrI`, owui-b `SHA256:IRY8igrdRt0KZcRvLAPH4lkviTVZtbpBV6zESYY22p8`, owui-db `SHA256:5+eqainoVW9HHcOlLOxLzmf0hCRxEaNV8WrEAc+OVao`.
- Disks grown: VMDK, then partition, PV, LV and ext4. `vg_free = 0` on all; `/` = 56 G / 56 G / 243 G (the rest of each disk is the 1 G /boot/efi and 2 G /boot partitions).
- DRS rule **`owui-a-b-separate-hosts`**: anti-affinity, enabled, **mandatory**. owui-a on .25, owui-b on .26. (Both sit on host-local datastores, so DRS can't move them anyway.)
- LabCluster: DRS fullyAutomated, HA enabled.

## 2. Verification evidence (all re-checked at the end)

| Check | Result |
|---|---|
| IPs free before build (Registry → DC1 DNS → ping → ARP → vCenter) | Registry: no row with .166–.169, names unused. DC1: NXDOMAIN ×4 A/PTR (control `ollama-1` resolves). Ping rc=1 ×4. ARP from .44 INCOMPLETE ×4. vCenter `-guest.ipAddress` empty ×4 (control .44 → ollama-1) |
| DNS A + PTR (static) | DC1 **and** DC2: A .166/.167/.168, PTR `owui-x.int.example.internal.`; control name returns nothing |
| AD join | `CN=OWUI-A/B/DB,OU=Ubuntu,DC=int,DC=example,DC=internal`. `adcli testjoin` OK. AES256+AES128 keys in keytab. `id labadmin` resolves; `id zz-no-such-user-9` rejected (control) |
| Login policy (§4) | sssd `access_provider=simple`, `simple_allow_groups = Domain Admins, Linux-Admins`. `sssctl` claude.admin → `pam_acct_mgmt: Success`; svc-grafana-ldap → `Permission denied` (control). `sudo -l -U labadmin` → `(ALL : ALL) ALL`. sshd: claude_admin/codex_admin `passwordauthentication no`, james → `yes` (control). mkhomedir on. `visudo -c`, `sshd -t` pass |
| SSH by exit code | claude_admin key + `sudo` rc=0 ×3. codex_admin key + `sudo` rc=0 ×3. Wrong key refused rc=255 (control). james / labadmin: key files carry `labadmin-github` `SHA256:46KOfQoo…`. **Live login not tested: that key is James's and Claude must not use it** |
| Salt | Minions 3006.30, ids `owui-a/b/db`. Guest `key.finger` == master `salt-key -f` **exact match** before accept. Pillar `environment_baseline:network` = devnet (control owui-1 same) |
| Salt baseline via pipeline 2277 (commit 4174adb = master `.baseline_commit`) | deploy-canary 4662 (owui-a): 30/30 ok, 24 changed. deploy-production 4663 (a,b,db): owui-a **0 changed**; b/db 30/30 ok, 24 changed. Retry 5210 (a,b,db): **30/30 ok, 0 changed on all three** |
| Effective DNS / SRV / time / IPv6 | resolvectl ens33 = .5 .16. `_ldap._tcp` SRV → dc1 + dc2. NTPSynchronized=yes, server 10.1.0.5. `disable_ipv6=1` |
| Logging | `rsyslogd -N1` OK. `logger` probe **arrived in Graylog** from owui-a/b/db (gl2_remote_ip .166/.167/.168, 03:07 UTC). Aria Logs (.202.11) is intentionally off (OP #647), so Aria receipt is **pending** |
| Wazuh | Pipeline deploy-wazuh-canary 4664 (owui-a) and deploy-wazuh-production 4665 (b, db): 5/5 ok each. Agent 4.14.10-1 active. Manager shows **Active**: owui-a 051, owui-db 052, owui-b 053 |
| node_exporter | `prometheus-node-exporter` 1.7.0-1ubuntu0.3, :9100, ufw 9100 only from 10.1.0.80. Prometheus job `ubuntu-node-exporter`: owui-a/b/db **up** (control ht-1 up) |
| Nessus | local `nessus` user, scanner key `SHA256:qe3emp4579g41a7ZBy9kE3d9pxXksf3Sk6vQ8IVjpn4`, `/etc/sudoers.d/nessus` NOPASSWD, password locked. **From snoopy (.82) with the scanner key: login + sudo rc=0 ×3**; wrong user rc=255 (control) |
| Packages (step 7) | All 3: docker.io 29.1.3-0ubuntu3~24.04.2, docker-compose-v2 2.40.3 (docker enabled/active, as packaged). owui-a/b: nginx 1.24.0-2ubuntu7.21, haproxy 2.8.30, keepalived 2.2.8, nfs-common 2.6.4: **nginx/haproxy/keepalived disabled + inactive** (installed with `policy-rc.d` so they never started). owui-db: nfs-kernel-server 2.6.4 (nfs-server active per package default, **0 exports**). No config written |
| Registry | systems 444/445/446 `applied` (ad_joined true, salt_minion_id, network 10.1.0.0/24, hosted_on = actual ESXi). accounts 821–832 `applied` (claude_admin, codex_admin [agent]; james [local human]; labadmin [ad human] per host), unresolved_refs [] |

## 3. Deviations and facts the plan didn't have

1. **The local datastore labels are swapped vs host numbers.** Read from vCenter: `.176.25 → Host_1_Local (datastore-2009)`, **`.176.26 → Host_3_Local (datastore-1037)`**, **`.176.27 → Host_2_Local (datastore-1033)`**. The plan's "esxi-2 + Host_2_Local" failed (`Unable to access file [Host_2_Local]`) and created no partial VM. owui-b was built on esxi-2 with its own local disk, labelled `Host_3_Local`. **The plan and rick-capacity.md should be corrected.** Renaming the datastores is James's call.
2. **owui-db runs on esxi-6 (.176.30), not esxi-3.** Cloned to .27, DRS (fullyAutomated) placed it on .30 at power-on. Not esxi-7. Left to DRS.
3. **owui-db has vSAN components on esxi-7.** Read-only query (`HostVsanInternalSystem.QueryVsanObjects` + `QueryPhysicalVsanDisks` + host `scsiLun`). 18 components, all ACTIVE, **5 on esxi-7 (.176.31)**:

   | Object | Components on esxi-7 | Rest |
   |---|---|---|
   | VM home namespace `d9f9046b-fe4d-5e36-78d5-b483511fc29a` | 3: KINGSTON SEDC500 `naa.50026b7683963678`, SSV8 `t10.ATA_____SSV8…2311`, Samsung 970 EVO Plus `t10.NVMe…435BAD0155382500` | .27 ×1, .30 ×4, witness .26 |
   | Hard disk 1, 250 GiB `daf9046b-8c67-f7a0-2d3c-b483511fc29a` | 2: INTEL SSDSC2BP48 `naa.55cd2e404b6f845e`, KINGSTON SEDC500 `naa.50026b768396378d` | .25 ×3, .26 ×1, .27 ×2, witness .30 |

   **James ruled: keep on vSAN and monitor.** Not changed.
4. **Write-latency baseline (build day).** node_exporter average write latency: owui-db 2–5 ms, owui-a 0.97 ms, owui-b 0.70 ms. Coordinator's synced 8 KB writes: owui-db 4.2 ms, owui-a 0.55 ms.
5. **Monitoring alert created** (Grafana `graph.example.com`, DevNet Prometheus datasource `P1809F7CD0C75ACF3`): rule **`eg588shhm251cc`** "owui-db disk write latency > 20 ms (vSAN, esxi-7 components)", folder example Systems, group `owui-ha-1055`. Expression `1000*rate(node_disk_write_time_seconds_total{instance="owui-db…:9100",device=~"sd[a-z]"}[5m]) / clamp_min(rate(node_disk_writes_completed_total{…}[5m]),1e-9)`, last > 20, for 10m. First evaluation health=ok, state Normal. Proof it can fire: the same expression at `> 1` returns owui-db (2.06 ms) and at `> 20` returns nothing.
   **Gap:** this Grafana has **no contact points**, and the root policy receiver is `empty`. The alert shows in Grafana but **notifies nobody** (see For James).
6. ht-1, the reference peer, has no `nessus` account. The standard plus ollama-1/sonar/git do, so the standard was applied.

## 4. For James / not done by me

- **Alert delivery:** Grafana has no contact point, so pick one (email via the SMTP relay, or mirror the rule into Prometheus/Alertmanager `rules/`, which is where the estate's other alerts route).
- **VIP .169:** the brief asked for a "Registry note" only. The Registry `notes` field is human-owned (it would queue for your review) and there is no VIP record model I could write. Nothing was written for .169; it still answers nothing. Reserve it however you prefer.
- **UniFi DHCP reservations/exclusions** for .166–.169 (rick-capacity build gate). Not in this brief, so not done.
- **james / labadmin live SSH login** on the three hosts: only you can test it with your key.
- **Aria Logs receipt** is pending until AriaLogInsight is powered on (OP #647).
- **Datastore label swap** (§3.1): rename `Host_2_Local` ↔ `Host_3_Local` or leave it. Update BUILD-PLAN/rick-capacity either way.

## 5. Changes made outside the three VMs (with rollback)

| Where | Change | Rollback |
|---|---|---|
| vCenter | 3 VMs, DRS rule `owui-a-b-separate-hosts` | `/delete-vm` per VM; `govc cluster.rule.remove -cluster LabCluster -name owui-a-b-separate-hosts` |
| DC1 (replicated to DC2) | static A + PTR for owui-a/b/db; computer accounts OWUI-A/B/DB in OU=Ubuntu | `/delete-vm` (removes both) |
| Salt master .202.40 | `pillar/environment_baseline/hosts/owui-{a,b,db}.sls` (root:salt 0640); 3 entries in `pillar/top.sls`; 3 accepted keys | backup `pillar/top.sls.pre-1055-202611240303`; `salt-key -d <id>` |
| Prometheus .202.80 | 3 targets in job `ubuntu-node-exporter`; SIGHUP reload | backup `/opt/monitoring/prometheus/prometheus.yml.pre-1055-202611240312` |
| Grafana | alert rule `eg588shhm251cc` | delete the rule |
| Codex Registry | systems 444–446, accounts 821–832 (run id `deploy-vm-owui-1055-20261124T0250Z`) | tombstone |
| Wazuh manager | agents 051/052/053 | remove agents |
| Memory | `infrastructure.md` DevNet table: 3 rows | edit |

Cleanup: bootstrap scripts deleted from all VMs, DC1 (`Test-Path` False) and the Salt master. One-time AD passwords were generated in-process, sent only on stdin, and never written or printed. A scratch Python venv (pyvmomi 8.0.3.0.1) remains in `scratch/t1y/venv` on admin-ws only.

## 6. Commands as run (in order; secrets as `<placeholders>`; with the output that proved each step)

Environment: Git Bash on Windows, `export MSYS_NO_PATHCONV=1; source ~/.govc-credentials; G=~/bin/govc.exe`.

### 6.1 Pre-flight (read-only)
```bash
python ~/.claude/bin/codex_registry.py get systems > sys.json      # 182 rows; none with .166-.169; no owui-a/b/db
nslookup 10.1.0.166 10.1.0.5     # (x4 IPs) -> "Non-existent domain"
nslookup owui-a.int.example.internal 10.1.0.5   # (x3) -> Non-existent; control ollama-1 -> .44
ping -n 1 -w 1500 10.1.0.166          # (x4) rc=1
ssh -n -i ~/.ssh/claude_admin claude_admin@10.1.0.44 'ping -c1 -W1 10.1.0.166; ip neigh show 10.1.0.166'   # INCOMPLETE
$G find / -type m -guest.ipAddress 10.1.0.166    # (x4) empty; control .44 -> /example/vm/Applications/ollama-1
$G vm.info owui-a                                      # (x3) no output = name free
$G device.info -vm Ubuntu_24.04_Server "disk-*"       # 26,214,400 KB (25 GiB)
$G datastore.info Host_1_Local Host_2_Local Host_3_Local vsanDatastore
$G object.collect -json /example/host/LabCluster configurationEx   # drs enabled fullyAutomated; ha enabled
```

### 6.2 Clone (powered off)
```bash
$G vm.clone -vm=Ubuntu_24.04_Server -host=10.1.1.25 -ds=Host_1_Local -folder=/example/vm/Applications \
  -pool=/example/host/LabCluster/Resources -net='DevNet Data' -c=4 -m=8192 -on=false owui-a          # ...OK
$G vm.clone ... -host=10.1.1.26 -ds=Host_2_Local ... owui-b
#   FAILED: "Unable to access file [Host_2_Local]"; vm.info owui-b -> empty (no partial VM)
#   DIAG:  $G object.collect -s /example/host/LabCluster/10.1.1.2{5,6,7} datastore
#          $G object.collect -s Datastore:<id> name
#          -> .25=Host_1_Local  .26=Host_3_Local  .27=Host_2_Local  (labels swapped)
$G vm.clone ... -host=10.1.1.26 -ds=Host_3_Local -folder=/example/vm/Applications ... -c=4 -m=8192 -on=false owui-b   # OK
$G vm.clone ... -host=10.1.1.27 -ds=vsanDatastore -folder=/example/vm/Database ... -c=4 -m=16384 -on=false owui-db   # OK
```

### 6.3 Disk size, customization, power on
```bash
$G vm.disk.change -vm owui-a -disk.label "Hard disk 1" -size 60G     # owui-b 60G, owui-db 250G
$G vm.customize -vm owui-a -name owui-a -domain int.example.internal -ip 10.1.0.166 -netmask 255.255.255.0 \
  -gateway 10.1.0.1 -dns-server 10.1.0.5,10.1.0.16 -dns-suffix int.example.internal    # (x3)
$G device.info -vm owui-a "disk-*"     # 62,914,560 / 62,914,560 / 262,144,000 KB
$G vm.power -on owui-a                  # vm-15535 / vm-15536 / vm-15537 ... OK
$G vm.ip -wait=6m -a owui-a             # 10.1.0.166 (.167, .168)
```

### 6.4 First login, guest disk
```bash
ssh -o StrictHostKeyChecking=accept-new -i ~/.ssh/claude_admin claude_admin@10.1.0.166 \
  'hostname -f; cat /etc/machine-id; for k in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf $k; done'   # unique ids/keys
ssh -i ~/.ssh/claude_admin claude_admin@<ip> 'sudo growpart /dev/sda 3; sudo pvresize /dev/sda3; \
  sudo lvextend -l +100%FREE /dev/ubuntu-vg/ubuntu-lv; sudo resize2fs /dev/ubuntu-vg/ubuntu-lv; vgs; df -hT /'
#   -> vg_free 0g; / 56G, 56G, 243G
```

### 6.5 DRS rule
```bash
$G cluster.rule.create -cluster LabCluster -name owui-a-b-separate-hosts -enable -mandatory -anti-affinity owui-a owui-b   # OK
$G cluster.rule.info -cluster LabCluster -name owui-a-b-separate-hosts      # VM: owui-a, VM: owui-b
$G object.collect -s vm/Applications/owui-a runtime.host                    # host-9=.25; owui-b host-1004=.26; owui-db host-15007=.30
```

### 6.6 vSAN component placement (read-only, pyVmomi)
```bash
py -3.12 -m venv venv && venv/Scripts/python -m pip install pyvmomi==8.0.3.0.1
set -a; source ~/.govc-credentials; set +a
venv/Scripts/python -I vsan_layout.py owui-db     # QueryVsanObjects on namespace + disk objects; QueryPhysicalVsanDisks per host
venv/Scripts/python -I vsan_unknown.py            # disk_objects -> devName for 6 unmapped disks
venv/Scripts/python -I vsan_dev2host.py           # devName -> host via host.config.storageDevice.scsiLun
```
- RETRY: the first run used `diskMapping`, which is empty in this cluster, so every disk mapped to "UNKNOWN-HOST" and it printed `ANY ON esxi-7: False`. **That result was invalid and was not reported.** The fixed runs give the table in §3.3. (Scripts are in `scratch/t1y/`; ESXi SSH is off, so `esxcli vsan debug` wasn't an option.)

### 6.7 Codex Registry
```bash
python ~/.claude/bin/codex_registry.py upsert systems --skill deploy-vm --run-id deploy-vm-owui-1055-20261124T0250Z \
  --key hostname=owui-a --field kind=vm --field ip=10.1.0.166 --field fqdn=owui-a.int.example.internal \
  --field os="Ubuntu 24.04.5 LTS" --field role="Open WebUI HA frontend A (OP #1055)" --field vcpu:=4 --field ram_gb:=8 \
  --field lifecycle=active --field power_state=on --field ad_joined:=false --field last_verified_at=<UTC> \
  --field 'attributes.build:={"method":"deploy-vm","template":"Ubuntu_24.04_Server","datastore":"Host_1_Local"}' \
  --ref network_id=networks:subnet=10.1.0.0/24 --ref hosted_on_id=systems:hostname=10.1.1.25
#   -> {"state":"applied","id":444}; owui-b 445; owui-db 446
```
- RETRIES: `--field attributes.op=…` → 403 (deploy-vm may not write it). `attributes.build` as a string → 422 (must be an object). Dotted `attributes.build.method=…` → 422 (single top-level key). Fixed with a JSON value via `:=`.

### 6.8 DNS + AD computer account (DC1), then AD join (guest)
```bash
scp -i ~/.ssh/claude_admin dns-ad-owui.ps1 claude_admin@10.1.0.5:dns-ad-owui.ps1
OTP=$(python -c "import secrets,sys; sys.stdout.write(secrets.token_urlsafe(30))")      # never printed
printf '%s\n' "$OTP" | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.5 \
  "powershell -NoProfile -ExecutionPolicy Bypass -File dns-ad-owui.ps1 owui-a 10.1.0.166"
#   script: OTP from [Console]::In; Add-DnsServerResourceRecordA -ZoneName int.example.internal -Name owui-a -IPv4Address <ip> -CreatePtr;
#           New-ADComputer -Name OWUI-A -SamAccountName 'OWUI-A$' -DNSHostName owui-a.int.example.internal \
#             -Path 'OU=Ubuntu,DC=int,DC=example,DC=internal' -AccountPassword <OTP> -Enabled $true
#   -> A=10.1.0.166 PTR=owui-a.int.example.internal. ADDN=CN=OWUI-A,OU=Ubuntu,...
scp -i ~/.ssh/claude_admin join-ad.sh claude_admin@10.1.0.166:/tmp/
printf '%s\n' "$OTP" | ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.166 "sudo -n bash /tmp/join-ad.sh owui-a"; OTP=
#   join-ad.sh: apt install sssd-ad sssd-tools adcli krb5-user libnss-sss libpam-sss (NEEDRESTART_MODE=l)
#     /etc/krb5.conf (realm int.example.internal, udp_preference_limit 0, rdns false, kdc dc1)
#     printf '%s' "<OTP>" | adcli join --domain int.example.internal --domain-realm int.example.internal \
#        --domain-controller 10.1.0.5 --login-type computer --stdin-password --computer-name OWUI-A --host-fqdn owui-a.int.example.internal
#     /etc/sssd/sssd.conf written whole, 0600 (fleet-baseline §3 + access_provider=simple, simple_allow_groups=Domain Admins, Linux-Admins, ldap_sasl_authid=OWUI-A$)
#     pam-auth-update --enable mkhomedir; systemctl restart sssd
#     /etc/sudoers.d/91-ad-linux-admins "%linux-admins ALL=(ALL:ALL) ALL" (visudo -cf before install)
#     /etc/ssh/sshd_config.d/60-agent-keys-only.conf, 65-ad-linux-admins-password.conf; sshd -t; systemctl reload ssh
#   -> "Sucessfully validated join to domain int.example.internal", PASS testjoin, id labadmin, control rejected
```
- FIXES: the script's `klist -k` showed no enctypes, so the AES check printed nothing; it's now `klist -k -e`. sssctl right after the sssd restart printed nothing, so a short wait was added. The owui-b/db runs ended rc=141 (SIGPIPE on my output filter) before the last checks, so every check was re-run directly on all three:
```bash
ssh ... 'sudo -n bash -c "visudo -c; sshd -t; sshd -T -C user=claude_admin,host=x,addr=10.9.0.2 | grep passwordauthentication; \
  sshd -T -C user=james,...; sssctl user-checks -a acct -s sshd claude.admin; sssctl user-checks -a acct -s sshd svc-grafana-ldap; \
  sudo -l -U labadmin; grep mkhomedir /etc/pam.d/common-session; systemctl is-active sssd"'
ssh -i ~/.ssh/claude_admin claude_admin@10.1.0.44 'dig +short @10.1.0.5 owui-a.int.example.internal; dig +short @10.1.0.16 ...; dig +short @10.1.0.5 -x 10.1.0.166'
```

### 6.9 Salt minion enrollment and key acceptance
```bash
tr -d '\r' < salt-system-baseline/bootstrap/enroll-ubuntu.sh > enroll-ubuntu.sh   # FIX: Windows checkout is CRLF ("pipefail: invalid option")
scp enroll-ubuntu.sh claude_admin@<ip>:/tmp/; ssh ... "sudo -n bash /tmp/enroll-ubuntu.sh owui-a"
#   -> minion_id=owui-a master=10.1.0.40 version=3006.30  local: f9:6e:4a:1c:...:48:4b
#   (first CRLF attempt installed nothing: no salt-minion, no /etc/salt)
ssh claude_admin@10.1.0.40 "sudo -n salt-key -f owui-a --out=json"     # compared == guest fingerprint, then:
ssh claude_admin@10.1.0.40 "sudo -n salt-key -y -a owui-a"            # Key for minion owui-a accepted.
ssh claude_admin@10.1.0.40 'sudo -n salt "owui-*" test.version'       # 3006.30 (this glob also pinged owui-1/owui-lab, read-only; use exact ids)
```

### 6.10 Pillar
```bash
scp pillar-owui.sh claude_admin@10.1.0.40:/tmp/; ssh ... 'sudo -n bash /tmp/pillar-owui.sh'
#   cp -a top.sls top.sls.pre-1055-<ts>; writes hosts/owui-{a,b,db}.sls (network devnet, interface ens33, ad_mode kerberos,
#   ad_joined true, logging.graylog_enabled true; root:salt 0640); inserts 3 list-match entries after "owui-1"; prints diff
ssh ... 'sudo -n salt owui-a saltutil.refresh_pillar; sudo -n salt owui-a pillar.get environment_baseline:network'   # devnet (control owui-1 devnet)
```

### 6.11 Baseline and Wazuh through GitLab (project 57 `labadmin/salt-system-baseline`, pipeline 2277)
```bash
ssh claude_admin@10.1.0.40 'sudo -n cat /srv/salt-cluster-staging/salt/environment_baseline/.baseline_commit'   # 4174adb9... == pipeline sha
export MSYS_NO_PATHCONV=1      # FIX: without it Git Bash rewrote /api/v4/... into "C:/Program Files/Git/api/v4/..."
python "C:/Users/labadmin/.claude/tools/example-tools/gl_api.py" POST /api/v4/projects/57/jobs/4662/play \
  '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-a"}]}'                 # deploy-canary
python .../gl_api.py POST /api/v4/projects/57/jobs/4663/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-a,owui-b,owui-db"}]}'  # deploy-production
python .../gl_api.py POST /api/v4/projects/57/jobs/4663/retry                                 # -> job 5210 (second apply)
python .../gl_api.py POST /api/v4/projects/57/jobs/4664/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-a"}]}'  # deploy-wazuh-canary
python .../gl_api.py POST /api/v4/projects/57/jobs/4665/play '{"job_variables_attributes":[{"key":"TARGET_MINIONS","value":"owui-b,owui-db"}]}'  # deploy-wazuh-production
python .../gl_api.py GET /api/v4/projects/57/jobs/<id>/trace > job<id>.log; python parse_salt_job.py job<id>.log
#   4662: owui-a 30/30 ok, 24 changed | 4663: a 0 changed, b/db 30/30 ok 24 changed | 5210: all 30/30 ok 0 changed
#   4664/4665: wazuh 5/5 ok on each
```
The jobs are `allow_failure: true`, so job "success" alone proves nothing. The per-minion Salt JSON in each trace was parsed instead.

### 6.12 Post-baseline checks
```bash
ssh ... 'sudo -n ssh-keygen -lf /etc/ssh/authorized_keys/<identity>; resolvectl dns ens33; host -t SRV _ldap._tcp.int.example.internal; \
  timedatectl show -p NTPSynchronized --value; timedatectl show-timesync -p ServerName --value; sysctl -n net.ipv6.conf.all.disable_ipv6; \
  sudo -n rsyslogd -N1; logger -t owui-1055-baseline "graylog-arrival-probe $(hostname) $(date -u +%H%M%S)"'
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i ~/.ssh/codex_admin codex_admin@<ip> 'sudo -n true'; echo rc=$?     # 0 x3
ssh -o BatchMode=yes -o IdentitiesOnly=yes -i ~/.ssh/<nonexistent> claude_admin@10.1.0.166 true; echo $?    # 255 (control)
# Graylog MCP search "graylog-arrival-probe", last 30 min -> 3 messages, gl2_remote_ip .166/.167/.168
# Wazuh MCP wazuh_list_agents -> owui-a 051, owui-db 052, owui-b 053 all "active" (b/db were "pending" for ~5 min first)
```

### 6.13 node_exporter + packages (step 7)
```bash
scp pkgs.sh claude_admin@<ip>:/tmp/; ssh ... "sudo -n bash /tmp/pkgs.sh frontend"     # owui-db: "db"
#   apt install prometheus-node-exporter docker.io docker-compose-v2; ufw allow from 10.1.0.80 to any port 9100 proto tcp
#   frontend: policy-rc.d "exit 101"; apt install nginx haproxy keepalived nfs-common; rm policy-rc.d;
#             systemctl disable --now nginx haproxy keepalived
#   db: apt install nfs-kernel-server
```
- FIX: on owui-db the script's report loop exited under `set -e` on the first package that isn't installed (nginx); all installs had already finished. Verified directly with `dpkg-query -W` and `systemctl is-enabled/is-active` (table §2).

### 6.14 Prometheus and the Grafana alert
```bash
ssh claude_admin@10.1.0.80 'cp -a /opt/monitoring/prometheus/prometheus.yml{,.pre-1055-<ts>}; <insert 3 targets after owui-lab>; \
  sudo -n docker exec prometheus promtool check config /etc/prometheus/prometheus.yml; sudo -n docker kill -s HUP prometheus'
#   promtool SUCCESS; /api/v1/targets -> owui-a/b/db up (ht-1 up)
# Grafana MCP alerting_rules_write create (rule in §3.5) -> uid eg588shhm251cc; get -> health ok, state Normal
# Grafana MCP query_prometheus "<expr> > 1" -> owui-db 2.06 ; "<expr> > 20" -> empty   (proves the condition can fire)
```

### 6.15 Nessus scan account
```bash
ssh claude_admin@10.1.0.44 'sudo -n cat /home/nessus/.ssh/authorized_keys' > nessus.pub   # public key; fp SHA256:qe3emp45...
ssh ... 'sudo -n bash /tmp/nessus-acct.sh' < nessus.pub      # useradd nessus; passwd -l; authorized_keys 0600; /etc/sudoers.d/nessus NOPASSWD (visudo -cf)
ssh claude_admin@10.1.0.82 'sudo -n ssh -o BatchMode=yes -o IdentitiesOnly=yes -o UserKnownHostsFile=<tmp> \
  -o StrictHostKeyChecking=accept-new -i /opt/nessus-data/ssh-keys/nessus-scan nessus@<ip> "sudo -n true"; echo rc=$?'   # 0 x3; nessus_nope -> 255
```

### 6.16 Registry follow-up, memory, cleanup
```bash
python codex_registry.py upsert systems ... --key hostname=owui-a --field ad_joined:=true --field salt_minion_id=owui-a --field last_verified_at=<UTC>   # applied
python codex_registry.py upsert accounts ... --key name=claude_admin --key realm=local --key-ref system_id=systems:hostname=owui-a \
  --field account_type=agent --field privilege="NOPASSWD ALL / key"      # + codex_admin; james (local, human); labadmin (realm ad, human) -> 821..832 applied
ssh claude_admin@10.1.0.5 'powershell -NoProfile -Command "Remove-Item -Force dns-ad-owui.ps1; Test-Path dns-ad-owui.ps1"'   # False
# /tmp/*.sh on all three VMs: 0 left; memory infrastructure.md: 3 rows added
```

DONE C:\Users\labadmin\Scripts\owui-ha\out\p2-henry-vms.md
