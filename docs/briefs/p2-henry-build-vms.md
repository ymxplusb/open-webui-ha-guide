# Phase 2 brief: build the 3 VMs (Henry, session labadmin-14)

AUTHORITY: James approved the build 2026-11-23 (OP #1055) and ruled D1 = owui-db on vSAN. Plan: C:/Users/labadmin/Scripts/owui-ha/BUILD-PLAN.md and out/rick-capacity.md.
00-COMMON.md rules 3-6 still apply (no secret values in output, private scratch, cleanup). Rules 1-2 are lifted ONLY for creating these three new VMs and their DNS/Registry/baseline entries. Do NOT touch ollama-1, the current Open WebUI, chat.int DNS, or Cloudflare.

Do, using the /deploy-vm skill (it owns the govc workflow):
1. Recheck .166/.167/.168/.169 free (Codex Registry first, then DC1 DNS, ping, vCenter IP inventory). If any is taken, stop and tell me.
2. Build Ubuntu 24.04 from `Ubuntu_24.04_Server`, port group `DevNet Data`, folder per rick-capacity.md:
   - owui-a .166: 4 vCPU / 8 GB / 60 GB, esxi-1, Host_1_Local
   - owui-b .167: 4 vCPU / 8 GB / 60 GB, esxi-2, Host_2_Local
   - owui-db .168: 4 vCPU / 16 GB / 250 GB, **vsanDatastore** (default policy), start on esxi-3
   Grow the disk and the guest LV/filesystem to full size; verify with df.
3. DRS VM anti-affinity rule `owui-a-b-separate-hosts` (owui-a, owui-b).
4. owui-db vSAN placement check: list the VM's vSAN object components and the hosts/disks they sit on (govc vsan / RVC / PowerCLI read). If ANY component is on esxi-7 (.176.31), report it — do not try to fix it yourself.
5. Do NOT reserve .169 in DNS yet beyond the Registry note; DNS A/PTR for owui-a/b/db only.
6. Fleet baseline per the deploy-vm skill / fleet-baseline standard: Registry rows, AD/DNS A+PTR, claude_admin, Salt baseline, Wazuh, Graylog forwarding, node_exporter target, Nessus access. If a step needs James (e.g. Registry fields claude may not write), list it instead of forcing it.
7. Install on all three: docker.io + docker-compose-v2 (Ubuntu packages). On owui-a/b also: nginx, haproxy, keepalived, nfs-common. On owui-db: nfs-kernel-server. Install only; no config, no services enabled beyond package defaults (disable haproxy/keepalived/nginx default start until configured).

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/p2-henry-vms.md (what was built, IDs, verification evidence, vSAN component report, anything left for James). Message coordinator labadmin-7e when done.
