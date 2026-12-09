# Phase 5 brief: CUTOVER (James: "lets get it done!!", 2026-11-24)

AUTHORITY: James approved the cutover in this session (OP #1055). Start ONLY after the rehearsal test plan (sections 2-6) passes, or every failure is understood and accepted by the coordinator. Expected user-visible outage: ~10-25 min.
Lead: Kimi (labadmin-6c). Support: Henry (labadmin-14). Coordinator: labadmin-7e. 00-COMMON rules 3-6 apply. Keep "Commands as run" with timestamps.

## Pre-cutover (Henry, now, no outage)
P1. DC1 (and confirm on DC2): lower TTL of A chat.int.example.internal to 5 min. UDM record <CF_DNS_RECORD_ID> is TTL 0 already (confirm).
P2. Ops-broker relay prep on .44 per configs/ollama1/ops-relay-ollama1.md: create relay user, chroot dir /srv/owui-ops-relay, authorized_keys with from=.166,.167; install configs/owui-node/owui-ops-relay.service on owui-a/b (disabled). Do NOT move the live broker socket yet.
P3. Message Kimi when P1-P2 done.

## Cutover (Kimi)
C1. Announce start to coordinator. Stop open-webui on owui-b then owui-a. Clear rehearsal uploads on /srv/owui-uploads (explicit path check) and stage reset.
C2. On .44: `07-final-snapshot-on-ollama1.sh --confirm-final-cutover` (stops old nginx -> in-container backup -> stops old open-webui). OUTAGE STARTS. Record time.
C3. Henry: move the ops-broker socket to the chroot per the relay doc and restart only openwebui-ops-broker; enable owui-ops-relay on a/b; verify socket on both nodes.
C4. Transfer + sha, 02 reset, bootstrap A alone, 03 dry-run then apply (52/52 verified), 04 uploads + chown (manifest match), start A (/ready), start B (/ready), 05 URLs (18 connections, Kali admin-only unchanged), 06 reindex knowledge.
C5. DNS flip in the same minute: DC1 A chat.int .44 -> .169 (replicate to DC2, clear DNS server cache on both DCs); UDM static A chat.example.com (<CF_DNS_RECORD_ID>) .44 -> .169. Rolling restart cloudflared on tunnel1 .84 then tunnel2 .85 (wait for 4 connections healthy before the second).
C6. Smoke (5 min): sign-in OIDC on chat.int and chat.example.com (LAN) and public via tunnel; one real chat on ollama-1 and .220; one MCP tool call; Systems Admin SSH tool; upload + read from the other node. OUTAGE ENDS when these pass. Record time.
C7. Background: reprocess the 77 standalone files (only if your check showed it is safe with users in; otherwise do it inside the outage). Then full test plan sections 3-6 incl. failover drill on the live VIP during a quiet moment.
C8. Leave .44 open-webui and old nginx STOPPED but intact (no deletes) until James signs off.

## Rollback (any C6 failure not fixable in 10 min)
Stop open-webui on a/b; DNS both records back to .44, flush DCs, rolling cloudflared restart; on .44 move the ops-broker socket back, start open-webui then nginx; verify chat.int 200 and a sign-in. Any chats created on the new nodes during the attempt are lost: tell the coordinator.

## After (coordinator tracks)
Registry 447 fqdn = chat.int.example.internal; Registry ollama-1 role update; tell session labadmin-2d (OP1051/1052) the front moved; memory project-open-webui-chat update; guide sections 13-14 updated from this run; ticket close-out.

Deliverable: C:/Users/labadmin/Scripts/owui-ha/out/p5-cutover.md (timeline, evidence, issues). Message the coordinator at C2, C5, C6 and on any rollback decision.
