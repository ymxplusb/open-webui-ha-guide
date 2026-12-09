# Brief: IPs, placement and capacity for 3 new VMs (Rick t16)

Read 00-COMMON.md in this folder first and obey it.

Goal: pick everything /deploy-vm needs for owui-a, owui-b, owui-db — without creating anything.

1. IPs: propose 4 free addresses in 10.1.0.0/24 (3 VMs + 1 VRRP VIP). The Codex Registry is the source of truth (check it FIRST; ping/ARP/DNS alone have been wrong before), then confirm with DNS (DC1) and ping. Do not use MetalLB range .130-.149. List the exact registry query/evidence.
2. vCenter (.202.10, govc read-only): cluster(s), hosts, free CPU/RAM, datastores and free space. Sizing: owui-a/b 4 vCPU 8 GB 60 GB each; owui-db 4 vCPU 16 GB 250 GB. Recommend placement: owui-a and owui-b on DIFFERENT hosts (propose a DRS anti-affinity rule name), owui-db on the fastest storage. AVOID esxi-7 SATA SSDs (known 34-48 ms vSAN latency) — say which hosts/disk groups to avoid and how to keep the VMs off them.
3. Ubuntu 24.04 template name, port group for VLAN 55 (DevNet), folder.
4. Check the repo/memory rules for new VMs: Salt baseline, Codex Registry rows, Wazuh/Graylog/monitoring enrolment, AD/DNS. List what the build checklist must include.

Deliverable: C:\Users\labadmin\Scripts\owui-ha\out\rick-capacity.md
