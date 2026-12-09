# Brief: data lake sources, volumes and sizing (Rick t16)

Read 00-COMMON.md and dl-00-datalake.md first.

1. For each source measure today's real volume (read-only): Wazuh (alerts/day, archives enabled?, indexer daily index sizes), Graylog .202.12 (messages/day per stream, index sizes), UniFi UDM (what metrics exist via unpoller/UniFi API today; can it export NetFlow/IPFIX or traffic logs? firmware version), Prometheus series for UDM/interface throughput (who scrapes it, sample rate), Kafka (existing topics that already carry any of this; Jarvis cluster ids via jarvis-mcp list_clusters).
2. Estimate rows/day and raw GB/day per source; assume ClickHouse compression 8-12x for logs, 15x+ for metrics; propose retention per table (default: raw SIEM 1 y, flows 180 d, metrics raw 90 d + hourly rollups 3 y) and resulting disk.
3. Size chdl-1 (vCPU/RAM/disk) with 18-month headroom; propose an IP (Codex Registry FIRST, then DNS/ping/UniFi; not .130-.149; not .166-.169), host/datastore avoiding esxi-7 vSAN components where possible (we accepted a vSAN placement for owui-db; say the trade-off), and a later 2nd replica + 3rd Keeper placement.
Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/dl-rick-sources.md
