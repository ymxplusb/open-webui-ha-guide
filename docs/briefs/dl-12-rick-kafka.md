# Brief: KSEC topics, accounts, ACLs (Rick t16 -> reassigned to Henry t1y) — OP #1065
# STATUS: EXECUTED 2026-11-24 - see out/dl-12-kafka.md and configs/datalake/kafka/README.md
Read briefs/dl-10-decisions.md and configs/datalake/kafka/README.md.
CHANGES ALLOWED ONLY ON KSEC (ksec1-3) and Vault writes under creds/apps/kafka-ksec/datalake/*. Kafka ops one at a time; never restart brokers; never change broker configs or firewalls (a past ufw change locked out all 3 at once). Use the existing admin client config the way jarvis-kafka-hardening/scripts do.
1. Inventory first (authenticated): existing topics, ACLs, SCRAM users, effective defaults. Save it.
2. Create the phase-1 topics only (RULED 2026-11-24, NiFi names: lake.wazuh.alerts.v1, lake.graylog.events.v1, lake.unifi.flows.v1, lake.unifi.metrics.v1 + DLQ lake.nifi.dlq.v1): RF3, min.insync.replicas 2, partitions per README, retention.ms + retention.bytes sized so total stays under 40% of each broker's 93 GB free, cleanup delete, compression zstd.
3. SCRAM-SHA-512 users (RULED): svc-lake-wazuh, svc-lake-graylog (WRITE on lake.graylog.events.v1 AND lake.unifi.flows.v1), svc-lake-unifi, and consumer svc-lake-nifi (READ+DESCRIBE on the 4 source topics, WRITE+DESCRIBE on lake.nifi.dlq.v1, READ+DESCRIBE on PREFIXED group lake-nifi-). ACLs least-privilege, literal topics. Passwords generated into Vault creds/apps/kafka-ksec/datalake/<user>, never printed.
4. Prove: produce one test record with each producer and consume it with dl-nifi-lake; a producer can't write another topic (expected authorization error).
5. Update configs/datalake/kafka/README.md to exactly what was run (Commands-as-run, secrets as <placeholders>) for the human guide.
Deliverable: out/dl-12-kafka.md. Finish with DONE <path>.
