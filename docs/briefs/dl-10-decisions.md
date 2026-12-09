# Data lake BUILD — OP #1065 (split from #1055). James decisions 2026-11-24:
- Scope phase 1 = SECURITY FIRST: Wazuh alerts (~0.65 M/day), Graylog security streams (UniFi, Windows, Ubuntu; NOT VMware/Default firehose), UDM NetFlow, UniFi metrics (raw 90 d + hourly rollups 3 y). Retention: SIEM raw 365 d, flows 180 d.
- chdl-1 = 10.1.0.170, 8 vCPU / 32 GB RAM / 80 GB system + 750 GB data VMDK on vsanDatastore, start on esxi-2; Keeper on the same VM; ReplicatedMergeTree + Distributed over 1-node cluster `lake`.
- Kafka: lake topics on KSEC (ksec1-3 .202.121-.123, Kafka 4.4.0 KRaft, SASL_SSL, RF3/minISR2). Auto-create is OFF.
- Build NOW, in parallel with #1055 patching. Do not touch owui-a/b/db, ollama-1 Open WebUI, chat DNS.
- Everything goes in the human install guide (new part "Data lake") with Commands-as-run.
Common rules 3-6 of briefs/00-COMMON.md apply (no secret values, private scratch, cleanup, one deliverable). Changes allowed only as each brief says.
