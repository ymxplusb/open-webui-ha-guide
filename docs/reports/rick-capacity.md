# OP #1055 — VM addresses, placement, and capacity (2026-11-23)

**Scope:** discovery and draft only. No VM, DNS, Registry, vCenter, or host changes were made. “Verified” below means observed in the live Registry, DC1 DNS, ICMP, or vCenter during this check; “proposed” is a build decision subject to recheck immediately before provisioning.

## Proposed build inputs

| Role | Proposed static IP | Size | Cluster / initial host | Datastore | Folder |
|---|---|---|---|---|---|
| owui-a | 10.1.0.166 | 4 vCPU, 8 GiB, 60 GiB | LabCluster / esxi-1 (.176.25) | Host_1_Local (764.6 GB free) | `/example/vm/Applications` |
| owui-b | 10.1.0.167 | 4 vCPU, 8 GiB, 60 GiB | LabCluster / esxi-2 (.176.26) | Host_2_Local (764.6 GB free) | `/example/vm/Applications` |
| owui-db | 10.1.0.168 | 4 vCPU, 16 GiB, 250 GiB | LabCluster / esxi-3 (.176.27) | Host_3_Local (764.6 GB free) | `/example/vm/Database` |
| VRRP VIP | 10.1.0.169 | No VM | owui-a / owui-b | — | — |

**Verified defaults:** template `Ubuntu_24.04_Server` exists in `/example/vm`; port group `DevNet Data` is the documented VLAN 55 DevNet group; `/24` mask, gateway `10.1.0.1`, DNS `10.1.0.5` (DC1) and `10.1.0.16` (DC2), suffix `int.example.internal`. Template and network attachment should be confirmed in the clone preview. The template's documented 25 GiB root VMDK must be grown to the table size before first boot, then guest partition/PV/LV/filesystem expanded and verified. Total new allocation: 12 vCPU, 32 GiB RAM, 370 GiB provisioned disk.

**Proposed:** DRS VM anti-affinity rule `owui-a-b-separate-hosts`, enabled and enforced for the two frontends. Because their selected VMFS datastores are host-local, DRS cannot freely migrate either frontend; verify host/datastore pairing and the rule's actual compliance after build. Do not claim host-local VMFS gives automatic HA. The DB is a single VM and needs explicit backup/recovery. Confirm local datastore device type and measured latency before calling Host_3_Local the *fastest* storage. It is the selected storage to avoid the known slow vSAN groups, with 514.6 GB nominal headroom after its 250 GiB VMDK. If host-local storage or its recovery tradeoff is unacceptable, choose a vSAN policy only after proving the owui-db objects exclude esxi-7's slow components. Host placement alone does **not** exclude vSAN components on esxi-7.

## IP evidence and reservations

**Verified — Registry queried first:** `python C:/Users/labadmin/Scripts/claude/claude-config/bin/codex_registry.py get systems` uses the authenticated Registry API. The compact exact query used the same client's `find('systems', {'ip': ip})` for each candidate: `.166 -> []`, `.167 -> []`, `.168 -> []`, `.169 -> []`. `find('networks', {})` returned DevNet subnet `10.1.0.0/24`, network id **36**. A full live systems query contained 182 rows, 78 with a 10.1.0.x IP. This is an unallocated proposal, not a reservation. Do not use .130–.149 (MetalLB).

**Verified — independent checks:** `Resolve-DnsName -Server 10.1.0.5 -Type PTR -DnsOnly` reported DNS name does not exist for each of .166–.169; `ping.exe -n 1 -w 1000` exited 1 for each. DC1 A queries returned no `owui-a`, `owui-b`, or `owui-db` names. Existing `chat.int.example.internal` currently resolves to **10.1.0.44**; the cutover plan must change its A record to the VIP at the authorized phase. No ARP or UniFi reservation check was performed. **Build gate:** repeat Registry, DNS, ICMP, vCenter all-power-state IP inventory, and UniFi checks, then create static DHCP reservations/exclusions for all four addresses (DevNet DHCP spans .6–.254) before assigning them. Verify VIP uniqueness and ARP behavior during failover. Create A/PTR for the three hosts; create static service A for `chat.int.example.internal` -> .169 at cutover and decide VIP PTR deliberately. Keep external `chat.example.com` tunnel origin change in the cutover plan.

## vCenter capacity and storage evidence

**Verified live read-only:** vCenter `10.1.0.10`, version 8.0.3; `govc find /example/host -type c/-type h`, `govc host.info -json <host>`, and `govc datastore.info`. Values are vCenter instantaneous host hardware minus `summary.quickStats` usage, **not reserved capacity** or a performance guarantee.

| Host | Cluster / state | CPU cores; used / nominal free GHz | RAM used / nominal free GiB |
|---|---|---:|---:|
| esxi-1 .176.25 | LabCluster, connected | 24; 2.9 / 40.3 | 91.0 / 36.5 |
| esxi-2 .176.26 | LabCluster, connected | 24; 2.5 / 40.7 | 80.8 / 46.8 |
| esxi-3 .176.27 | LabCluster, connected | 24; 2.8 / 40.4 | 92.6 / 34.9 |
| esxi-6 .176.30 | LabCluster, connected | 40; 7.9 / 75.9 | 323.0 / 124.4 |
| esxi-7 .176.31 | LabCluster, connected | 40; 23.7 / 60.1 | 263.7 / 151.7 |
| esxi-4 .176.28 | Maint, notResponding / maintenance | 40; usage unavailable | usage unavailable |
| esxi-5 .176.29 | Maint, connected | 40; 0.4 / 83.4 | 35.2 / 12.3 |

Do not place on Maint. `govc datastore.info`: `vsanDatastore` 26,184.7 GB total / 15,682.5 GB free; `Host_1_Local`, `Host_2_Local`, `Host_3_Local` each 766.0 GB total / 764.6 GB free; `Host_6_Local` and `Host_7_Local` each 95.2 / 93.8 GB; `Host_4_Local` 95.2 / 93.8 GB; `Host_5_Local` 95.2 / 46.6 GB. Host_6/7 local datastores cannot hold the proposed DB VMDK. Free space is logical reported space; check actual VMFS accessibility, thin provisioning, snapshots, backup space, and storage device health at build time.

**Verified historical measurement, current condition unverified:** `project-vsan-esxi7-sata-ssds-are-slow.md` reports esxi-7 (.176.31) vSAN Fanxiang S101Q and SPCC SATA SSD groups at 34–48 ms average, versus other groups at 1.5–4 ms. VMs with components there saw 50–300 ms writes. Avoid **both esxi-7 disk groups** for all three VMDKs, especially Postgres/Redis/MinIO on owui-db; avoid esxi-7 as compute placement too. The selected Host_1/2/3 local datastores are outside esxi-7's vSAN groups, but their own latency has not been measured in this task. Recheck vSAN health and three usable fault domains before any alternate vSAN placement. If a storage policy is used, prove component location and compliance, not just the VM's ESXi host.

## Build checklist to hand to `/deploy-vm`

1. Revalidate address/name/host/datastore availability and current capacity; reserve four addresses in UniFi; use a single build run ID. Verify template generalization, unique SSH host keys/machine ID, guest disk expansion, and VM hardware sizing.
2. Create host DNS A and PTR on DC1 and verify via DC1 and DC2. Pre-create Ubuntu AD computer objects in `OU=Ubuntu,DC=int,DC=example,DC=internal`; join each host with one-time computer credentials, remove one-time material, prove `adcli testjoin`, SSSD/login policy and time/DNS. Keep the service alias static for cutover.
3. Bootstrap `claude_admin`, `codex_admin`, local `james`, AD `labadmin` and verified key/sudo access per `fleet-baseline.md`. Install/enroll Salt minions with fingerprint verification; set private per-minion pillar; deploy the pinned `salt-system-baseline` release through its manual GitLab job for each minion. Verify first and second zero-change apply, including logging and login controls. Do not treat manual `salt state.apply` as the pipeline handoff.
4. Register three VM system rows in Codex Registry, linked to DevNet network **36** and the *actual* ESXi hosts, with vCPU/RAM/disk, AD and Salt facts; register corresponding account/key-grant rows. Record applied versus queued state and resolve references. The VIP is a network/service address and should be represented according to the Registry's supported VIP record model, without falsely registering it as a VM. Update the infrastructure memory entry.
5. Enroll all three in Wazuh (agent identity and active status), route host logs independently to Graylog `.202.12:5555/udp` and Aria Logs `.202.11:514/tcp`, validate rsyslog syntax and fresh Graylog arrival; Aria receipt remains pending while that service is off. Add node_exporter targets to Prometheus `.202.80`, limit port 9100 to the scraper, and verify UP. Add relevant application probes/alerts for HTTP, HAProxy/keepalived VIP, Postgres, Redis, MinIO, disk, and backup. Include Nessus credentialed access/scan target and Codex sweep access according to the fleet baseline.
6. Confirm backups and restore method for each VM, particularly the single DB VM on host-local storage; verify DRS rule compliance and failure/recovery procedures before declaring HA ready. MCP/tool servers and Ollama remain on ollama-1 `.202.44` and must be tested over the new network path.

Sources: `C:/Users/labadmin/Scripts/claude/skills/deploy-vm/SKILL.md`, `C:/Users/labadmin/Scripts/claude/skills/_standards/fleet-baseline.md`, `C:/Users/labadmin/Scripts/claude/project-vsan-esxi7-sata-ssds-are-slow.md`, and the live queries above.
